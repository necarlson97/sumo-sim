"""CAPS leaves a step's caps_free dims alone (Stage.caps_free -> SymmetricPPO.note_caps_free)."""
from types import SimpleNamespace

import numpy as np
import torch as th

from sumo.symmetric_ppo import SymmetricPPO


def _fake(n_steps=4, n_envs=2, dim=3, n_act=5):
    obs = np.arange(n_steps * n_envs * dim, dtype=np.float32).reshape(n_steps, n_envs, dim)
    starts = np.zeros((n_steps, n_envs), dtype=np.float32)
    starts[2, 1] = 1.0                                   # worker 1 starts a new episode at step 2
    return SimpleNamespace(caps_t=1.0, device="cpu", action_space=SimpleNamespace(shape=(n_act,)),
                           rollout_buffer=SimpleNamespace(observations=obs, episode_starts=starts))


def test_no_rows_no_weights():
    a, b, w = SymmetricPPO._caps_pool(_fake())
    assert w is None and len(a) == len(b) == 5           # 3 pairs on worker 0, 2 on worker 1 (one crosses a start)


def test_free_dims_weigh_zero_in_pairs_touching_the_step():
    m = _fake()
    SymmetricPPO.note_caps_free(m, 1, 0, (0, 4))
    a, b, w = SymmetricPPO._caps_pool(m)
    assert m._caps_free_rows == []                        # cleared
    keep = m.rollout_buffer.episode_starts[1:] == 0
    t_of = np.broadcast_to(np.arange(3)[:, None], (3, 2))[keep]
    i_of = np.broadcast_to(np.arange(2)[None, :], (3, 2))[keep]
    for k in range(len(w)):
        touched = i_of[k] == 0 and t_of[k] in (0, 1)      # pairs (0, 1) and (1, 2) on worker 0
        want = [0, 1, 1, 1, 0] if touched else [1] * 5
        assert w[k].tolist() == want


def test_loss_ignores_free_dims():
    a = th.zeros(2, 3)
    b = th.zeros(2, 3)
    w = th.tensor([[0.0, 1.0], [0.0, 1.0]])
    mu = th.tensor([[5.0, 0.0], [5.0, 0.0], [0.0, 0.0], [0.0, 0.0]])  # dim 0 jumps 5, dim 1 still
    pol = SimpleNamespace(get_distribution=lambda x: SimpleNamespace(distribution=SimpleNamespace(mean=mu)))
    m = SimpleNamespace(policy=pol)
    assert float(SymmetricPPO._caps_loss(m, (a, b, w))) == 0.0
    assert float(SymmetricPPO._caps_loss(m, (a, b, None))) > 0.0


def test_step_scale_widens_only_named_dims():
    """A row's "step" (dims, k) widens the imitation's trust region there alone (Drills' strike hands)."""
    import numpy as np
    from sumo.symmetric_ppo import SymmetricPPO
    rows = [(0, 0, {"step": (np.array([0, 1, 2, 3, 4, 5]), 3.0)}), (1, 0, {})]
    k = SymmetricPPO._step_scale(rows, (2, 8))
    assert k[0, :6].tolist() == [3.0] * 6 and k[0, 6:].tolist() == [1.0, 1.0]
    assert k[1].tolist() == [1.0] * 8
