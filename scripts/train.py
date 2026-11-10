"""Train one curriculum stage with PPO (Stable-Baselines3), headless, multi-process.

  python scripts/train.py --stage stand --steps 20_000_000
  python scripts/train.py --stage shikiri_rise --init runs/stand/best.zip
  python scripts/train.py --stage sumo --init runs/static_opponent/best.zip --self-play
  python scripts/train.py --stage stand --wrestler median          # the median rikishi's body
  python scripts/train.py --stage sumo --wrestler black_otter --init runs/median_sumo/best.zip \
      --self-play --opponent-wrestlers roster                        # fine-tune one rikishi

Outputs under runs/<run-name>/:
  checkpoints/step_<N>.zip (+ _vecnormalize.pkl)   periodic snapshots
  latest.zip / best.zip (+ _vecnormalize.pkl)      resume / promote to the next stage
  pool/                                            self-play opponent snapshots
  tb/                                              tensorboard logs
"""
from __future__ import annotations

import argparse
import collections
import os
import shutil
import sys
import time

import numpy as np
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor, VecNormalize

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo import roster  # noqa: E402
from sumo.stages import CURRICULUM  # noqa: E402
from sumo.training import MP_START, make_env_fns  # noqa: E402


def save_pair(model: PPO, venv: VecNormalize, base: str):
    model.save(base + ".zip")
    venv.save(base + "_vecnormalize.pkl")


class SaveCallback(BaseCallback):
    """Periodic checkpoints, rolling 'latest', 'best' by mean episode return on the
    stage being trained (rehearsal envs are reported separately), and (for
    self-play) snapshots into the opponent pool."""

    def __init__(self, run_dir: str, every: int, pool_every: int | None, env_stages: list[str]):
        super().__init__()
        self.run_dir, self.every, self.pool_every = run_dir, every, pool_every
        self.env_stages = env_stages
        self.episodes = {st: collections.deque(maxlen=100) for st in dict.fromkeys(env_stages)}
        self.best = -np.inf
        self.last_save = 0
        self.last_pool = 0
        self.t0 = time.time()
        self.n0 = None          # timestep count at start (non-zero when resuming)
        os.makedirs(os.path.join(run_dir, "checkpoints"), exist_ok=True)

    def _on_step(self) -> bool:
        n = self.num_timesteps
        if self.n0 is None:
            self.n0 = n
        for i, info in enumerate(self.locals.get("infos", [])):
            ep = info.get("episode")
            if ep is not None:
                self.episodes[self.env_stages[i]].append((ep["r"], ep["l"]))
        venv = self.model.get_env()
        if n - self.last_save >= self.every:
            self.last_save = n
            save_pair(self.model, venv, os.path.join(self.run_dir, "checkpoints", f"step_{n}"))
            save_pair(self.model, venv, os.path.join(self.run_dir, "latest"))
            buf = self.episodes[self.env_stages[0]]
            if len(buf) >= 20:
                mean_r = float(np.mean([e[0] for e in buf]))
                mean_l = float(np.mean([e[1] for e in buf]))
                sps = (n - self.n0) / (time.time() - self.t0)
                extra = "".join(f"  | {st}: {np.mean([e[0] for e in b]):.0f}/{np.mean([e[1] for e in b]):.0f}"
                                for st, b in list(self.episodes.items())[1:] if b)
                # share of sampled actions outside [-1, 1]: creeping up means the policy is
                # drifting toward bang-bang control (the action-bound penalty should hold it low)
                sat = float(np.mean(np.abs(self.model.rollout_buffer.actions) > 1.0))
                print(f"[{n:>10d}] mean return {mean_r:8.2f}  mean len {mean_l:7.1f}  {sps:6.0f} steps/s"
                      f"  sat {sat:.2f}{extra}", flush=True)
                if mean_r > self.best:
                    self.best = mean_r
                    save_pair(self.model, venv, os.path.join(self.run_dir, "best"))
        if self.pool_every and n - self.last_pool >= self.pool_every:
            self.last_pool = n
            pool = os.path.join(self.run_dir, "pool")
            os.makedirs(pool, exist_ok=True)
            save_pair(self.model, venv, os.path.join(pool, f"opp_{n:012d}"))
        return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="stand", choices=CURRICULUM)
    ap.add_argument("--steps", type=float, default=20e6)
    ap.add_argument("--n-envs", type=int, default=10)
    ap.add_argument("--run-name", default=None)
    ap.add_argument("--init", default=None, help="zip to start from (previous stage or resume)")
    ap.add_argument("--opponent", default=None, help="frozen opponent zip (static_opponent stage)")
    ap.add_argument("--self-play", action="store_true", help="opponent sampled from runs/<run>/pool")
    ap.add_argument("--rehearse", default="",
                    help="comma-separated earlier stages kept in training on some workers (anti-forgetting)")
    ap.add_argument("--rehearse-frac", type=float, default=0.25, help="share of workers that rehearse")
    ap.add_argument("--wrestler", default=None,
                    help="train as this body: 'median' or a wrestler id from data/wrestlers "
                         "(default: the BodyConfig defaults, untagged)")
    ap.add_argument("--opponent-wrestlers", default=None,
                    help="opponent bodies, redrawn each episode: 'roster' (everyone but --wrestler), "
                         "'median', or comma-separated wrestler ids")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--save-every", type=float, default=500_000)
    ap.add_argument("--torch-threads", type=int, default=2)
    ap.add_argument("--lr", type=float, default=3e-4)
    args = ap.parse_args()

    torch.set_num_threads(args.torch_threads)
    run = args.run_name or args.stage
    run_dir = os.path.join("runs", run)
    os.makedirs(run_dir, exist_ok=True)

    stage_kwargs = {}
    pool_every = None
    if args.opponent:
        stage_kwargs["opponent_path"] = os.path.abspath(args.opponent)
    if args.self_play:
        pool = os.path.abspath(os.path.join(run_dir, "pool"))
        os.makedirs(pool, exist_ok=True)
        if args.init:   # seed the pool so the first opponent isn't a zero-action dummy
            shutil.copy(args.init, os.path.join(pool, "opp_000000000000.zip"))
            vn = args.init[:-4] + "_vecnormalize.pkl"
            if os.path.exists(vn):
                shutil.copy(vn, os.path.join(pool, "opp_000000000000_vecnormalize.pkl"))
        stage_kwargs["opponent_pool"] = pool
        pool_every = 1_000_000

    env_kwargs = {}
    if args.wrestler:
        env_kwargs["athletes"] = [roster.resolve_athlete(args.wrestler)]
    if args.opponent_wrestlers:
        if args.opponent_wrestlers == "roster":
            ids = [w for w in roster.load_wrestlers() if w != args.wrestler]
        else:
            ids = args.opponent_wrestlers.split(",")
        env_kwargs["opponent_athletes"] = [roster.resolve_athlete(w) for w in ids]
        print(f"opponents: {len(ids)} wrestler bodies", flush=True)

    rehearse = [r for r in args.rehearse.split(",") if r]
    for r in rehearse:
        assert r in CURRICULUM, f"unknown stage {r}"
    n_reh = round(args.n_envs * args.rehearse_frac) if rehearse else 0
    env_stages = [args.stage] * (args.n_envs - n_reh) + [rehearse[i % len(rehearse)] for i in range(n_reh)]
    env_fns = []
    for i, st in enumerate(env_stages):
        env_fns += make_env_fns(st, 1, args.seed + i, stage_kwargs if st == args.stage else None, env_kwargs)
    print("workers:", dict(collections.Counter(env_stages)), flush=True)
    venv = SubprocVecEnv(env_fns, start_method=MP_START)
    venv = VecMonitor(venv)
    venv = VecNormalize(venv, norm_obs=True, norm_reward=True, clip_obs=10.0, gamma=0.99)

    n_steps = 512
    ppo_kwargs = dict(
        n_steps=n_steps, batch_size=n_steps * args.n_envs // 4, n_epochs=5,
        learning_rate=args.lr, gamma=0.99, gae_lambda=0.95, clip_range=0.2,
        ent_coef=0.0, vf_coef=0.5, max_grad_norm=0.5, target_kl=0.03,
        tensorboard_log=os.path.join(run_dir, "tb"), seed=args.seed, device="cpu", verbose=0,
    )
    if args.init:
        print(f"initialising from {args.init}")
        # custom action_space: older policies were saved with [-1, 1] bounds
        model = PPO.load(args.init, env=venv, custom_objects={"action_space": venv.action_space},
                         **{k: v for k, v in ppo_kwargs.items() if k != "seed"})
        vn = args.init[:-4] + "_vecnormalize.pkl"
        if os.path.exists(vn):
            old = VecNormalize.load(vn, venv.venv)
            venv.obs_rms = old.obs_rms          # keep observation scaling consistent
    else:
        policy_kwargs = dict(net_arch=dict(pi=[512, 256, 128], vf=[512, 256, 128]),
                             activation_fn=torch.nn.ELU, log_std_init=-1.0)
        model = PPO("MlpPolicy", venv, policy_kwargs=policy_kwargs, **ppo_kwargs)

    cb = SaveCallback(run_dir, int(args.save_every), pool_every, env_stages)
    print(f"training stage '{args.stage}' -> {run_dir} with {args.n_envs} envs", flush=True)
    try:
        model.learn(total_timesteps=int(args.steps), callback=cb, tb_log_name=args.stage,
                    reset_num_timesteps=not bool(args.init))
    finally:
        save_pair(model, venv, os.path.join(run_dir, "latest"))
        venv.close()


if __name__ == "__main__":
    main()
