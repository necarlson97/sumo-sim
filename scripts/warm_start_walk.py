"""Warm-start a policy's walk command (actions 32-34) by imitation, before PPO.

    python scripts/warm_start_walk.py --init runs/median_stand_perturbed/best.zip \
        --out runs/median_walk_forward/latest.zip [--wrestler median]

Kickstarting / behaviour cloning (Schmitt et al. 2018; Rajeswaran et al. 2018):
a policy that has never used the walk command won't find it by noise alone (the
first walk_forward runs stood still). So before training, the walk outputs are
taught the obvious mapping -- "ask the footstep generator for the commanded
velocity", i.e. command / max speed on each axis, and 0 where there's nothing to
walk to. While walking, the other outputs are taught the walk lab's controller:
neutral targets and its efforts (the balance stages' posture tricks, like
pressing both feet into the floor, cancel the generator's steps). Where there's
nothing to walk to, they're held to what the policy already did.

1. The --init policy is widened to today's layout if it's older (train.load_init).
2. States are collected in the walk stages (forward, backward, strafe both ways,
   still) and the balance stages, with the walk stages' walking starts on. Each
   state is labelled with the expert's action: walking, the lab controller;
   otherwise the original policy (a frozen copy) with a zero walk command.
3. The actor is fitted to the labels; the critic is untouched. Then DAgger
   (Ross et al. 2011): the next rounds are driven by the fitted policy itself
   (half the episodes, then all), still labelled by the expert, and everything
   is refitted -- so it learns to recover from the states its own mistakes lead
   to, not just the expert's. Each learner round prints how long the learner
   stayed up and how well it tracked.
4. Saved with its VecNormalize stats as --out (+ _vecnormalize.pkl), ready for
   train.py --init / the ladder (a run dir's latest.zip is where a rung resumes).
"""
from __future__ import annotations

import argparse
import copy
import os
import pickle
import sys
import time

import numpy as np
import torch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

from stable_baselines3.common.vec_env import DummyVecEnv, VecNormalize  # noqa: E402

from sumo import roster  # noqa: E402
from sumo.env import SELF_DIM, SELF_DIM_PRE_GAIT, SumoEnv  # noqa: E402
from sumo.wrestler import A_EFFORT, A_GAIT, N_ACTIONS  # noqa: E402
from walk_lab import tuned_effort  # noqa: E402
from train import load_init, widen_obs_rms  # noqa: E402

# (stage, forced goal or None, episodes)
COLLECT = [("walk_forward", "forward", 40), ("walk_backward", "backward", 30), ("strafe", "strafe_left", 25),
           ("strafe", "strafe_right", 25), ("walk_forward", "still", 15), ("stand_perturbed", None, 15),
           ("shikiri_rise", None, 10)]
WALK_LOG_STD = -1.2       # action noise on the walk outputs after the warm start
MIN_LOG_STD = -0.9        # and at least this on the rest (as the ladder gives a fresh walk rung)


def actor_mean(policy, obs_t):
    feats = policy.extract_features(obs_t, policy.pi_features_extractor)
    return policy.action_net(policy.mlp_extractor.forward_actor(feats))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--wrestler", default="median")
    ap.add_argument("--max-steps", type=int, default=300, help="per collected episode")
    ap.add_argument("--epochs", type=int, default=15, help="per DAgger round")
    ap.add_argument("--rounds", type=int, default=4, help="DAgger rounds (the first is plain imitation)")
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--walk-weight", type=float, default=4.0)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    ath = [roster.resolve_athlete(args.wrestler)] if args.wrestler else None

    venv = VecNormalize(DummyVecEnv([lambda: SumoEnv("walk_forward", athletes=ath)]), training=False)
    model = load_init(args.init, venv, dict(n_steps=64, batch_size=64, device="cpu", verbose=0))
    with open(args.init[:-4] + "_vecnormalize.pkl", "rb") as f:
        vn = pickle.load(f)
    rms = widen_obs_rms(vn)
    flat = (rms.var < 1e-6) & (np.abs(rms.mean) < 1e-6)       # as train.py: never-varied inputs at raw size
    rms.mean[flat], rms.var[flat] = 0.0, 1.0
    venv.obs_rms, venv.ret_rms = rms, vn.ret_rms
    venv.clip_obs, venv.epsilon, venv.norm_reward = vn.clip_obs, vn.epsilon, vn.norm_reward
    norm = lambda o: np.clip((o - rms.mean) / np.sqrt(rms.var + vn.epsilon), -vn.clip_obs, vn.clip_obs)  # noqa: E731
    policy = model.policy
    teacher = copy.deepcopy(policy).eval()
    lab = np.zeros(N_ACTIONS)              # the walk lab's controller (scripts/walk_lab.py)
    eff = tuned_effort()
    lab[A_EFFORT] = 2.0 * np.array([eff["hands"], eff["hands"], eff["feet"], eff["feet"], eff["head"]]) - 1.0

    def expert(st, env, o) -> np.ndarray:
        """What to imitate: walking, the lab controller with the episode's walk
        command; otherwise the original policy with a zero walk command."""
        if hasattr(st, "walk_command") and not st.still:
            a = lab.copy()
            a[A_GAIT] = st.walk_command(env)
            return a
        with torch.no_grad():
            a = actor_mean(teacher, torch.as_tensor(o[None]))[0].numpy()
        a[A_GAIT] = 0.0
        return a

    def collect(learner_share: float):
        """One round: episodes over COLLECT, each driven by the expert or (with
        probability learner_share) by the policy being fitted -- always labelled
        with the expert's action for the state actually reached (DAgger)."""
        X, T, report = [], [], []
        for stage, goal, episodes in COLLECT:
            env = SumoEnv(stage, athletes=ath)
            st = env.stage
            if goal is not None:
                st.force_goal = goal
            env.set_progress(0)                  # walking starts on (and the head-cost ramp at 0)
            st.aid_modes = ()                    # no training pull while collecting
            st.assist_modes = ()
            n0, tracks, lens = len(X), [], []
            for ep in range(episodes):
                obs, _ = env.reset(seed=int(rng.integers(1 << 30)))
                learner = rng.random() < learner_share
                tr, k = [], 0
                for k in range(args.max_steps):
                    o = norm(obs).astype(np.float32)
                    target = expert(st, env, o)
                    X.append(o)
                    T.append(target.astype(np.float32))
                    if learner:
                        with torch.no_grad():
                            a = actor_mean(policy, torch.as_tensor(o[None]))[0].numpy()
                    else:
                        a = target
                    obs, _, term, trunc, info = env.step(a)
                    tr.append(info.get("track", 0.0))
                    if term or trunc:
                        break
                if learner:
                    tracks.append(float(np.mean(tr)))
                    lens.append((k + 1) * env.dt)
            msg = f"  {stage:16s} {str(goal):12s} {len(X) - n0:6d} states"
            if lens:
                msg += f"   learner: up {np.mean(lens):4.1f} s of {args.max_steps * env.dt:.0f}, track {np.mean(tracks):+.2f}"
            report.append(msg)
        for m in report:
            print(m, flush=True)
        return X, T

    # ---------------------------------------------------------------- DAgger rounds
    params = list(policy.mlp_extractor.policy_net.parameters()) + list(policy.action_net.parameters())
    opt = torch.optim.Adam(params, lr=args.lr)
    w = torch.ones(N_ACTIONS)
    w[A_GAIT] = args.walk_weight
    leak = slice(SELF_DIM_PRE_GAIT, SELF_DIM)
    X_all, T_all = [], []
    for rnd in range(args.rounds):
        t0 = time.time()
        share = 0.0 if rnd == 0 else (0.5 if rnd == 1 else 1.0)
        print(f"round {rnd}: {'expert' if share == 0 else f'{share:.0%} learner'} episodes", flush=True)
        Xr, Tr = collect(share)
        X_all += Xr
        T_all += Tr
        X = torch.as_tensor(np.array(X_all))
        T = torch.as_tensor(np.array(T_all))
        # copycat guard (behaviour cloning with action history): the last walk
        # command and the generator's phase / engagement give the answer away
        # (walking now <=> walking a step ago), so a network fitted to them never
        # starts a walk from a standstill. Scramble them across the dataset: the walk
        # has to be read off the velocity command. PPO can learn to use them later.
        X[:, leak] = X[torch.randperm(len(X)), leak]
        n = len(X)
        policy.train()
        for epoch in range(args.epochs):
            perm = torch.randperm(n)
            for i in range(0, n, 512):
                idx = perm[i:i + 512]
                loss = (w * (actor_mean(policy, X[idx]) - T[idx]) ** 2).mean()
                opt.zero_grad()
                loss.backward()
                opt.step()
        policy.eval()
        with torch.no_grad():
            mu = torch.cat([actor_mean(policy, X[i:i + 4096]) for i in range(0, n, 4096)])
            walk = float(((mu[:, A_GAIT] - T[:, A_GAIT]) ** 2).mean())
            rest = float(((mu[:, :A_GAIT.start] - T[:, :A_GAIT.start]) ** 2).mean())
        print(f"  fitted on {n} states: walk mse {walk:.4f}, rest mse {rest:.5f}  ({time.time() - t0:.0f}s)", flush=True)

    with torch.no_grad():
        policy.log_std.clamp_(min=MIN_LOG_STD)
        policy.log_std[A_GAIT] = WALK_LOG_STD

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    model.save(args.out)
    from sumo.env import OBS_LAYOUT
    venv.obs_layout = OBS_LAYOUT
    venv.save(args.out[:-4] + "_vecnormalize.pkl")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
