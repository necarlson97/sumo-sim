"""The elbows' swivel (wrestler.A_SWIVEL, BodyTune.elbow_swivel): inert when off, and when on the elbow turns
about the shoulder-hand line while the hand stays on its target, mirrored side to side."""
from dataclasses import replace

import numpy as np
import pytest

from sumo.mirror import ACT
from sumo.wrestler import A_SWIVEL, A_TARGETS, N_ACTIONS, SWIVEL_OUT, SWIVEL_RANGE


@pytest.fixture(scope="module")
def wrestler():
    from sumo.env import SumoEnv
    env = SumoEnv("stand", record=False)
    env.reset(seed=1)
    return env.me, env.data


def _settle(w, d, a, steps=60):
    w.reset_control()
    for _ in range(steps):                     # (the IK is warm-started: it settles over control steps)
        w.set_action(a, 1 / 30)
        w.plan(d)


def _action(hand_l, hand_r, sw):
    a = np.zeros(N_ACTIONS)
    a[A_TARGETS.start:A_TARGETS.start + 3] = hand_l
    a[A_TARGETS.start + 3:A_TARGETS.start + 6] = hand_r
    a[A_SWIVEL] = sw
    return a


def _swivel_now(w, k):
    """Arm k's elbow angle about its shoulder-target line (rad), measured as Wrestler._swivel_step aims it."""
    ik = w._ik
    S, E = ik.xanchor[w.arm_jid[k, 0]], ik.xanchor[w.arm_jid[k, 1]]
    u = w.targets_local[k] - S
    u = u / np.linalg.norm(u)
    s = w.mirror_y[k]
    ref = np.array([0.0, SWIVEL_OUT * s, -1.0])
    ref -= (ref @ u) * u
    ref /= np.linalg.norm(ref)
    b = s * np.cross(u, ref)
    e = E - S
    return float(np.arctan2(e @ b, e @ ref))


def test_off_is_inert(wrestler):
    w, d = wrestler
    w.set_tune(replace(w.tune, elbow_swivel=False))
    _settle(w, d, _action((-0.3, -0.5, 0.3), (0.2, 0.3, 0.2), [0.0, 0.0]))
    q0 = w.q_des.copy()
    _settle(w, d, _action((-0.3, -0.5, 0.3), (0.2, 0.3, 0.2), [1.5, -1.0]))
    assert np.array_equal(q0, w.q_des)


# (with the girdle on, as on the new body since its bake 2026-12-16: the folded arm, target (-0.2, 0, 0.8), 0.2 m from
# the lifted shoulder, misses by 0.16 m at any swivel from 0.5 up: a known fault, the IK stuck at a limit)
@pytest.mark.parametrize("sw", [-1.0, 0.0,
                                pytest.param(1.0, marks=pytest.mark.xfail(reason="girdle + swivel: folded arm misses", strict=True)),
                                pytest.param(2.0, marks=pytest.mark.xfail(reason="girdle + swivel: folded arm misses", strict=True))])
def test_hand_stays_on_target(wrestler, sw):
    w, d = wrestler
    w.set_tune(replace(w.tune, elbow_swivel=True))
    for hand in ((-0.3, -0.5, 0.3), (-0.2, 0.0, 0.8), (0.2, 0.3, 0.2)):
        _settle(w, d, _action(hand, hand, [sw, sw]))
        for k, e in enumerate(("hand_l", "hand_r")):
            assert np.linalg.norm(w._ik.site_xpos[w.site[e]] - w.targets_local[k]) < 0.005


def test_elbow_follows_swivel(wrestler):
    w, d = wrestler
    w.set_tune(replace(w.tune, elbow_swivel=True))
    hand = (0.2, 0.3, 0.2)                       # a bent arm, its shoulder off its limits for these
    for sw in (-0.5, 0.0, 0.5):
        _settle(w, d, _action(hand, hand, [sw, sw]))
        for k in (0, 1):
            assert abs(_swivel_now(w, k) - sw * SWIVEL_RANGE) < 0.15


def test_mirrored(wrestler):
    w, d = wrestler
    w.set_tune(replace(w.tune, elbow_swivel=True))
    a = _action((0.2, 0.3, 0.2), (-0.1, 0.1, 0.4), [0.6, -0.3])
    _settle(w, d, a)
    got = [_swivel_now(w, 0), _swivel_now(w, 1)]
    _settle(w, d, ACT(a))
    assert np.allclose([_swivel_now(w, 1), _swivel_now(w, 0)], got, atol=1e-6)
