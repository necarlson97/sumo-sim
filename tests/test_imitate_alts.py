"""Several valid imitation targets (Drills' strike strokes): per group of dims, the trainer imitates the one
nearest the policy's own mean (symmetric_ppo.SymmetricPPO._pick_alts)."""
import numpy as np
import torch as th

from sumo.symmetric_ppo import SymmetricPPO


def _row(alts, groups):
    return (0, 0, {"alts": np.asarray(alts, dtype=np.float32), "alt_groups": [np.asarray(g) for g in groups]})


def test_nearest_per_group():
    # two targets; the mean sits near the first on dims 0-1 and near the second on dims 2-3
    alts = [[1.0, 1.0, 1.0, 1.0], [-1.0, -1.0, -1.0, -1.0]]
    rows = [_row(alts, [[0, 1], [2, 3]])]
    act = th.tensor([[0.0, 0.0, 0.0, 0.0]])
    mu0 = th.tensor([[0.8, 0.9, -0.7, -0.9]])
    sd = th.ones(1, 4)
    share = SymmetricPPO._pick_alts(rows, act, mu0, sd)
    assert act.tolist() == [[1.0, 1.0, -1.0, -1.0]]
    assert share == 0.5


def test_gap_in_stds():
    # the mean is nearer the second target in raw distance (0.9 against 1.1), but the first in the policy's
    # stds when dim 1 is tight (4.07 against 6.03)
    rows = [_row([[1.0, 0.0], [0.0, 1.0]], [[0, 1]])]
    mu0 = th.tensor([[0.3, 0.4]])
    act = th.zeros(1, 2)
    SymmetricPPO._pick_alts(rows, act, mu0, th.tensor([[10.0, 0.1]]))
    assert act.tolist() == [[1.0, 0.0]]
    act = th.zeros(1, 2)
    SymmetricPPO._pick_alts(rows, act, mu0, th.ones(1, 2))
    assert act.tolist() == [[0.0, 1.0]]


def test_rows_without_alts_untouched():
    rows = [(0, 0, {}), _row([[1.0], [-1.0]], [[0]])]
    act = th.tensor([[0.25], [0.0]])
    share = SymmetricPPO._pick_alts(rows, act, th.tensor([[0.0], [-0.5]]), th.ones(2, 1))
    assert act.tolist() == [[0.25], [-1.0]]
    assert share == 0.0


def test_shown_stroke_weighted_by_outcome():
    # worker 0 was shown stroke 7 (left, index 1) and 8 (right, index 0); 7 landed (on a later row), 8 never
    # reported: the left dims weigh IMITATE_HIT, the right IMITATE_MISS, other dims 1; nearest picking skips it
    from sumo.symmetric_ppo import IMITATE_HIT, IMITATE_MISS
    shown = {"alts": np.array([[1.0, 1.0, 1.0], [-1.0, -1.0, -1.0]], dtype=np.float32),
             "alt_groups": [np.array([0]), np.array([1])], "shown": True, "strokes": [[7, 1], [8, 0]]}
    later = {"stroke_done": [[7, True], [8, False]]}
    other = {"stroke_done": [[7, False]]}           # (another worker's stroke 7: not this one)
    rows = [(0, 0, shown), (1, 0, later), (0, 1, other)]
    dw, landed = SymmetricPPO._stroke_weights(rows, (3, 3))
    assert np.allclose(dw[0], [IMITATE_HIT, IMITATE_MISS, 1.0])
    assert (dw[1:] == 1.0).all() and landed == 0.5
    act = th.tensor([[1.0, -1.0, 1.0]] + [[0.0] * 3] * 2)
    assert SymmetricPPO._pick_alts(rows, act, th.zeros(3, 3), th.ones(3, 3)) is None
    assert act[0].tolist() == [1.0, -1.0, 1.0]


def test_no_shown_rows():
    assert SymmetricPPO._stroke_weights([(0, 0, {"alts": np.zeros((2, 2))})], (1, 2)) == (None, None)
