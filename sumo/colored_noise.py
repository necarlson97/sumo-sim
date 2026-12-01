"""Temporally correlated exploration noise for PPO (train.py --noise-beta).

PPO's actions are the policy's mean plus std x eps, eps ~ N(0, 1) drawn fresh every
control step (white noise). Here eps comes from a per-worker sequence with power
spectral density ~ 1 / f^beta, one per action dimension, unit variance per step, so
every action's marginal is still N(mean, std) and the log-probabilities PPO uses stay
as they are; only the steps' noise is correlated in time. beta 0 is white noise
(SB3's), 1 pink, 2 red (Brownian-like).

Why: at the 2026-11-30 humanize stall (H 0.41, the gains factor lowering the joint
damping) the deterministic policy kept nearly all its success on the rehearsed balance
stages while the sampled one, as training plays them, fell to 1-6%: white noise at the
policy's std (~0.48, the hands' 0.65-0.79) makes the asked hand targets jerk ~4000 m/s^2,
energy the less damped body can't soak up (runs/probe/human/gains_probe.py, modes s / sr;
docs/body_pipeline.md "Pacing"). Correlated noise keeps the same per-step spread for
exploring but moves its power to low frequencies, where the body and the policy can
follow or correct it. Hollenstein et al. 2024 ("Colored noise in PPO", AAAI) found
beta ~0.5 best for PPO across continuous-control tasks (white and pink both worse);
Eberhard et al. 2023 ("Pink noise is all you need") the same idea off-policy.

A sequence is drawn per episode (`reset` at each episode's end) and redrawn if an
episode outlives it. Gaussian sequences by the Timmer & Koenig (1995) method, as the
`colorednoise` package does it, normalised to unit variance by the spectrum's
theoretical sigma."""
from __future__ import annotations

import numpy as np


def powerlaw_gaussian(beta: float, n: int, dim: int, rng: np.random.Generator) -> np.ndarray:
    """(n, dim) unit-variance Gaussian noise, each column with PSD ~ 1 / f^beta."""
    f = np.fft.rfftfreq(n)
    f[0] = 1.0 / n                               # (the lowest frequency the length holds)
    s = f ** (-beta / 2.0)
    w = s[1:].copy()
    w[-1] *= (1 + (n % 2)) / 2.0                 # (the Nyquist bin counts once for even n)
    sigma = 2.0 * np.sqrt(np.sum(w ** 2)) / n
    sr = rng.standard_normal((dim, len(f))) * s
    si = rng.standard_normal((dim, len(f))) * s
    if n % 2 == 0:
        si[:, -1] = 0.0
        sr[:, -1] *= np.sqrt(2.0)
    si[:, 0] = 0.0
    sr[:, 0] *= np.sqrt(2.0)
    x = np.fft.irfft(sr + 1j * si, n=n, axis=-1) / sigma
    return np.ascontiguousarray(x.T, dtype=np.float32)


class ColoredNoise:
    """One worker's eps stream: `next()` per control step, `reset()` at an episode's end."""

    def __init__(self, beta: float, dim: int, seed: int, length: int = 2048):
        self.beta, self.dim, self.length = float(beta), int(dim), int(length)
        self.rng = np.random.default_rng(seed)
        self.reset()

    def reset(self):
        if self.beta == 0.0:
            self.buf = self.rng.standard_normal((self.length, self.dim)).astype(np.float32)
        else:
            self.buf = powerlaw_gaussian(self.beta, self.length, self.dim, self.rng)
        self.i = 0

    def next(self) -> np.ndarray:
        if self.i >= self.length:
            self.reset()
        x = self.buf[self.i]
        self.i += 1
        return x


if __name__ == "__main__":        # python -m sumo.colored_noise: std and step-to-step correlation per beta
    rng = np.random.default_rng(0)
    for b in (0.0, 0.5, 1.0, 2.0):
        x = np.concatenate([powerlaw_gaussian(b, 2048, 8, rng) for _ in range(50)])
        r1 = np.mean([np.corrcoef(x[:-1, j], x[1:, j])[0, 1] for j in range(8)])
        d = np.diff(x, axis=0).std()
        print(f"beta {b:.1f}: std {x.std():.3f}, lag-1 correlation {r1:.3f}, step-change std {d:.3f}")
