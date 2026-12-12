"""sumo/worker_rollouts.py's RolloutVecEnv with several envs a worker process: every index-routed call
reaches the right env and comes back in env order, and rollouts come back per env in env order."""
import gymnasium as gym
import numpy as np
import pytest

from sumo.worker_rollouts import RolloutVecEnv


class IdEnv(gym.Env):
    """Its observation is (its id, step count, the action's first entry): who answered is visible."""
    observation_space = gym.spaces.Box(-1e9, 1e9, (3,), np.float32)
    action_space = gym.spaces.Box(-1.0, 1.0, (2,), np.float32)

    def __init__(self, ident):
        self.ident, self.t, self.tag, self.seed_seen = ident, 0, None, None

    def reset(self, *, seed=None, options=None):
        self.t, self.seed_seen = 0, seed
        return np.array([self.ident, 0.0, 0.0], np.float32), {}

    def step(self, action):
        self.t += 1
        done = self.t >= 5 + self.ident            # episodes of different lengths per env
        return np.array([self.ident, self.t, action[0]], np.float32), float(self.ident), done, False, {}

    def who(self, plus=0):
        return self.ident + plus


def _make(i):
    return lambda: IdEnv(i)


@pytest.fixture(scope="module")
def venv():
    v = RolloutVecEnv([_make(i) for i in range(6)], start_method="spawn", procs=2)
    yield v
    v.close()


def test_groups_mix_the_list(venv):
    assert venv.groups == [[0, 2, 4], [1, 3, 5]]


def test_index_routed_calls_reach_the_right_env(venv):
    assert venv.env_method("who") == list(range(6))
    assert venv.env_method("who", 10, indices=[5, 0, 3]) == [15, 10, 13]       # the asked order
    venv.set_attr("tag", "x", indices=[1, 4])
    assert venv.get_attr("tag") == [None, "x", None, None, "x", None]
    assert venv.env_is_wrapped(gym.Wrapper, indices=[2]) == [False]
    assert venv.has_attr("tag")


def test_reset_seeds_and_step_are_per_env(venv):
    venv.seed(100)
    obs = venv.reset()
    assert obs[:, 0].tolist() == list(range(6))
    assert venv.get_attr("seed_seen") == [100 + i for i in range(6)]
    acts = np.linspace(-0.5, 0.5, 6)[:, None].repeat(2, 1).astype(np.float32)
    obs, rew, done, infos = venv.step(acts)
    assert obs[:, 0].tolist() == list(range(6)) and rew.tolist() == [float(i) for i in range(6)]
    assert np.allclose(obs[:, 2], acts[:, 0])


def test_rollouts_come_back_per_env_in_order(venv):
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import DummyVecEnv
    pol = PPO("MlpPolicy", DummyVecEnv([_make(0)]), policy_kwargs=dict(net_arch=[8]), device="cpu").policy
    venv.send_policy(pol, seed=1)
    venv.reset()
    low, high = venv.action_space.low, venv.action_space.high
    res = venv.rollout(12, (None, None, 0.0, 0.0), low, high)
    assert len(res) == 6
    for i, r in enumerate(res):
        assert (r["obs_n"][:, 0] == i).all() and (r["new_raw"][:, 0] == i).all()
        assert r["rewards"].tolist() == [float(i)] * 12
        ends = np.flatnonzero(r["dones"]) + 1
        assert ends.tolist() == list(range(5 + i, 13, 5 + i))           # its own episode length
        assert all("terminal_observation" in r["infos"][e - 1] for e in ends)
        assert r["actions"].shape == (12, 2) and np.isfinite(r["log_probs"]).all()


def test_uneven_split_is_refused():
    with pytest.raises(ValueError):
        RolloutVecEnv([_make(i) for i in range(5)], procs=2)
