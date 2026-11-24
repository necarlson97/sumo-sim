"""Seeding the sprint output (wrestler.A_SPRINT) of a policy that has never used it.

A policy widened to the sprint (train.py load_init) starts with a zero row and bias on it and
a small noise (NEW_ACTION_LOG_STD), under the gait's 0.1 dead zone: it never sprints, so
PPO never sees a run pay, and the intent label's trust-region steps are too small to win
(the run rung, 2026-11-23: unmoved after 5M steps; the march's first try, step_apart v1, the
same). As the march's second try did (scripts/step_apart.py seed_march), the row is fitted
instead, by ridge regression on the policy's last hidden layer, so the run rung starts with
a sprint already doing what its label asks:

- on the run stage's states, the intent sprint (env._intent_row's: the sprint asking the
  gait for the asked speed), where it's above 0; else OFF;
- on the rehearsed stages' states, OFF (no run asked).

OFF is below 0, not at it, so the noise (SEED_LOG_STD) rarely crosses the dead zone where
no run is asked. The states come from the policy itself driving each stage (its sprint at
0). The fit is saved (`save` / `load`) in the run's folder, so every chunk can put the same
row on the anchor's frozen teacher (load_init gives it a zero row): rehearsal states are
then anchored to the seeded "off", not to 0 at the dead zone's edge.
"""
from __future__ import annotations

import numpy as np

OFF = -0.2               # the sprint action asking for no run, with a margin under the dead zone
SEED_LOG_STD = -1.5      # std 0.22: from OFF, ~9% of steps cross the 0.1 dead zone
RUN_EPISODES = 24
REHEARSE_EPISODES = 1
MAX_STEPS = 500          # per episode (the run's 10 s)
# the run's states weigh RUN_WEIGHT x all the rehearsal's together, and the fit is then
# calibrated on them (a linear map of fit -> label): the plain ridge (weight 1, uncalibrated)
# undershot where a run is asked, ~0.36 for a label of 0.46 on run v2's states (2026-11-23)
RUN_WEIGHT = 3.0


def _features_and_labels(pol, stage: str, episodes: int, seed0: int, run: bool):
    import torch
    from .env import SumoEnv
    net = pol.model.policy.mlp_extractor.policy_net
    env = SumoEnv(stage, body_difficulty=1.0)
    X, Y = [], []
    for i in range(episodes):
        obs, _ = env.reset(seed=seed0 + i)
        for _ in range(MAX_STEPS):
            with torch.no_grad():
                X.append(net(torch.from_numpy(pol._norm(obs))[None].float()).numpy()[0])
            y = OFF
            if run:
                v = env.stage.intent_velocity(env)
                if v is not None:
                    g, k = env.me.gait, env.me.k
                    s = g.sprint_for(v, k)
                    if s > 0.0:
                        y = g.sprint_action(s)
            Y.append(y)
            a = np.asarray(env.drive(0, pol, obs), dtype=float)
            obs, r, term, trunc, info = env.step(a)
            if term or trunc:
                break
    env.close()
    return X, Y


def fit(init_path: str, stage: str, rehearse: list[str], log=print) -> dict:
    """The sprint row (w, b) fitted for the policy at `init_path` (its _vecnormalize.pkl
    beside it), on `stage`'s states and `rehearse`'s, and the fit's stats."""
    from .opponent import FrozenPolicy
    pol = FrozenPolicy(init_path)
    X, Y = _features_and_labels(pol, stage, RUN_EPISODES, 9100, run=True)
    n_run = len(Y)
    for j, s in enumerate(rehearse):
        x, y = _features_and_labels(pol, s, REHEARSE_EPISODES, 9300 + 10 * j, run=False)
        X += x
        Y += y
    X, Y = np.array(X, dtype=np.float64), np.array(Y, dtype=np.float64)
    run = np.arange(len(Y)) < n_run
    wt = np.where(run, RUN_WEIGHT, n_run / max(1, len(Y) - n_run))
    Xb = np.hstack([X, np.ones((len(X), 1))])
    lam = 1e-2 * len(X)
    reg = lam * np.eye(Xb.shape[1])
    reg[-1, -1] = 0.0                                   # (the bias unpenalized)
    A = Xb * wt[:, None]
    wb = np.linalg.solve(Xb.T @ A + reg, A.T @ Y)
    fitv = Xb @ wb
    a, c = np.polyfit(fitv[run], Y[run], 1)            # the calibration
    wb = a * wb
    wb[-1] += c
    fitv = Xb @ wb
    r2 = 1.0 - float(np.average((fitv - Y) ** 2, weights=wt) / max(np.var(Y), 1e-9))
    on = Y > 0.0
    stats = {"steps": int(len(Y)), "run_steps": n_run, "asked_run": float(on[:n_run].mean()),
             "r2": round(r2, 3), "mean_err": round(float(np.abs(fitv - Y).mean()), 3),
             # how often the fit itself (noise aside) sprints where it should and shouldn't
             "on_where_asked": round(float((fitv[on] > 0.1).mean()) if on.any() else 0.0, 3),
             "on_where_not": round(float((fitv[~on] > 0.1).mean()) if (~on).any() else 0.0, 3),
             "mean_where_asked": round(float(fitv[on].mean()) if on.any() else 0.0, 3),
             "label_where_asked": round(float(Y[on].mean()) if on.any() else 0.0, 3),
             "calibration": (round(float(a), 3), round(float(c), 3))}
    log(f"sprint seeded by ridge on {stats['steps']} steps ({n_run} on {stage}, run asked on "
        f"{stats['asked_run']:.2f} of them; {', '.join(rehearse)} at {OFF}): R^2 {stats['r2']}, "
        f"mean |error| {stats['mean_err']}, past the dead zone where a run is asked "
        f"{stats['on_where_asked']}, where not {stats['on_where_not']}; mean where asked "
        f"{stats['mean_where_asked']} (label {stats['label_where_asked']}), calibration {stats['calibration']}")
    return {"w": wb[:-1], "b": float(wb[-1]), "stats": stats}


def save(path: str, seed: dict):
    np.savez(path, w=seed["w"], b=seed["b"])


def load(path: str) -> dict:
    z = np.load(path)
    return {"w": z["w"], "b": float(z["b"])}


def unused(policy) -> bool:
    """Whether `policy`'s (an SB3 ActorCriticPolicy) sprint row is all zero: just widened."""
    from .wrestler import A_SPRINT
    w = policy.action_net.weight[A_SPRINT].detach()
    return bool((w == 0).all()) and float(policy.action_net.bias[A_SPRINT].detach()) == 0.0


def apply(policy, seed: dict, log_std: float | None = None):
    """Put the seeded row on `policy` (and its sprint noise, if `log_std`)."""
    import torch
    from .wrestler import A_SPRINT
    with torch.no_grad():
        W = policy.action_net.weight
        W[A_SPRINT] = torch.as_tensor(seed["w"], dtype=W.dtype)
        policy.action_net.bias[A_SPRINT] = float(seed["b"])
        if log_std is not None:
            policy.log_std[A_SPRINT] = float(log_std)


def reseed(path: str, stage: str, rehearse: list[str], log=print) -> dict:
    """Refit the sprint row of the policy at `path` (already trained with it) on its own
    states and rewrite the zip in place (its _vecnormalize.pkl unchanged). The run's
    sprint_seed.npz is left alone: it is the anchor teacher's row, fitted on that network."""
    import torch
    from stable_baselines3 import PPO
    seed = fit(path, stage, rehearse, log=log)
    model = PPO.load(path, device="cpu")
    apply(model.policy, seed)
    model.save(path)
    return seed


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="refit a policy's sprint row in place (reseed)")
    ap.add_argument("path")
    ap.add_argument("--stage", default="run")
    ap.add_argument("--rehearse", default="recover,harder_perturbed,strafe,stand_perturbed,walk_backward,"
                    "walk_perturbed,crouch_walk,goto_facing,goto_opponent,drills_simple,drills_advanced")
    a = ap.parse_args()
    reseed(a.path, a.stage, [r for r in a.rehearse.split(",") if r])
