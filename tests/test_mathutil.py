"""sumo/mathutil.py: the hot-path helpers give numpy's results to the bit."""
import numpy as np

from sumo import mathutil as mu


def _vecs(n, rng):
    return rng.standard_normal((n, 3)) * rng.choice([1e-6, 1.0, 1e3], (n, 1))


def test_norm_is_bit_identical():
    rng = np.random.default_rng(0)
    for v in _vecs(5000, rng):
        assert mu.norm(v) == np.linalg.norm(v)
    assert mu.norm(np.zeros(3)) == 0.0
    x = rng.standard_normal(36)
    assert mu.norm(x) == np.linalg.norm(x)


def test_cross_is_bit_identical():
    rng = np.random.default_rng(1)
    a, b = _vecs(5000, rng), _vecs(5000, rng)
    assert np.array_equal(mu.cross(a, b), np.cross(a, b))
    for x, y in zip(a[:500], b[:500]):
        assert np.array_equal(mu.cross(x, y), np.cross(x, y))
    assert np.array_equal(mu.cross(a[:7], b[0]), np.cross(a[:7], b[0]))   # broadcast
    assert np.array_equal(mu.cross(a[0], (0.0, 0.0, 1.0)), np.cross(a[0], (0.0, 0.0, 1.0)))   # a tuple
    assert mu.norm([3, 4]) == np.linalg.norm([3, 4]) == 5.0                                   # a list of ints


def test_clamp_and_clip_match_np_clip():
    for x in (-2.0, 0.3, 5.0, float("nan")):
        assert np.array_equal(mu.clamp(x, -1.0, 1.0), np.clip(x, -1.0, 1.0), equal_nan=True)
    x = np.array([-2.0, 0.3, 5.0, np.nan])
    assert np.array_equal(mu.clip(x, -1.0, 1.0), np.clip(x, -1.0, 1.0), equal_nan=True)
