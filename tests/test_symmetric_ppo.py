"""sumo/symmetric_ppo.py's extra loss terms, each on a tiny policy over the real observation
and action sizes (so the mirror maps apply): symmetry, the log_std projection, the floor,
CAPS, the anchor, helped imitation's pool and trust region, the coefficients' ramps, and
the cost critic's save / load."""
import types

import gymnasium as gym
import numpy as np
import pytest
import torch as th
from stable_baselines3.common.vec_env import DummyVecEnv

from sumo import symmetric_ppo as S
from sumo.mirror import ACT, OBS

D, A = OBS.perm.shape[0], len(ACT.perm)
N_STEPS, N_ENVS = 8, 2


class _Env(gym.Env):
    observation_space = gym.spaces.Box(-np.inf, np.inf, (D,), np.float32)
    action_space = gym.spaces.Box(-1.0, 1.0, (A,), np.float32)

    def reset(self, *, seed=None, options=None):
        return np.zeros(D, np.float32), {}

    def step(self, action):
        return np.zeros(D, np.float32), 0.0, False, False, {}


@pytest.fixture
def model():
    th.manual_seed(0)
    np.random.seed(0)
    env = DummyVecEnv([_Env for _ in range(N_ENVS)])
    return S.SymmetricPPO("MlpPolicy", env, n_steps=N_STEPS, batch_size=16, device="cpu",
                          policy_kwargs=dict(net_arch=[16]), sym_ramp=0.0)


def _set_mean(model, bias):
    """The policy's mean action = `bias` everywhere."""
    with th.no_grad():
        model.policy.action_net.weight.zero_()
        model.policy.action_net.bias.copy_(th.as_tensor(bias, dtype=th.float32))


def _mean(model, obs):
    return model.policy.get_distribution(obs).distribution.mean


def _vn(dim=D):
    rms = types.SimpleNamespace(mean=np.zeros(dim), var=np.ones(dim))
    return types.SimpleNamespace(norm_obs=True, obs_rms=rms, epsilon=0.0, clip_obs=10.0)


# ---------------------------------------------------------------------------- symmetry

def test_mirror_maps_are_involutions():
    o, a = th.randn(5, D), th.randn(5, A)
    assert th.allclose(OBS(OBS(o)), o) and th.allclose(ACT(ACT(a)), a)


def test_symmetry_loss_is_the_mirrored_gap(model):
    obs = th.randn(6, D)
    pi, v = model._symmetry_loss(obs)
    mu, mu_m = _mean(model, obs), _mean(model, OBS(obs))
    assert pi.item() == pytest.approx(th.mean((mu_m - ACT(mu)) ** 2).item(), rel=1e-5)
    assert pi.item() > 0 and v.item() >= 0
    _set_mean(model, np.zeros(A))                          # a constant mirrored-zero mean: no gap
    assert model._symmetry_loss(obs)[0].item() == pytest.approx(0.0, abs=1e-12)


def test_log_std_is_projected_symmetric(model):
    with th.no_grad():
        model.policy.log_std.copy_(th.randn(A))
    model._project_log_std()
    ls = model.policy.log_std
    assert th.allclose(ls, ls[th.as_tensor(ACT.perm)])


def test_symmetry_and_distill_ramps(model):
    model.set_symmetry(2.0, ramp=100, t0=50)
    for t, c in ((0, 0.0), (100, 1.0), (150, 2.0), (500, 2.0)):
        model.num_timesteps = t
        assert model.current_sym_coef() == pytest.approx(c)
    assert model.current_distill_coef() == 0.0                    # no teacher: off
    model.set_distill(1.0, fade=100, t0=0)
    model.distill_teacher = object()
    model.num_timesteps = 25
    assert model.current_distill_coef() == pytest.approx(0.75)
    model.num_timesteps = 1000
    assert model.current_distill_coef() == 0.0


# ---------------------------------------------------------------------------- floor

def test_floor_pulls_up_only_means_under_it_within_the_trust_region(model):
    mean = np.zeros(A)
    mean[1] = 0.5
    _set_mean(model, mean)
    model.set_floor({0: 0.3, 1: 0.3}, 1.0)
    obs = th.zeros(4, D)
    loss, gap, share = model._floor_loss(obs)
    sd0 = model.policy.get_distribution(obs).distribution.stddev[0, 0].item()
    step = min(0.3, S.IMITATE_STEP * sd0)                         # dim 0 short by 0.3, capped
    assert loss.item() == pytest.approx(step ** 2 / 2, rel=1e-5)  # dim 1 (over its floor) adds 0
    assert gap == pytest.approx(0.15) and share == pytest.approx(0.5)
    model.set_floor({}, 1.0)
    assert model.floor_coef == 0.0


# ---------------------------------------------------------------------------- CAPS

def test_caps_pairs_stay_within_episodes(model):
    assert model._caps_pool() is None                             # off
    model.set_caps(1.0)
    buf = model.rollout_buffer
    buf.observations = np.arange(N_STEPS * N_ENVS * D, dtype=np.float32).reshape(N_STEPS, N_ENVS, D)
    buf.episode_starts = np.zeros((N_STEPS, N_ENVS), np.float32)
    buf.episode_starts[3, 0] = 1                                  # env 0 restarts at step 3
    a, b, w = model._caps_pool()
    assert w is None                                              # no caps_free rows
    assert len(a) == (N_STEPS - 1) * N_ENVS - 1
    assert th.all(b[:, 0] - a[:, 0] == N_ENVS * D)                # every pair is t -> t + 1
    _set_mean(model, np.full(A, 0.2))
    assert model._caps_loss((a, b, w)).item() == pytest.approx(0.0, abs=1e-12)


# ---------------------------------------------------------------------------- anchor

def test_anchor_is_zero_against_itself_and_skips_free_dims(model):
    model.set_anchor(1.0, envs=[1], teacher=model.policy, teacher_rms=_vn().obs_rms, teacher_eps=0.0)
    model.rollout_buffer.observations = np.random.randn(N_STEPS, N_ENVS, D).astype(np.float32)
    pool = model._anchor_pool(_vn())
    assert pool[0].shape == (N_STEPS, D)                          # only the anchored worker
    assert model._anchor_loss(pool).item() == pytest.approx(0.0, abs=1e-10)
    obs, tgt = pool
    tgt = tgt.clone()
    tgt[:, 3] += 1.0                                              # off on one dim only
    assert model._anchor_loss((obs, tgt)).item() == pytest.approx(1.0 / A, rel=1e-5)
    model.anchor_free = [3]
    assert model._anchor_loss((obs, tgt)).item() == pytest.approx(0.0, abs=1e-10)
    assert model._anchor_pool(None) is None


# ---------------------------------------------------------------------------- imitation

def _row(action, mask, idx=(), vals=(), **kw):
    return dict(action=np.asarray(action, np.float32), mask=np.asarray(mask, np.float32),
                idx=np.asarray(idx, int), vals=np.asarray(vals, np.float32), **kw)


def test_imitate_pool_puts_in_unhelped_inputs_and_clips_to_the_trust_region(model):
    model.set_imitate(1.0)
    _set_mean(model, np.zeros(A))
    model.rollout_buffer.observations = np.zeros((N_STEPS, N_ENVS, D), np.float32)
    far, mask = np.full(A, 1.0), np.zeros(A)
    mask[:2] = 1
    model.note_imitate(2, 1, _row(far, mask, idx=[5], vals=[3.0]))
    obs, act, m = model._imitate_pool(_vn())
    sd = model.policy.get_distribution(obs).distribution.stddev
    assert obs[0, 5].item() == pytest.approx(3.0) and obs[0, 4].item() == 0.0
    assert th.allclose(act, S.IMITATE_STEP * sd)                  # one step toward the help, not all the way
    assert model._imitate_rows == [] and model._imitate_share == pytest.approx(1 / (N_STEPS * N_ENVS))
    loss = model._imitate_loss((obs, act, m))
    assert loss.item() == pytest.approx((S.IMITATE_STEP * sd[0, 0].item()) ** 2, rel=1e-4)


def test_imitate_labels_are_weighted(model):
    model.set_imitate(1.0)
    _set_mean(model, np.zeros(A))
    model.rollout_buffer.observations = np.zeros((N_STEPS, N_ENVS, D), np.float32)
    model.note_imitate(0, 0, _row(np.ones(A), np.ones(A)))
    model.note_imitate(1, 0, _row(np.ones(A), np.ones(A), label=True, weight=0.5))
    pool = model._imitate_pool(_vn())
    assert len(pool) == 4                                         # weighted mask + plain mask
    assert pool[2][:, 0].tolist() == [1.0, 0.5] and pool[3][:, 0].tolist() == [1.0, 1.0]
    assert model._imitate_label_share == pytest.approx(1 / (N_STEPS * N_ENVS))


def test_imitate_self_rows_keep_their_fixed_dims(model):
    """A self row aims at the teacher's mean (this policy's: 0) but its "fixed" dims at its own action
    (pull's arm label), each a trust-region step from the mean."""
    model.set_imitate(1.0)
    _set_mean(model, np.zeros(A))
    model.rollout_buffer.observations = np.zeros((N_STEPS, N_ENVS, D), np.float32)
    fixed = np.zeros(A, bool)
    fixed[:2] = True
    model.note_imitate(0, 0, _row(np.full(A, 0.5), np.ones(A), self=True, t_idx=np.zeros(0, int),
                                  t_vals=np.zeros(0), fixed=fixed))
    model.note_imitate(1, 0, _row(np.full(A, 0.5), np.ones(A)))  # a plain row beside it
    obs, act, _ = model._imitate_pool(_vn())
    step = S.IMITATE_STEP * model.policy.get_distribution(obs).distribution.stddev
    assert th.allclose(act[0, :2], step[0, :2]) and th.allclose(act[0, 2:], th.zeros(A - 2))
    assert th.allclose(act[1], step[1])


def test_flat_batches_match_sb3s_sampler(model):
    """The device-side minibatches: SB3's RolloutBuffer.get's rows and values, the same permutation."""
    import copy
    buf = model.rollout_buffer
    rng = np.random.default_rng(3)
    for k in S._BUF_FIELDS:
        setattr(buf, k, rng.standard_normal(getattr(buf, k).shape).astype(np.float32))
    buf.full, buf.generator_ready = True, False
    ref = copy.deepcopy(buf)
    for epoch in range(2):                                        # (the second reuses the device copy)
        np.random.seed(epoch)
        want = list(ref.get(5))
        np.random.seed(epoch)
        got = list(model._flat_batches(5))
        assert len(got) == len(want)
        for (g, idx), w in zip(got, want):
            assert all(th.equal(x, y) for x, y in zip(g, w))
            assert th.equal(g.observations, th.as_tensor(buf.observations)[idx])


def test_train_moves_adam_steps_to_the_cpu_and_restores_checks(model):
    model.learn(N_STEPS * N_ENVS)
    for st in model.policy.optimizer.state.values():
        st["step"] = st["step"].clone()                           # (as a load to the device leaves them)
    check = th.distributions.Distribution._validate_args
    model.train()
    assert all(st["step"].device.type == "cpu" for st in model.policy.optimizer.state.values())
    assert th.distributions.Distribution._validate_args == check
    with th.no_grad():
        model.policy.log_std.fill_(float("nan"))
    with pytest.raises(ValueError, match="non-finite"):
        model.train()


def test_imitate_off_collects_nothing(model):
    model.note_imitate(0, 0, _row(np.ones(A), np.ones(A)))
    assert model._imitate_rows == [] and model._imitate_pool(_vn()) is None


# ---------------------------------------------------------------------------- cost critic

def test_cost_critic_starts_at_zero_and_round_trips(model, tmp_path):
    model.set_costs(["x", "y"], {"x": 0.5, "y": 2.0})
    obs = np.random.randn(3, D).astype(np.float32)
    assert np.all(model.cost_values(obs) == 0.0) and model.cost_lambda.tolist() == [0.5, 2.0]
    with th.no_grad():
        model.cost_critic[-1].bias.fill_(1.5)
    p = str(tmp_path / "c.pt")
    model.save_cost_critic(p)
    model.set_costs([], {})
    assert model.cost_critic is None
    assert not model.load_cost_critic(p, ["x"])                   # other costs: not taken
    assert model.load_cost_critic(p, ["x", "y"])
    assert np.allclose(model.cost_values(obs), 1.5)
