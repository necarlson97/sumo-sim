"""VecNormalize running stats with some inputs' statistics held fixed (train.py, env.FROZEN_OBS).

Its own module (imported by train.py, and by unpickling a _vecnormalize.pkl that holds one),
so sumo/training.py's workers stay free of torch / SB3 imports."""
from __future__ import annotations

import numpy as np
from stable_baselines3.common.running_mean_std import RunningMeanStd


class FrozenColsRMS(RunningMeanStd):
    """RunningMeanStd whose `frozen_cols` keep `frozen_mean` / `frozen_var`: every update puts
    them back, so a policy reads those inputs on the scale it trained on, whatever new ranges a
    rung brings (the run's speeds in the asked velocity, docs/running.md)."""

    def update(self, arr) -> None:
        super().update(arr)
        self.mean[self.frozen_cols], self.var[self.frozen_cols] = self.frozen_mean, self.frozen_var


def freeze_obs_stats(rms: RunningMeanStd, cols) -> FrozenColsRMS:
    """`rms` as a FrozenColsRMS holding `cols` at their current mean and variance (already
    frozen ones keep their saved values)."""
    if isinstance(rms, FrozenColsRMS):
        return rms
    out = FrozenColsRMS.__new__(FrozenColsRMS)
    out.__dict__.update(rms.__dict__)
    out.frozen_cols = np.asarray(cols)
    out.frozen_mean = rms.mean[out.frozen_cols].copy()
    out.frozen_var = rms.var[out.frozen_cols].copy()
    return out
