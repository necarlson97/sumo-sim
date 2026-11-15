"""Small numeric helpers for the per-step hot paths.

np.clip is built for arrays: on a single number it costs a few microseconds of
dispatch (~50x a plain min/max), and the env called it ~70 times per control
step. Use `clamp` for scalars and `clip` for small arrays.
"""
from __future__ import annotations

import numpy as np


def clamp(x, lo, hi):
    """x limited to [lo, hi], for scalars. Same result as np.clip, NaN included
    (a NaN x comes back as NaN: every comparison with it is False, so max and min
    keep their first argument)."""
    return min(max(x, lo), hi)


def clip(x, lo, hi):
    """np.clip for small arrays on the hot paths: the same values (np.clip is
    minimum(maximum(x, lo), hi), NaN included), without its ~3 us of dispatch."""
    return np.minimum(np.maximum(x, lo), hi)
