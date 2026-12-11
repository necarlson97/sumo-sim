"""VecNormalize running stats with some inputs' statistics held fixed (train.py, env.FROZEN_OBS).

Its own module (imported by train.py, and by unpickling a _vecnormalize.pkl that holds one),
so sumo/training.py's workers stay free of torch / SB3 imports."""
from __future__ import annotations

import numpy as np
from stable_baselines3.common.running_mean_std import RunningMeanStd


def _cap(rms) -> None:
    """A finite memory (`window` samples, set by train.py --obs-window): the running count is held at
    the window before each update, so the stats follow the last ~window samples instead of averaging
    every sample since the first rung (which froze them, bad values included: docs/capacity.md "Stale
    normalizers"). Absent or 0: the plain running average."""
    w = rms.__dict__.get("window", 0)
    if w and rms.count > w:
        rms.count = float(w)


class WindowedRMS(RunningMeanStd):
    """RunningMeanStd with a finite memory (_cap): the reward normalizer's (VecNormalize.ret_rms)."""

    def update(self, arr) -> None:
        _cap(self)
        super().update(arr)


def windowed(rms: RunningMeanStd, window: float) -> RunningMeanStd:
    """`rms` (a FrozenColsRMS or plain RunningMeanStd) remembering ~`window` samples from now on."""
    if not isinstance(rms, (FrozenColsRMS, WindowedRMS)):
        out = WindowedRMS.__new__(WindowedRMS)
        out.__dict__.update(rms.__dict__)
        rms = out
    rms.window = float(window)
    return rms


def trusted(rms: RunningMeanStd, count: float) -> RunningMeanStd:
    """`rms` treated as measured over `count` samples (its count raised to it, never lowered), so the
    next samples move it by the share they would have among `count`. A distilled student's normalizer
    is measured over ~1e7 states: left at that count, one 12M-step rung re-measured it from that rung's
    mix (median input scale +34%) and the student lost recover and harder_perturbed with its weights
    intact (docs/multi_expert.md "Normalizer"). With a window of the same size: a long memory."""
    rms.count = max(float(rms.count), float(count))
    return rms


class FrozenColsRMS(RunningMeanStd):
    """RunningMeanStd whose `frozen_cols` keep `frozen_mean` / `frozen_var`: every update puts
    them back, so a policy reads those inputs on the scale it trained on, whatever new ranges a
    rung brings (the run's speeds in the asked velocity, docs/running.md). With a `window`
    (train.py --obs-window), a finite memory (_cap)."""

    def update(self, arr) -> None:
        _cap(self)
        super().update(arr)
        self.mean[self.frozen_cols], self.var[self.frozen_cols] = self.frozen_mean, self.frozen_var


def freeze_obs_stats(rms: RunningMeanStd, cols) -> FrozenColsRMS:
    """`rms` as a FrozenColsRMS holding `cols` at their current mean and variance (already
    frozen ones keep their saved values; columns of `cols` not yet frozen join them)."""
    if isinstance(rms, FrozenColsRMS):
        add = np.setdiff1d(np.asarray(cols, dtype=int), rms.frozen_cols)
        if len(add):
            rms.frozen_cols = np.concatenate([np.asarray(rms.frozen_cols, dtype=int), add])
            rms.frozen_mean = np.concatenate([rms.frozen_mean, rms.mean[add]])
            rms.frozen_var = np.concatenate([rms.frozen_var, rms.var[add]])
        return rms
    out = FrozenColsRMS.__new__(FrozenColsRMS)
    out.__dict__.update(rms.__dict__)
    out.frozen_cols = np.asarray(cols)
    out.frozen_mean = rms.mean[out.frozen_cols].copy()
    out.frozen_var = rms.var[out.frozen_cols].copy()
    return out
