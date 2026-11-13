"""Train one curriculum stage with PPO (Stable-Baselines3), headless, multi-process.

  python scripts/train.py --stage stand --steps 20_000_000
  python scripts/train.py --stage shikiri_rise --init runs/stand/best.zip
  python scripts/train.py --stage sumo --init runs/static_opponent/best.zip --self-play
  python scripts/train.py --stage stand --wrestler median          # the median rikishi's body
  python scripts/train.py --stage sumo --wrestler black_otter --init runs/median_economy/best.zip \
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
import pickle
import shutil
import sys
import time

import numpy as np
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor, VecNormalize

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sumo import roster, run_dirs  # noqa: E402
from sumo.env import OBS_DIM, obs_columns  # noqa: E402
from sumo.wrestler import N_ACTIONS  # noqa: E402
from sumo.stages import CURRICULUM  # noqa: E402
from sumo.training import MP_START, make_env_fns  # noqa: E402


def save_pair(model: PPO, venv: VecNormalize, base: str):
    model.save(base + ".zip")
    venv.save(base + "_vecnormalize.pkl")


class SaveCallback(BaseCallback):
    """Periodic checkpoints, rolling 'latest', 'best' by mean episode return on the
    stage being trained (rehearsal envs are reported separately), and (for
    self-play) snapshots into the opponent pool."""

    def __init__(self, run_dir: str, every: int, pool_every: int | None, env_stages: list[str],
                 save_best: bool = True):
        super().__init__()
        self.run_dir, self.every, self.pool_every = run_dir, every, pool_every
        self.save_best = save_best
        self.env_stages = env_stages
        self.episodes = {st: collections.deque(maxlen=100) for st in dict.fromkeys(env_stages)}
        self.best = -np.inf
        self.last_save = 0
        self.last_pool = 0
        self.t0 = time.time()
        self.n0 = None          # timestep count at start (non-zero when resuming)
        self.rung_start = None  # timestep count when this run dir was first trained (stage curricula)
        self.last_progress = -np.inf
        os.makedirs(os.path.join(run_dir, "checkpoints"), exist_ok=True)

    def _on_step(self) -> bool:
        n = self.num_timesteps
        if self.n0 is None:
            self.n0 = n
            mark = os.path.join(self.run_dir, "rung_start.txt")
            if not os.path.exists(mark):
                with open(mark, "w") as f:
                    f.write(str(n))
            with open(mark) as f:
                self.rung_start = int(f.read().strip())
        if n - self.last_progress >= 100_000:   # stage curricula (e.g. the walk's head-cost ramp)
            self.last_progress = n
            self.model.get_env().env_method("set_progress", n - self.rung_start)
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
                if mean_r > self.best and self.save_best:
                    self.best = mean_r
                    save_pair(self.model, venv, os.path.join(self.run_dir, "best"))
        if self.pool_every and n - self.last_pool >= self.pool_every:
            self.last_pool = n
            pool = os.path.join(self.run_dir, "pool")
            os.makedirs(pool, exist_ok=True)
            save_pair(self.model, venv, os.path.join(pool, f"opp_{n:012d}"))
        return True


NEW_ACTION_LOG_STD = -2.0   # starting noise on actions a widened policy didn't have (std ~0.14,
                            # mostly inside the walk command's dead zone)


def load_init(path: str, venv, ppo_kwargs: dict, cls=PPO) -> PPO:
    """Load a policy to continue from. One saved with an older layout -- fewer
    inputs (before the gait clock, or the walk command's observation) and/or
    fewer actions (before the walk command) -- is rebuilt at today's sizes: old
    weights copied, zero weights on the new inputs, and zero weights and bias on
    the new outputs (a walk command of 0, so the gait generator stays off). It
    behaves exactly as before until training starts using them."""
    old = PPO.load(path, device="cpu")
    n_old = old.observation_space.shape[0]
    a_old = old.action_space.shape[0]
    if n_old == OBS_DIM and a_old == N_ACTIONS:
        # custom action_space: older policies were saved with [-1, 1] bounds
        return cls.load(path, env=venv, custom_objects={"action_space": venv.action_space},
                        **{k: v for k, v in ppo_kwargs.items() if k != "seed"})
    cols = torch.as_tensor(obs_columns(n_old))
    model = cls("MlpPolicy", venv, policy_kwargs=old.policy_kwargs, **ppo_kwargs)
    state = old.policy.state_dict()
    new = model.policy.state_dict()
    for k, w in state.items():
        if w.ndim == 2 and w.shape[1] == n_old and new[k].shape[1] == OBS_DIM:   # first layers
            wide = torch.zeros(w.shape[0], OBS_DIM, dtype=w.dtype)
            wide[:, cols] = w
            state[k] = wide
        elif k.startswith("action_net") and w.shape[0] == a_old:                 # last actor layer
            wide = torch.zeros(new[k].shape, dtype=w.dtype)
            wide[:a_old] = w
            state[k] = wide
        elif k == "log_std" and w.shape[0] == a_old:
            state[k] = torch.cat([w, torch.full((N_ACTIONS - a_old,), NEW_ACTION_LOG_STD, dtype=w.dtype)])
    model.policy.load_state_dict(state)
    model.num_timesteps = old.num_timesteps
    print(f"widened {path}: {n_old} -> {OBS_DIM} inputs, {a_old} -> {N_ACTIONS} actions", flush=True)
    return model


def widen_obs_rms(obs_rms):
    """VecNormalize stats saved with an older observation layout, padded to today's:
    new inputs get mean 0 / variance 1 (their raw size)."""
    n_old = obs_rms.mean.shape[0]
    if n_old == OBS_DIM:
        return obs_rms
    cols = obs_columns(n_old)
    mean, var = np.zeros(OBS_DIM), np.ones(OBS_DIM)
    mean[cols], var[cols] = obs_rms.mean, obs_rms.var
    obs_rms.mean, obs_rms.var = mean, var
    return obs_rms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="stand", choices=CURRICULUM)
    ap.add_argument("--steps", type=float, default=20e6)
    ap.add_argument("--n-envs", type=int, default=10)
    ap.add_argument("--run-name", default=None)
    ap.add_argument("--init", default=None, help="zip to start from (previous stage or resume)")
    ap.add_argument("--opponent", default=None, help="frozen opponent zip (static_opponent stage)")
    ap.add_argument("--self-play", action="store_true", help="opponent sampled from runs/<run>/pool")
    ap.add_argument("--opponent-pool", default=None,
                    help="opponents sampled from this directory of frozen zips (e.g. sumo's champions); "
                         "no snapshots of the learner are added to it")
    ap.add_argument("--econ-weight", type=float, default=None, help="economy stage: stamina reward weight")
    ap.add_argument("--no-best", action="store_true",
                    help="don't write best.zip by mean return (bout stages: the ladder picks it by matches)")
    ap.add_argument("--rehearse", default="",
                    help="comma-separated earlier stages kept in training on some workers (anti-forgetting)")
    ap.add_argument("--rehearse-frac", type=float, default=0.25, help="share of workers that rehearse")
    ap.add_argument("--wrestler", default=None,
                    help="train as this body: 'median' or a wrestler id from data/wrestlers "
                         "(default: the BodyConfig defaults, untagged)")
    ap.add_argument("--opponent-wrestlers", default=None,
                    help="opponent bodies, redrawn each episode: 'roster' (everyone but --wrestler), "
                         "'median', or comma-separated wrestler ids")
    ap.add_argument("--body-difficulty", "--body-dr", dest="body_difficulty", type=float, default=0.0,
                    help="body randomization: each episode a made-up wrestler spread over this share of the "
                         "league (0 = off, 1 = all of it); see roster.random_athlete")
    ap.add_argument("--push-difficulty", "--push-scale", dest="push_difficulty", type=float, default=None,
                    help="push strength for the shoved stages (the ladder's push difficulty); default: the stage's own")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--save-every", type=float, default=500_000)
    ap.add_argument("--torch-threads", type=int, default=2)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--ent-coef", type=float, default=0.0, help="PPO entropy bonus (keeps exploration up)")
    ap.add_argument("--min-log-std", type=float, default=None,
                    help="raise the --init policy's action noise to at least this log-std (fresh exploration "
                         "when a new skill starts from a converged policy)")
    ap.add_argument("--mirror", type=float, default=0.0,
                    help="mirror-symmetry loss weight (sumo/symmetric_ppo.py; 0 = plain PPO)")
    ap.add_argument("--mirror-ramp", type=float, default=2e6,
                    help="timesteps from the rung's start over which the mirror weight ramps in")
    ap.add_argument("--mirror-vf", type=float, default=0.5, help="critic's share of the mirror loss")
    args = ap.parse_args()

    torch.set_num_threads(args.torch_threads)
    run = args.run_name or args.stage
    run_dir = run_dirs.path(run)     # runs/_live/<run> while the ladder climbs it, else runs/<run>
    os.makedirs(run_dir, exist_ok=True)

    stage_kwargs = {}
    pool_every = None
    if args.opponent:
        stage_kwargs["opponent_path"] = os.path.abspath(args.opponent)
    if args.self_play:
        pool = os.path.abspath(os.path.join(run_dir, "pool"))
        os.makedirs(pool, exist_ok=True)
        # seed the pool so the first opponent isn't a zero-action dummy (once: a resumed
        # chunk's --init is its own latest.zip, which shouldn't replace the seed)
        if args.init and not os.path.exists(os.path.join(pool, "opp_000000000000.zip")):
            shutil.copy(args.init, os.path.join(pool, "opp_000000000000.zip"))
            vn = args.init[:-4] + "_vecnormalize.pkl"
            if os.path.exists(vn):
                shutil.copy(vn, os.path.join(pool, "opp_000000000000_vecnormalize.pkl"))
        stage_kwargs["opponent_pool"] = pool
        pool_every = 1_000_000
    elif args.opponent_pool:
        stage_kwargs["opponent_pool"] = os.path.abspath(args.opponent_pool)
    if args.econ_weight is not None:
        stage_kwargs["econ_weight"] = args.econ_weight
    if args.push_difficulty is not None:
        stage_kwargs["push_scale"] = args.push_difficulty
        print(f"push difficulty {args.push_difficulty}", flush=True)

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
    if args.body_difficulty > 0:
        env_kwargs["body_difficulty"] = args.body_difficulty
        print(f"body difficulty {args.body_difficulty}", flush=True)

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
        ent_coef=args.ent_coef, vf_coef=0.5, max_grad_norm=0.5, target_kl=0.03,
        tensorboard_log=os.path.join(run_dir, "tb"), seed=args.seed, device="cpu", verbose=0,
    )
    algo = PPO
    if args.mirror > 0:
        from sumo.symmetric_ppo import SymmetricPPO
        algo = SymmetricPPO
    if args.init:
        print(f"initialising from {args.init}")
        model = load_init(args.init, venv, ppo_kwargs, algo)
        vn = args.init[:-4] + "_vecnormalize.pkl"
        if os.path.exists(vn):
            with open(vn, "rb") as f:
                obs_rms = pickle.load(f).obs_rms
            venv.obs_rms = widen_obs_rms(obs_rms)   # (older layouts padded)              # keep observation scaling consistent
            # inputs that never varied in the earlier stages (e.g. a velocity command that was
            # always 0) would be divided by ~0 and clip to +-10 once they do vary: give them
            # unit scale instead, so they enter the network at their raw size
            flat = (obs_rms.var < 1e-6) & (np.abs(obs_rms.mean) < 1e-6)
            venv.obs_rms.mean[flat], venv.obs_rms.var[flat] = 0.0, 1.0
        if args.min_log_std is not None:
            with torch.no_grad():
                model.policy.log_std.clamp_(min=args.min_log_std)
            print(f"action noise raised to log-std >= {args.min_log_std}", flush=True)
    else:
        policy_kwargs = dict(net_arch=dict(pi=[512, 256, 128], vf=[512, 256, 128]),
                             activation_fn=torch.nn.ELU, log_std_init=-1.0)
        model = algo("MlpPolicy", venv, policy_kwargs=policy_kwargs, **ppo_kwargs)
    if args.mirror > 0:
        from sumo.mirror import symmetrize_rms
        symmetrize_rms(venv.obs_rms)
        # the ramp counts from the first chunk of this run that used the mirror loss
        mark = os.path.join(run_dir, "mirror_start.txt")
        if not os.path.exists(mark):
            with open(mark, "w") as f:
                f.write(str(model.num_timesteps))
        with open(mark) as f:
            t0 = int(f.read().strip())
        model.set_symmetry(args.mirror, args.mirror_vf, args.mirror_ramp, t0)
        print(f"mirror-symmetry loss {args.mirror} (critic share {args.mirror_vf}), ramped in over "
              f"{args.mirror_ramp:.0f} steps from step {t0} (now {model.num_timesteps})", flush=True)

    cb = SaveCallback(run_dir, int(args.save_every), pool_every, env_stages, save_best=not args.no_best)
    print(f"training stage '{args.stage}' -> {run_dir} with {args.n_envs} envs", flush=True)
    try:
        model.learn(total_timesteps=int(args.steps), callback=cb, tb_log_name=args.stage,
                    reset_num_timesteps=not bool(args.init))
    finally:
        save_pair(model, venv, os.path.join(run_dir, "latest"))
        venv.close()


if __name__ == "__main__":
    main()
