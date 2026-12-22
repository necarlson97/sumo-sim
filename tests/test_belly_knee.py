"""The belly's knee (BELLY_RMAX, 2026-12-20; sumo/body_density.py `belly_deepen`): heavier is always
deeper, smoothly (no jump, no kink) in weight and height, BMI 60 and under untouched, the back, width and bottom kept."""
import numpy as np

import sumo  # noqa: F401
from sumo import body_density as bd


def _deepen(height, mass, rmax=None):
    """belly_deepen from a girth-model radius that grows with the BMI as the girth solve's does (fitted to its
    Takakeisho and Ichinojo), with the knee at its value or `rmax` (R, S); NO_KNEE puts it past any belly."""
    k = height / 1.8
    r0 = (0.118 + 0.00166 * (mass / height ** 2)) * k
    old = bd.BELLY_RMAX, bd.BELLY_RMAX_SLOPE
    if rmax is not None:
        bd.BELLY_RMAX, bd.BELLY_RMAX_SLOPE = rmax
    try:
        return r0, bd.belly_deepen(r0, 0.0, k, height, mass)
    finally:
        bd.BELLY_RMAX, bd.BELLY_RMAX_SLOPE = old


NO_KNEE = (10.0, 0.3)


def test_value():
    assert (bd.BELLY_RMAX, bd.BELLY_RMAX_SLOPE) == (0.275, 0.3)


def test_monotone_and_smooth():
    for h in (1.68, 1.76, 1.84, 1.94, 2.04):
        # (from BMI 40: the deepening itself starts with a kink at BELLY_BMI0, 35, max(0, BMI - 35), since 2026-12-16)
        kg = np.linspace(40.0 * h * h, 320.0, 2301)
        r = np.array([_deepen(h, m)[1][0] for m in kg])
        d1 = np.diff(r)
        assert (d1 > 0).all(), f"{h} m: deeper with weight"
        d2 = np.diff(d1)
        # no kink: the rate never changes by more than a small share of itself from one step (~0.1 kg) to the next
        assert np.abs(d2).max() < 0.02 * d1.max(), f"{h} m: a kink of {np.abs(d2).max() / d1.max():.3f}"


def test_light_untouched():   # (to rounding: the bends are exactly 0 below their bands)
    for h in (1.68, 1.84, 2.04):
        for bmi, tol in ((25.0, 1e-12), (34.0, 1e-12), (45.0, 1e-12), (55.0, 1e-12), (60.0, 1e-3)):
            m = bmi * h * h
            got, was = _deepen(h, m)[1][0], _deepen(h, m, NO_KNEE)[1][0]
            assert abs(got - was) <= tol, (h, bmi, got - was)


def test_back_width_bottom_kept():
    for h, m in ((1.84, 285.0), (1.68, 285.0), (2.04, 285.0), (1.75, 165.0)):
        r0, (r, x, hl, rise) = _deepen(h, m)
        k = h / 1.8
        assert abs((x - r) - (0.0 - r0)) < 1e-12              # the back stays put
        assert abs((hl + r) - (0.07 * k + r0)) < 1e-12        # the width
        assert abs(rise - bd.BELLY_LIFT * (r - r0)) < 1e-12   # the bottom (LIFT 1)
        assert hl > 0.0
