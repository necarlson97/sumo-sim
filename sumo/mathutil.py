"""Small numeric helpers for the per-step hot paths.

np.clip is built for arrays: on a single number it costs a few microseconds of
dispatch (~50x a plain min/max), and the env called it ~70 times per control
step. Use `clamp` for scalars and `clip` for small arrays.
"""
from __future__ import annotations

import math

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


def norm(x) -> float:
    """np.linalg.norm(x) of a 1-D array (or list), without its ~3 us of checks: numpy computes the same
    sqrt(x . x) (one dot, then a correctly rounded square root), so the result is bit-identical."""
    x = np.asarray(x)
    return math.sqrt(x.dot(x))


def cross(a, b):
    """np.cross of 3-vectors, or of (..., 3) stacks of them, without its moveaxis / broadcast setup.
    The same products and differences in numpy's order (c0 = a1 b2 - a2 b1, ...), so bit-identical."""
    a, b = np.asarray(a), np.asarray(b)          # (tuples and lists too, as np.cross)
    a0, a1, a2 = a[..., 0], a[..., 1], a[..., 2]
    b0, b1, b2 = b[..., 0], b[..., 1], b[..., 2]
    return np.stack([a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0], axis=-1)
