"""Train one curriculum stage with PPO (Stable-Baselines3), headless, multi-process.

  python scripts/train.py --stage stand --steps 20_000_000
  python scripts/train.py --stage shikiri_rise --init runs/stand/best.zip
  python scripts/train.py --stage sumo --init runs/static_opponent/best.zip --self-play
  python scripts/train.py --stage stand --wrestler median          # the median rikishi's body

Outputs under runs/<run-name>/:
  checkpoints/step_<N>.zip (+ _vecnormalize.pkl)   periodic snapshots
  latest.zip / best.zip (+ _vecnormalize.pkl)      resume / promote to the next stage
  pool/                                            self-play opponent snapshots
  tb/                                              tensorboard logs
"""
from __future__ import annotations

import argparse
import collections
import json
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
from sumo import difficulty as diff_mod, roster, run_dirs, teacher as teacher_mod  # noqa: E402
from sumo import stages as _stages  # noqa: E402
from sumo.runs import env_now as _runs_env_now  # noqa: E402
from sumo.runs import git_commit as _runs_git_commit  # noqa: E402
from sumo.frozen_rms import freeze_obs_stats  # noqa: E402
from sumo.env import (ACTOR_OBS_DIM, FROZEN_CMD_OBS, FROZEN_OBS, OBS_DIM, OBS_LAYOUT, OPP_PRESENT, OPPONENT_COLUMNS, layout_map,  # noqa: E402
                      saved_layout)
from sumo.wrestler import N_ACTIONS  # noqa: E402
from sumo.stages import CURRICULUM, STAGES, help_problems  # noqa: E402
from sumo.training import MP_START, make_env_fns  # noqa: E402

# action dims the anchor leaves free (none now). The hands' targets (0-5) were, 2026-12-04 to 12-05, while a
# cost on their overreach tried to pull them in against it; the clamp (body_tune reach_inset) replaced the cost
ANCHOR_FREE = ()


def save_pair(model: PPO, venv: VecNormalize, base: str, cost_critic: bool = True):
    # written beside and swapped in, so a run stopped mid-save keeps its last whole
    # latest.zip (2026-11-17: a kill mid-save left an empty one the ladder couldn't load)
    model.save(base + "_tmp.zip")
    venv.save(base + "_tmp_vecnormalize.pkl")
    # the cost critic (symmetric_ppo.py) beside the zip; not with checkpoints and pool snapshots
    cost = cost_critic and getattr(model, "cost_critic", None) is not None
    if cost:
        model.save_cost_critic(base + "_tmp_costcritic.pt")
    run_dirs.replace(base + "_tmp.zip", base + ".zip")
    run_dirs.replace(base + "_tmp_vecnormalize.pkl", base + "_vecnormalize.pkl")
    if cost:
        run_dirs.replace(base + "_tmp_costcritic.pt", base + "_costcritic.pt")


RESTART_DONE = "restart.json"     # (written into the run when a restart-at-save request stopped it)


class SaveCallback(BaseCallback):
    """Periodic checkpoints, rolling 'latest', 'best' by mean episode return on the
    stage being trained (rehearsal envs are reported separately), and (for
    self-play) snapshots into the opponent pool."""

    def __init__(self, run_dir: str, every: int, pool_every: int | None, env_stages: list[str],
                 save_best: bool = True, restart_file: str | None = None):
        super().__init__()
        self.run_dir, self.every, self.pool_every = run_dir, every, pool_every
        self.restart_file = restart_file
        self.save_best = save_best
        self.env_stages = env_stages
        self.episodes = {st: collections.deque(maxlen=100) for st in dict.fromkeys(env_stages)}
        self.costs: dict[str, collections.deque] = {}
        self.best = -np.inf
        self.last_save = 0
        self.last_pool = 0
        self.t0 = time.time()
        self.n0 = None          # timestep count at start (non-zero when resuming)
        self.rung_start = None  # timestep count when this run dir was first trained (stage curricula)
        self.last_progress = -np.inf
        os.makedirs(os.path.join(run_dir, "checkpoints"), exist_ok=True)

    def _on_training_start(self) -> None:
        self.n_start = self.model.num_timesteps      # (the restart's steps done count from here)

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
            if ep is not None:          # a rehearsal worker's info names the episode's stage
                st = info.get("stage", self.env_stages[i])
                self.episodes.setdefault(st, collections.deque(maxlen=100)).append((ep["r"], ep["l"]))
                if st == self.env_stages[0]:   # behaviour costs' rates (sumo/costs.py), the rung's own episodes
                    for k, v in info.items():
                        if k.startswith("cost_") and k != "cost_signal":   # (the per-step signals)
                            self.costs.setdefault(k[5:], collections.deque(maxlen=100)).append(float(v))
        venv = self.model.get_env()
        if n - self.last_save >= self.every:
            self.last_save = n
            save_pair(self.model, venv, os.path.join(self.run_dir, "checkpoints", f"step_{n}"), False)
            save_pair(self.model, venv, os.path.join(self.run_dir, "latest"))
            if self.restart_file and os.path.exists(self.restart_file) and \
                    os.path.getmtime(self.restart_file) > self.t0:    # (one from before this run: it is on that code)
                # restart at save (ladder.py RESTART_AT_SAVE): stop here, just saved, so the ladder runs the
                # rest of the chunk on the code on disk now; restart.json says how many steps this run did
                with open(os.path.join(self.run_dir, RESTART_DONE), "w") as f:
                    json.dump({"steps_done": int(n - self.n_start), "step": int(n), "t": time.time()}, f)
                print(f"[{n:>10d}] restart requested ({self.restart_file}): stopping after this save", flush=True)
                return False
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
                costs = "".join(f"  {k} {np.mean(b):.3g}/s" for k, b in self.costs.items() if b)
                print(f"[{n:>10d}] mean return {mean_r:8.2f}  mean len {mean_l:7.1f}  {sps:6.0f} steps/s"
                      f"  sat {sat:.2f}{costs}{extra}", flush=True)
                if mean_r > self.best and self.save_best:
                    self.best = mean_r
                    save_pair(self.model, venv, os.path.join(self.run_dir, "best"))
        if self.pool_every and n - self.last_pool >= self.pool_every:
            self.last_pool = n
            pool = os.path.join(self.run_dir, "pool")
            os.makedirs(pool, exist_ok=True)
            save_pair(self.model, venv, os.path.join(pool, f"opp_{n:012d}"), False)
        return True


class DifficultyCallback(BaseCallback):
    """Adapts the rung's difficulty from its own stage's training episodes
    (sumo/difficulty.py): sets the dials on the workers, keeps
    runs/<run>/difficulty.json (with its history: [step, difficulty] pairs). With a
    TypedAdapter, each episode type its own difficulty: the rung's workers get every
    type's dials (SumoEnv.set_type_dials), rehearsal workers the mean's."""

    def __init__(self, run_dir: str, stage: str, env_stages: list[str], dials: dict,
                 adapter, state: dict):
        super().__init__()
        self.run_dir, self.stage, self.dials, self.adapter = run_dir, stage, dials, adapter
        self.typed = isinstance(adapter, diff_mod.TypedAdapter)
        self.main = [i for i, st in enumerate(env_stages) if st == stage]
        self.state = state
        self.changed_at: dict = {}      # type (None: untyped) -> timestep of its last change
        self.began: dict[int, int] = {}  # worker -> timestep its current episode began
        self.n_eps = 0

    def _save(self):
        a = self.adapter
        self.state.update(difficulty=a.difficulty, high_water=a.high_water,
                          dials={k: list(v) for k, v in self.dials.items()},
                          values=diff_mod.dial_values(self.dials, a.difficulty))
        if self.typed:
            per = self.state.setdefault("types", {})
            for t, sub in a.by.items():
                e = per.setdefault(t, {})
                e.update(difficulty=sub.difficulty, high_water=sub.high_water, share=a.types[t],
                         values=diff_mod.dial_values(self.dials, sub.difficulty))
        diff_mod.save(self.run_dir, self.state)

    def _note(self, n: int):
        """Append the current difficulties to the histories (where they changed)."""
        hist = self.state.setdefault("history", [])
        if not hist or hist[-1][1] != self.adapter.difficulty:
            hist.append([n, self.adapter.difficulty])
        if self.typed:
            for t, sub in self.adapter.by.items():
                h = self.state.setdefault("types", {}).setdefault(t, {}).setdefault("history", [])
                if not h or h[-1][1] != sub.difficulty:
                    h.append([n, sub.difficulty])

    def _set_all(self):
        venv = self.model.get_env()
        mean = diff_mod.dial_values(self.dials, self.adapter.difficulty)
        if self.typed:
            per = {t: diff_mod.dial_values(self.dials, sub.difficulty) for t, sub in self.adapter.by.items()}
            venv.env_method("set_type_dials", per, indices=self.main)
        else:
            venv.env_method("set_dials", mean, indices=self.main)
        others = [j for j in range(venv.num_envs) if j not in self.main]
        if others:
            venv.env_method("set_dials", mean, own=False, indices=others)

    def _on_training_start(self):
        for t in (self.adapter.by if self.typed else [None]):
            self.changed_at[t] = self.num_timesteps
        if not self._take_request():
            self._set_all()
            self._note(self.num_timesteps)
            self._save()

    def _on_rollout_end(self):
        self._take_request()

    def _take_request(self) -> bool:
        """A hand-set difficulty waiting in the run (sumo/difficulty.py `request`): apply it."""
        req = diff_mod.take_request(self.run_dir)
        if not req:
            return False
        n = self.num_timesteps
        done = diff_mod.apply_request(self.adapter, req)
        for key in done:
            self.changed_at[key] = n
        self._set_all()
        self._note(n)
        self._save()
        line = {"step": n, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "asked": req,
                "set": {str(k): {"difficulty": d, "high_water": h} for k, (d, h) in done.items()}}
        with open(os.path.join(self.run_dir, diff_mod.REQUEST_LOG), "a") as f:
            f.write(json.dumps(line) + "\n")
        for k, (d, h) in done.items():
            print(f"[{n:>10d}] {k or 'rung'} difficulty set by hand -> {d:.2f} (high water {h:.2f})")
        return True

    def _on_step(self) -> bool:
        n = self.num_timesteps
        infos, dones = self.locals.get("infos", []), self.locals.get("dones", [])
        for i in self.main:
            if i >= len(dones) or not dones[i]:
                continue
            began = self.began.get(i, -1)
            self.began[i] = n
            info = infos[i]
            kind = info.get("ep_type")
            key = kind if self.typed else None
            if key not in self.changed_at or began < self.changed_at[key]:
                continue                    # begun before its difficulty last changed (or unknown type)
            trunc = bool(info.get("TimeLimit.truncated", False))
            if diff_mod.no_result(info):        # (counts neither way: dodge's B finishing itself)
                continue
            self.n_eps += 1
            rate = self.adapter.add(diff_mod.episode_success(self.stage, not trunc, trunc, info), kind)
            if rate is None:
                continue
            self._set_all()
            self.changed_at[key] = n
            self._note(n)
            self._save()
            a = self.adapter
            sub = a.by[kind] if self.typed else a
            what = f"{kind} difficulty" if self.typed else "difficulty"
            print(f"[{n:>10d}] {what} -> {sub.difficulty:.2f} (success {rate:.2f} over its last "
                  f"{sub.window} episodes; high water {sub.high_water:.2f})  "
                  + "  ".join(f"{k} {v:g}" for k, v in diff_mod.dial_values(self.dials, sub.difficulty).items())
                  + (f"  | rung {a.difficulty:.2f}: " + " ".join(f"{t} {s.difficulty:.2f}" for t, s in a.by.items())
                     if self.typed else ""), flush=True)
        return True

    def _on_training_end(self):
        self._save()


class RehearseTeacherCallback(BaseCallback):
    """The rehearsal teacher (sumo/teacher.py SlipTeacher): from the rehearsal workers'
    episodes (info "stage" names each one's stage), sets their stage shares, leaning
    toward the stages slipping. State in runs/<run>/rehearse_teacher.json; prints each
    stage's success (fast EMA), slip and share every `every` steps."""

    def __init__(self, run_dir: str, stages: list[str], workers: list[int], every: int,
                 remembered: dict | None = None):
        super().__init__()
        self.run_dir, self.workers, self.every = run_dir, workers, every
        lean = teacher_mod.load(run_dir, teacher_mod.REHEARSE_LEAN_FILE) or None
        self.teacher = teacher_mod.SlipTeacher(stages, teacher_mod.load(run_dir, teacher_mod.REHEARSE_FILE),
                                               remembered, lean)
        if lean:
            print(f"rehearsal lean ({teacher_mod.REHEARSE_LEAN_FILE}): {lean} -> nominal shares "
                  + " ".join(f"{s} {v:.3f}" for s, v in self.teacher.nominal.items()), flush=True)
        self.last_print = 0

    def _set(self):
        self.model.get_env().env_method("set_stage_weights", self.teacher.weights, indices=self.workers)

    def _on_training_start(self):
        self._set()

    def _on_step(self) -> bool:
        n = self.num_timesteps
        infos, dones = self.locals.get("infos", []), self.locals.get("dones", [])
        for i in self.workers:
            if i >= len(dones) or not dones[i]:
                continue
            info = infos[i]
            st = info.get("stage")
            if st is None or diff_mod.no_result(info):
                continue
            trunc = bool(info.get("TimeLimit.truncated", False))
            if self.teacher.add(st, diff_mod.episode_success(st, not trunc, trunc, info)):
                self.teacher.update(n)
                self._set()
                teacher_mod.save(self.run_dir, self.teacher.state(), teacher_mod.REHEARSE_FILE)
        if n - self.last_print >= self.every and self.teacher.n:
            self.last_print = n
            t = self.teacher
            print(f"[{n:>10d}] rehearsal (success, slip, share): " + "  ".join(
                f"{s} {t.fast[s]:.2f} {t.slip(s):.2f} {t.weights[s]:.2f}" for s in t.nominal if t.fast[s] is not None),
                flush=True)
        return True


class ResetStuckCallback(BaseCallback):
    """--reset-stuck: once a chunk, brings the policy's stuck hidden units back without changing
    what it does (sumo/unit_reset.py; docs/capacity.md). Each rollout's observations (every worker,
    rehearsal included) update which units have ever fired; once at least MIN_ROLLOUTS are in and
    the never-fired set hasn't shrunk for QUIET rollouts (or MAX_ROLLOUTS have passed), the units
    that never fired are reset there, at the rollout's end (its advantages already computed), before
    the update. Not with --lockstep, whose rollouts run on a CPU copy of the policy (and patching
    model.train instead broke model.save: SB3 pickles it). Rolled back if the action distribution moves past
    `max_kl` on the last rollout's observations. Logs to the run log, TensorBoard (reset/*) and
    <run>/unit_reset.json."""

    MIN_ROLLOUTS, QUIET, MAX_ROLLOUTS = 8, 4, 40

    def __init__(self, run_dir: str, seed: int, max_kl: float):
        super().__init__()
        from sumo import unit_reset
        self.ur, self.run_dir, self.seed, self.max_kl = unit_reset, run_dir, seed, max_kl
        self.tracker = unit_reset.FireTracker()
        self.done, self.reset_idx = False, None

    def _on_step(self) -> bool:
        return True

    def _on_rollout_end(self):
        if self.done:
            return
        obs = np.asarray(self.model.rollout_buffer.observations, np.float32)
        obs = obs.reshape(-1, obs.shape[-1])
        self.tracker.update(self.model.policy, obs)
        n = len(self.tracker.counts)
        if n >= self.MIN_ROLLOUTS and (self.tracker.settled(self.QUIET) or n >= self.MAX_ROLLOUTS):
            self._reset(obs)

    def _reset(self, obs):
        self.done = True
        stuck = self.tracker.never()
        pol = self.model.policy
        rep = self.ur.guarded_reset(pol, obs, stuck, pol.optimizer, seed=self.seed + self.num_timesteps,
                                    actor_inputs=ACTOR_OBS_DIM, max_kl=self.max_kl)
        c = rep["counts"]
        what = "ROLLED BACK" if rep["rolled_back"] else "done"
        print(f"[{self.num_timesteps:>10d}] unit reset {what} after {len(self.tracker.counts)} rollouts: "
              f"actor {'/'.join(map(str, c['pi']))}, critic {'/'.join(map(str, c['vf']))} units (per layer); "
              f"KL max {rep['kl_max']:.2e} mean {rep['kl_mean']:.2e}, value max {rep['dv_max']:.2e}"
              f"  (never-fired by rollout: {self.tracker.counts})", flush=True)
        for t in ("pi", "vf"):
            for k, n in enumerate(c[t]):
                self.logger.record(f"reset/{t}{k}", 0 if rep["rolled_back"] else n)
        self.logger.record("reset/kl_max", rep["kl_max"])
        if not rep["rolled_back"]:
            self.reset_idx = {t: [list(map(int, i)) for i in ls] for t, ls in stuck.items()}
        path = os.path.join(self.run_dir, "unit_reset.json")
        try:
            with open(path) as f:
                hist = json.load(f)
        except (OSError, ValueError):
            hist = []
        hist.append({"timesteps": int(self.num_timesteps), "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                     "rollouts": len(self.tracker.counts), "never_fired": self.tracker.counts,
                     **{k: v for k, v in rep.items()}, "units": self.reset_idx})
        with open(path, "w") as f:
            json.dump(hist, f, indent=1)

    def _on_training_end(self):
        if self.reset_idx:
            sh = self.ur.head_share(self.model.policy, self.reset_idx)
            print(f"unit reset: the revived last-layer units now carry {sh['pi']:.1%} of action_net's "
                  f"and {sh['vf']:.1%} of value_net's weight (squared norm)", flush=True)
            path = os.path.join(self.run_dir, "unit_reset.json")
            try:
                with open(path) as f:
                    hist = json.load(f)
                hist[-1]["head_share_at_end"] = sh
                hist[-1]["end_timesteps"] = int(self.num_timesteps)
                with open(path, "w") as f:
                    json.dump(hist, f, indent=1)
            except (OSError, ValueError, IndexError):
                pass


class ImitateCallback(BaseCallback):
    """Hands each helped step's info["imitate"] (stages.Stage.imitation) to the model
    (SymmetricPPO.note_imitate) with its rollout step, for the helped imitation, and each
    step's info["caps_free"] (Stage.caps_free) to SymmetricPPO.note_caps_free."""

    def _on_step(self) -> bool:
        t = self.locals.get("n_steps")
        if t is None:
            return True
        for i, info in enumerate(self.locals.get("infos") or []):
            row = info.get("imitate")
            if row is not None:
                self.model.note_imitate(int(t), i, row)
            free = info.get("caps_free")
            if free is not None and hasattr(self.model, "note_caps_free"):
                self.model.note_caps_free(int(t), i, free)
        return True


class MeasureSilencedCallback(BaseCallback):
    """Inputs silence_flat_inputs zeroed (never varied before this run) sit at a placeholder
    mean 0 / variance 1, so once a switch turns them on they reach the network at their raw
    size (docs/capacity.md: a placeholder scale learns ~nothing, and a running average this
    long would keep it). Their first-layer weights are zero, so their statistics can be set to
    anything without changing the policy: at the end of the first rollout in which one varies,
    its mean and variance become that rollout's (the buffer holds them raw: normalized by 0 / 1),
    once it is nonzero in at least 50 samples and 0.5% of the rollout (a rare one-hot measured
    from a handful would be scaled to the clip).
    Columns that stay flat (switch still off) are checked again each rollout, for nothing."""

    def __init__(self, cols, vn):
        super().__init__()
        self.cols = np.asarray(cols, dtype=int)
        self.vn = vn

    def _on_step(self) -> bool:
        return True

    def _on_rollout_end(self) -> None:
        if not len(self.cols):
            return
        buf = self.model.rollout_buffer.observations
        x = buf.reshape(-1, buf.shape[-1])[:, self.cols].astype(np.float64)
        var, mean = x.var(0), x.mean(0)
        seen = (np.abs(x) > 1e-6).sum(0)           # (a sparse one-hot: wait for enough of it to measure)
        on = (var > 1e-6) & (seen >= max(50, 0.005 * len(x)))
        if not on.any():
            return
        rms, c = self.vn.obs_rms, self.cols[on]
        rms.mean[c], rms.var[c] = mean[on], var[on]
        from sumo.env import block_slices
        names = [f"{b} {int(np.sum((c >= sl.start) & (c < sl.stop)))}" for b, sl in block_slices().items()
                 if np.any((c >= sl.start) & (c < sl.stop))]
        print(f"silenced inputs now varying, measured from this rollout ({', '.join(names)}): "
              f"std {np.sqrt(var[on]).min():.3g} to {np.sqrt(var[on]).max():.3g}", flush=True)
        self.cols = self.cols[~on]


class TeacherCallback(BaseCallback):
    """Per-episode-type training stats for a stage of several types (Stage.episode_types),
    printed every `every` steps: success share, share of episodes and share of steps.
    With `adapt`, the teacher (sumo/teacher.py) also sets the types' shares on the
    workers training the rung's stage, kept in runs/<run>/teacher.json.

    The same for the body teacher (`body=True`): the "types" are body regions
    (roster.body_region; each episode's from info "body_region"), the shares go to
    SumoEnv.set_body_weights, the state to runs/<run>/body_teacher.json."""

    def __init__(self, run_dir: str, stage: str, env_stages: list[str], types: dict, adapt: bool,
                 every: int, body: bool = False):
        super().__init__()
        self.run_dir, self.stage, self.adapt, self.every = run_dir, stage, adapt, every
        self.key, self.setter = ("body_region", "set_body_weights") if body else ("ep_type", "set_type_weights")
        self.file = teacher_mod.BODY_FILE if body else teacher_mod.STATE_FILE
        self.what = "body region" if body else "episode-type"
        self.tag = "by body" if body else "by type"
        self.main = [i for i, st in enumerate(env_stages) if st == stage]
        # (the gaps go by the ladder's latest eval of this run, teacher.JUDGED_FILE: per episode
        # type, or per eval body for the body teacher, whose regions are named after them)
        judged = teacher_mod.load_judged(run_dir, "bodies" if body else "types") if adapt else None
        self.teacher = teacher_mod.Teacher(types, teacher_mod.load(run_dir, self.file) if adapt else None, judged)
        self.recent = collections.deque(maxlen=400)    # (type, success, length)
        self.last_print = 0

    def _set(self, weights):
        self.model.get_env().env_method(self.setter, weights, indices=self.main)

    def _on_training_start(self):
        if self.adapt:
            self._set(self.teacher.weights)
            print(f"teacher: {self.what} shares " + "  ".join(
                f"{t} {w:.2f} (nominal {self.teacher.nominal[t]:.2f})" for t, w in self.teacher.weights.items()),
                flush=True)
            if self.teacher.judged:
                print("teacher: gaps from the latest eval's success " + "  ".join(
                    f"{t} {v:.2f}" for t, v in self.teacher.judged.items()), flush=True)

    def _on_step(self) -> bool:
        n = self.num_timesteps
        infos, dones = self.locals.get("infos", []), self.locals.get("dones", [])
        for i in self.main:
            if i >= len(dones) or not dones[i]:
                continue
            info = infos[i]
            kind, ep = info.get(self.key), info.get("episode")
            if diff_mod.no_result(info):        # (counts neither way: dodge's B finishing itself)
                continue
            trunc = bool(info.get("TimeLimit.truncated", False))
            ok = diff_mod.episode_success(self.stage, not trunc, trunc, info)
            self.recent.append((kind, ok, ep["l"] if ep else 0))
            if self.teacher.add(kind, ok) and self.adapt:
                w = self.teacher.update(n)
                self._set(w)
                teacher_mod.save(self.run_dir, self.teacher.state(), self.file)
        if n - self.last_print >= self.every and len(self.recent) >= 40:
            self.last_print = n
            tot_n, tot_l = len(self.recent), sum(r[2] for r in self.recent) or 1
            parts = []
            for t in self.teacher.nominal:
                rs = [r for r in self.recent if r[0] == t]
                if rs:
                    parts.append(f"{t} {np.mean([r[1] for r in rs]):.2f} ({len(rs) / tot_n:.2f} eps, "
                                 f"{sum(r[2] for r in rs) / tot_l:.2f} steps)")
            print(f"[{n:>10d}] {self.tag} (success, share of episodes / steps): " + "  ".join(parts)
                  + (("  | teacher " + " ".join(f"{t} {w:.2f}" for t, w in self.teacher.weights.items()))
                     if self.adapt else ""), flush=True)
        return True

    def _on_training_end(self):
        if self.adapt:
            teacher_mod.save(self.run_dir, self.teacher.state(), self.file)


def mask_privileged(model):
    """Asymmetric actor-critic: the observation's last inputs (env.PRIV_OBS: the push
    being applied, hidden body errors) are for the critic only. The actor's first
    layer keeps zero weights on them (zeroed here, and their gradient masked, so
    Adam never moves them), so the policy can't depend on what a bout won't show."""
    from sumo.policy_net import first_layers, is_moe
    for lin, cols, _ in first_layers(model.policy, roles=("pi",)):
        priv = np.flatnonzero(cols >= ACTOR_OBS_DIM)
        if not len(priv):
            continue          # (the multi-expert actor's column sets leave them out)
        assert lin.weight.shape[1] == OBS_DIM, lin.weight.shape
        mask = torch.ones_like(lin.weight)
        mask[:, priv] = 0.0
        with torch.no_grad():
            lin.weight.mul_(mask)
        lin.weight.register_hook(lambda g, mask=mask: g * mask)
    print(f"privileged critic: inputs {ACTOR_OBS_DIM}..{OBS_DIM - 1} hidden from the actor"
          + (" (not in the experts' or gate's columns)" if is_moe(model.policy) else ""), flush=True)


def boost_input_lr(model, spec: str):
    """--input-lr BLOCK=K,...: the first layer's weights on those observation blocks (env.block_slices,
    actor and critic) take K times the optimizer's step. Adam's step doesn't scale with the gradient,
    so the step itself is scaled: the columns are kept before each optimizer step and moved K times as
    far after it. For new inputs (zero weights at the start) under the KL-adaptive rate's 1e-5 floor,
    which grew them ~0.02 per input in 10M steps (2026-12-09). The actor's privileged columns stay 0
    (their gradient is masked, so their step is 0 whatever K)."""
    from sumo.env import block_slices
    from sumo.policy_net import first_layers, positions
    sl = block_slices()
    blocks = []
    for part in spec.split(","):
        name, k = part.split("=")
        if name not in sl:
            raise SystemExit(f"--input-lr: no observation block {name!r} (blocks: {', '.join(sl)})")
        blocks.append((np.arange(OBS_DIM)[sl[name]], float(k)))
    targets = []        # (weight, its input positions on the block, K)
    for lin, lcols, _ in first_layers(model.policy):
        for bcols, k in blocks:
            pos, _c = positions(lcols, bcols)
            if len(pos):
                targets.append((lin.weight, torch.as_tensor(pos, device=lin.weight.device), k))
    kept = []

    def pre(opt, args, kwargs):
        kept[:] = [w.detach()[:, p].clone() for w, p, _ in targets]

    def post(opt, args, kwargs):
        with torch.no_grad():
            for (w, p, k), old in zip(targets, kept):
                w[:, p] = old + k * (w[:, p] - old)

    model.policy.optimizer.register_step_pre_hook(pre)
    model.policy.optimizer.register_step_post_hook(post)
    lin0, c0 = first_layers(model.policy, roles=("pi",))[0][:2]
    w0 = lin0.weight
    def _norm(n):
        pos, _c = positions(c0, np.arange(OBS_DIM)[sl[n]])
        return float(w0.detach()[:, torch.as_tensor(pos)].norm(dim=0).mean()) if len(pos) else 0.0
    norms = "  ".join(f"{n}={_norm(n):.3f}" for n in (p.split("=")[0] for p in spec.split(",")))
    print(f"input learning rates: {spec} (actor first-layer weight per input now: {norms})", flush=True)


NEW_ACTION_LOG_STD = -2.0  # starting noise on actions a widened policy didn't have (std ~0.14,
                            # mostly inside the walk command's dead zone)


def _carry_adam(old, model):
    """The saved optimizer's moments into the rebuilt one, for a policy rebuilt only for its action width
    (the observation layout unchanged): every parameter in the same order, the widened ones (the action
    head, log_std) padded with zeros on their new outputs, so training goes on as it would have rather
    than from a fresh Adam (2026-12-12, the pelvis roll's 36 -> 37)."""
    o_opt, n_opt = old.policy.optimizer, model.policy.optimizer
    o_ps = [p for g in o_opt.param_groups for p in g["params"]]
    n_ps = [p for g in n_opt.param_groups for p in g["params"]]
    if len(o_ps) != len(n_ps) or any(a.ndim != b.ndim for a, b in zip(o_ps, n_ps)):
        print("optimizer state not carried (the parameters differ)", flush=True)
        return
    for po, pn in zip(o_ps, n_ps):
        st = o_opt.state.get(po)
        if not st:
            continue
        if any(a > b for a, b in zip(po.shape, pn.shape)):
            continue                                  # (cut down: fresh moments for this one)
        new = {}
        for k, v in st.items():
            if torch.is_tensor(v) and v.shape == po.shape and po.shape != pn.shape:
                w = torch.zeros(pn.shape, dtype=v.dtype, device=v.device)
                w[tuple(slice(0, n) for n in po.shape)] = v
                new[k] = w
            else:
                new[k] = v.clone() if torch.is_tensor(v) else v
        n_opt.state[pn] = new
    print("optimizer state carried over", flush=True)


def load_init(path: str, venv, ppo_kwargs: dict, cls=PPO) -> PPO:
    """Load a policy to continue from. One saved with another observation layout
    (env.OBS_LAYOUTS) and/or other actions is rebuilt at today's sizes: first-layer
    weights moved to each input's column today (env.layout_map), zero weights on new
    inputs, retired inputs' weights dropped (they were always 0 to it); zero weights
    and bias on outputs it didn't have (before the walk command, or the hip height: a
    walk command of 0, so the gait generator stays off; a hip height of 0, the neutral
    stance), and the last ones dropped if it had more (the march and the sprint, before
    2026-11-24; never above 0 in the mainline policies, docs/locomotion.md). It behaves
    exactly as before until training starts using the new ones."""
    old = PPO.load(path, device="cpu")
    n_old = old.observation_space.shape[0]
    a_old = old.action_space.shape[0]
    layout = saved_layout(path, n_old)
    if layout == OBS_LAYOUT and a_old == N_ACTIONS:
        # custom action_space: older policies were saved with [-1, 1] bounds. ppo_kwargs
        # includes this run's seed: without it load re-seeds from the checkpoint's own
        # seed, and every --seed resumed from one checkpoint trains identically
        return cls.load(path, env=venv, custom_objects={"action_space": venv.action_space},
                        **ppo_kwargs)
    m = layout_map(layout)
    from sumo.policy_net import is_moe
    if is_moe(old.policy):
        return _widen_moe(old, path, layout, m, venv, ppo_kwargs, cls)
    have = torch.as_tensor(np.flatnonzero(m >= 0))
    cols = torch.as_tensor(m[m >= 0])
    model = cls("MlpPolicy", venv, policy_kwargs=old.policy_kwargs, **ppo_kwargs)
    state = old.policy.state_dict()
    new = model.policy.state_dict()
    for k, w in state.items():
        if w.ndim == 2 and w.shape[1] == n_old and new[k].shape[1] == OBS_DIM:   # first layers
            wide = torch.zeros(w.shape[0], OBS_DIM, dtype=w.dtype)
            wide[:, cols] = w[:, have]
            state[k] = wide
        elif k.startswith("action_net") and w.shape[0] == a_old:                 # last actor layer
            wide = torch.zeros(new[k].shape, dtype=w.dtype)
            n = min(a_old, N_ACTIONS)
            wide[:n] = w[:n]
            state[k] = wide
        elif k == "log_std" and w.shape[0] == a_old:
            state[k] = torch.cat([w[:N_ACTIONS], torch.full((max(0, N_ACTIONS - a_old),), NEW_ACTION_LOG_STD,
                                                            dtype=w.dtype)])
    model.policy.load_state_dict(state)
    model.num_timesteps = old.num_timesteps
    if layout == OBS_LAYOUT:
        _carry_adam(old, model)
    print(f"rebuilt {path}: layout {layout} -> {OBS_LAYOUT} ({n_old} -> {OBS_DIM} inputs, "
          f"{int((m < 0).sum())} retired), {a_old} -> {N_ACTIONS} actions", flush=True)
    return model


def _widen_moe(old, path, layout, m, venv, ppo_kwargs, cls):
    """load_init for the multi-expert actor (sumo/moe_policy.py): its gate and experts read observation
    columns by index, so a new layout re-resolves both column sets (new inputs in the experts' blocks
    join with zero weights) and moves each kept column's weights; the critic's first layer as the MLP's;
    expert heads widened or cut to today's actions."""
    kw = dict(old.policy_kwargs)
    kw["moe"] = {k: v for k, v in kw["moe"].items() if k not in ("gate_cols", "expert_cols")}
    model = cls(type(old.policy), venv, policy_kwargs=kw, **ppo_kwargs)
    state, new = old.policy.state_dict(), model.policy.state_dict()
    oex, nex = old.policy.mlp_extractor, model.policy.mlp_extractor
    n_old, a_old = old.observation_space.shape[0], old.action_space.shape[0]
    inv = np.full(OBS_DIM, -1, dtype=int)            # today's column -> the saved layout's (m is saved -> today's)
    inv[m[m >= 0]] = np.flatnonzero(m >= 0)
    for key, ocols, ncols in (("mlp_extractor.gate.0.weight", oex.gate_cols.cpu().numpy(), nex.gate_cols.cpu().numpy()),
                              ("mlp_extractor.expert_in.weight", oex.expert_cols.cpu().numpy(), nex.expert_cols.cpu().numpy())):
        at = {int(c): j for j, c in enumerate(ocols)}
        w = torch.zeros(new[key].shape, dtype=state[key].dtype)
        for j, c in enumerate(ncols):
            oc = int(inv[c])
            if oc >= 0 and oc in at:
                w[:, j] = state[key][:, at[oc]]
        state[key] = w
    for key in ("gate_cols", "expert_cols"):
        state[f"mlp_extractor.{key}"] = new[f"mlp_extractor.{key}"]
    k = "mlp_extractor.value_net.0.weight"
    w = torch.zeros(new[k].shape, dtype=state[k].dtype)
    w[:, torch.as_tensor(m[m >= 0])] = state[k][:, torch.as_tensor(np.flatnonzero(m >= 0))]
    state[k] = w
    n = min(a_old, N_ACTIONS)
    for k in ("mlp_extractor.w_out", "mlp_extractor.b_out"):
        w = torch.zeros(new[k].shape, dtype=state[k].dtype)
        w[..., :n] = state[k][..., :n]
        state[k] = w
    if state["log_std"].shape[0] != N_ACTIONS:
        w = state["log_std"]
        state["log_std"] = torch.cat([w[:N_ACTIONS], torch.full((max(0, N_ACTIONS - a_old),), NEW_ACTION_LOG_STD,
                                                                dtype=w.dtype)])
    model.policy.load_state_dict(state)
    model.num_timesteps = old.num_timesteps
    if layout == OBS_LAYOUT:
        _carry_adam(old, model)
    print(f"rebuilt {path} (multi-expert): layout {layout} -> {OBS_LAYOUT} ({n_old} -> {OBS_DIM} inputs; gate "
          f"{len(oex.gate_cols)} -> {len(nex.gate_cols)}, experts {len(oex.expert_cols)} -> {len(nex.expert_cols)} "
          f"columns), {a_old} -> {N_ACTIONS} actions", flush=True)
    return model


def silence_unseen_opponent(model, obs_rms):
    """A policy that has never had an opponent (its normalizer never saw the
    opponent block's present flag set) has random, never-trained first-layer
    weights on every input only an opponent fills (env.OPPONENT_COLUMNS: an input
    that is always zero gets no gradient). Zero them, actor and critic, so those
    inputs start silent, as new inputs do (load_init), and are learned from there
    on. A no-op on the rungs without an opponent, where the inputs are zero anyway."""
    if float(obs_rms.mean[OPP_PRESENT]) != 0.0:
        return
    from sumo.policy_net import first_layers, positions
    cols = OPPONENT_COLUMNS
    with torch.no_grad():
        for lin, lcols, _ in first_layers(model.policy):
            pos, _c = positions(lcols, cols)
            if len(pos):
                lin.weight[:, torch.as_tensor(pos)] = 0.0
    print(f"no opponent seen yet: first-layer weights on its {len(cols)} inputs zeroed", flush=True)


def frozen_teacher(path: str, vn, venv, device):
    """A frozen copy of the policy at `path` (a teacher: goal distill, anchor, self-distilled cues) and its
    observation stats (`vn` its saved VecNormalize), with the never-varied inputs treated as --init treats
    them: unit scale, first-layer weights zeroed. Raw, an input switched on since it trained (opp_segs,
    reach) would reach it divided by ~1e-4 and clipped to +-10, through random weights (xF's actions moved
    ~5 noise stds that way)."""
    m = load_init(path, venv, dict(device=device), PPO)
    rms = widen_obs_rms(vn)
    flat = (rms.var < 1e-6) & (np.abs(rms.mean) < 1e-6)
    rms.mean[flat], rms.var[flat] = 0.0, 1.0
    silence_flat_inputs(m, np.flatnonzero(flat), quiet=True)
    return m.policy, rms


def silence_flat_inputs(model, cols, quiet: bool = False):
    """Zero every first-layer weight (actor and critic: the multi-expert actor's gate and experts
    too, sumo/policy_net.py) on inputs `cols` that never varied while this policy trained (its
    normalizer's variance ~0 at mean ~0): an input that is always zero gets no gradient, so those
    weights are still whatever the network started with. Silent, the input starts as a new input
    does (load_init) once a block turns on (opp_segs, reach_obs, ... did 2026-12-10) and is learned
    from there; with random weights it would push noise into every action the moment it did.
    Changes nothing the policy does now (those inputs are zero). silence_unseen_opponent is the
    older special case (no opponent ever seen)."""
    cols = np.asarray(cols, dtype=int)
    if not len(cols):
        return
    from sumo.env import block_slices
    from sumo.policy_net import first_layers, positions
    n = 0
    with torch.no_grad():
        for lin, lcols, _ in first_layers(model.policy):
            pos, _c = positions(lcols, cols)
            if len(pos):
                w = lin.weight[:, torch.as_tensor(pos)]
                n += int((w != 0).any(0).sum())
                lin.weight[:, torch.as_tensor(pos)] = 0.0
    if not n or quiet:
        return
    names = [f"{b} {int(np.sum((cols >= s.start) & (cols < s.stop)))}" for b, s in block_slices().items()
             if np.any((cols >= s.start) & (cols < s.stop))]
    print(f"inputs that never varied: first-layer weights zeroed ({', '.join(names)})", flush=True)


def silent_inputs(model, n_obs: int) -> np.ndarray:
    """Input columns no first layer reads (every weight on them zero, in every first layer that takes
    them: silence_flat_inputs' work, kept by training while the input stayed zero)."""
    from sumo.policy_net import first_layers, positions
    live = np.zeros(n_obs, bool)
    with torch.no_grad():
        for lin, lcols, _ in first_layers(model.policy):
            pos, c = positions(lcols, np.arange(n_obs))
            if len(pos):
                live[c] |= (lin.weight[:, torch.as_tensor(pos)] != 0).any(0).cpu().numpy()
    return np.flatnonzero(~live)


def widen_obs_rms(vn):
    """The running observation stats of a saved VecNormalize (`vn`), moved to today's
    layout (env.layout_map): new inputs get mean 0 / variance 1 (their raw size),
    retired ones are dropped. Held columns (frozen_rms.FrozenColsRMS) move with their inputs
    (a retired one is let go). A new block's placeholder stays for good under a running
    average this long: give it its real scale with scripts/rescale_inputs.py."""
    obs_rms = vn.obs_rms
    n_old = obs_rms.mean.shape[0]
    layout = vn.__dict__.get("obs_layout")
    from sumo.env import layout_of
    layout = layout_of(n_old, layout)
    if layout == OBS_LAYOUT:
        return obs_rms
    m = layout_map(layout)
    mean, var = np.zeros(OBS_DIM), np.ones(OBS_DIM)
    mean[m[m >= 0]], var[m[m >= 0]] = obs_rms.mean[m >= 0], obs_rms.var[m >= 0]
    obs_rms.mean, obs_rms.var = mean, var
    if hasattr(obs_rms, "frozen_cols"):
        to = m[np.asarray(obs_rms.frozen_cols, dtype=int)]
        keep = to >= 0
        obs_rms.frozen_cols = to[keep]
        obs_rms.frozen_mean, obs_rms.frozen_var = obs_rms.frozen_mean[keep], obs_rms.frozen_var[keep]
    return obs_rms


def _noise_cap(model, run_dir: str, k: float):
    """--noise-shrink: the policy's log-std capped at its value now minus ln k (per dim; kept in
    <run>/noise_cap.json and reused by later chunks), clamped there now and before every rollout (so after
    every update): a callback, since a patched model.train would be pickled into the saved zip."""
    import math
    path = os.path.join(run_dir, "noise_cap.json")
    ls = model.policy.log_std
    if os.path.exists(path):
        cap = torch.tensor(json.load(open(path))["log_std_cap"], dtype=ls.dtype, device=ls.device)
    else:
        cap = ls.detach().clone() - math.log(k)
        json.dump({"shrink": k, "log_std_cap": cap.cpu().tolist()}, open(path, "w"))
    with torch.no_grad():
        ls.copy_(torch.minimum(ls, cap))
    print(f"action noise capped: std mean {cap.exp().mean():.3f} (shrink {k:g})", flush=True)
    return NoiseCapCallback(cap)


class NoiseCapCallback(BaseCallback):
    """--noise-shrink: the policy's log-std held under `cap` at every rollout's start (after the update,
    before the workers get the weights)."""

    def __init__(self, cap):
        super().__init__()
        self.cap = cap

    def _on_rollout_start(self) -> None:
        with torch.no_grad():
            ls = self.model.policy.log_std
            ls.copy_(torch.minimum(ls, self.cap))

    def _on_step(self) -> bool:
        return True


# Flags removed from train.py that a ladder started before their removal still passes (it builds every
# chunk's command in memory) and ab_queue copies from ladder.log's last train line: accepted and ignored,
# {flag: number of values}. Empty it once the ladder has restarted and logged a train line without them.
RETIRED_FLAGS = {"--z-boost": 1,     # 2026-12-11 (a no-op on the multi-expert policy)
                 "--noise-beta": 1}  # 2026-12-11 (colored noise: off the ladder since it fell more)


def _drop_retired(argv: list[str]) -> list[str]:
    out, i = [], 0
    while i < len(argv):
        flag = argv[i].split("=", 1)[0]
        if flag in RETIRED_FLAGS:
            print(f"(ignoring retired {flag})", flush=True)
            i += 1 + (RETIRED_FLAGS[flag] if "=" not in argv[i] else 0)
            continue
        out.append(argv[i])
        i += 1
    return out


def envs_per_proc(args) -> None:
    """--envs-per-proc K (4 by default since 2026-12-28; before, the A/B queue's $SUMO_ENVS_PER_PROC, kept at 4 by
    envs_per_proc's A/B 2026-12-11): the --n-envs worker processes each play K envs (sumo/worker_rollouts.py),
    --n-steps / K steps an env a rollout, so the processes and the samples per update stay as the train line has
    them. An explicit --procs wins (and K is ignored)."""
    k = int(args.envs_per_proc)
    if k <= 1 or args.procs is not None or args.lockstep:
        return
    if args.n_steps % k:
        raise SystemExit(f"--envs-per-proc {k}: --n-steps {args.n_steps} doesn't split into {k}")
    args.procs, args.n_envs, args.n_steps = args.n_envs, args.n_envs * k, args.n_steps // k
    print(f"--envs-per-proc {k}: {args.procs} worker processes x {k} envs, {args.n_steps} steps an env "
          f"a rollout", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="stand", choices=CURRICULUM)
    ap.add_argument("--steps", type=float, default=20e6)
    ap.add_argument("--n-envs", type=int, default=12)
    ap.add_argument("--procs", type=int, default=None,
                    help="worker processes (default: one per env); with fewer, each plays n-envs / procs envs "
                         "together, its actor batched over them (sumo/worker_rollouts.py; 3-4 a process: the "
                         "multi-expert actor's weights read once a step for all of them. Avoid 2: a slow torch "
                         "path at batch 2). Keep --n-steps x --n-envs, the samples per update, as it was")
    ap.add_argument("--envs-per-proc", type=int, default=4,
                    help="envs each of the --n-envs worker processes plays (--n-steps split among them; 1: one "
                         "each). Ignored with --procs or --lockstep")
    ap.add_argument("--run-name", default=None)
    ap.add_argument("--init", default=None, help="zip to start from (previous stage or resume)")
    ap.add_argument("--opponent", default=None, help="frozen opponent zip (static_opponent stage)")
    ap.add_argument("--self-play", action="store_true", help="opponent sampled from runs/<run>/pool")
    ap.add_argument("--cost-weights", default=None, metavar="NAME=W,...",
                    help="bout stages: behaviour costs wrestler A pays, e.g. head=0.2 (sumo/costs.py; the ladder's "
                         "Lagrange multipliers)")
    ap.add_argument("--no-best", action="store_true",
                    help="don't write best.zip by mean return (bout stages: the ladder picks it by matches)")
    ap.add_argument("--rehearse", default="",
                    help="comma-separated earlier stages kept in training on some workers (anti-forgetting)")
    ap.add_argument("--rehearse-frac", type=float, default=0.25, help="share of workers that rehearse")
    ap.add_argument("--rehearse-dials", default=None, metavar="JSON",
                    help="a file of {stage: {values: {dial: v}, types: {type: {dial: v}}}}: those rehearsed "
                         "stages run at these dials, not as finished rungs (ladder.py: rehearsing forward)")
    ap.add_argument("--stage-set", default="", metavar="K=V,...",
                    help="stage attributes to override on the rung's own workers, for experiments (as probe.py's), "
                         "e.g. pull_give=0.3; bools take 1/0, numbers as numbers, else strings")
    ap.add_argument("--imitate", type=float, default=0.0,
                    help="helped imitation weight: on helped steps of a help declared \"imitate\" (stages.Stage.action_help, "
                         "docs/hand_holds.md), the squared "
                         "gap between the policy's mean action and the help's, from the inputs an unhelped episode "
                         "shows; sumo/symmetric_ppo.py set_imitate. 0 = off")
    ap.add_argument("--z-gain", type=float, default=1.0,
                    help="the strategy block's first-layer weights learn this x as fast (SymmetricPPO.set_input_gain)")
    ap.add_argument("--anchor", type=float, default=0.0,
                    help="anchor weight: on the rehearsal workers' states, the squared gap between the policy's "
                         "mean action and the run's starting policy's (frozen: anchor_teacher.zip, copied from the "
                         "first chunk's --init); sumo/symmetric_ppo.py set_anchor. 0 = off")
    ap.add_argument("--intent-label", dest="intent_label", type=float, default=0.0, metavar="W",
                    help="label wrestler A's walk command on every worker's steps (no help's target there) with the "
                         "one asking the gait for the velocity the stage asks (env.SumoEnv.intent_label; stages that "
                         "ask none get none), a label row of weight W in the imitation (needs --imitate). 0 = off")
    ap.add_argument("--trunk-floor", type=float, default=0.0, metavar="E",
                    help="a floor under the trunk's effort (0..1; the head effector: lumbar, thoracic, neck): on every "
                         "state, the policy's mean pulled up where it sits under E, never down (sumo/symmetric_ppo.py "
                         "set_floor; docs/hand_holds.md \"Floors\"). 0 = off")
    ap.add_argument("--floor-coef", type=float, default=1.0, help="the action floors' weight in the loss")
    ap.add_argument("--caps", type=float, default=0.0, metavar="T",
                    help="CAPS smoothness on the mean action (sumo/symmetric_ppo.py set_caps): the weight of the "
                         "squared step-to-step change. 0 = off")
    ap.add_argument("--rehearse-teacher", action=argparse.BooleanOptionalAction, default=True,
                    help="lean the rehearsal workers toward the stages slipping (sumo/teacher.py SlipTeacher)")
    ap.add_argument("--rehearse-remember", default=None, metavar="JSON",
                    help="a file of {stage: success}: rehearsed stages forgotten earlier and the level they "
                         "were once at; the rehearsal teacher counts them slipping from there (ladder.py)")
    ap.add_argument("--wrestler", default=None,
                    help="train as this body: 'median' or a wrestler id from data/wrestlers "
                         "(default: the BodyConfig defaults, untagged)")
    ap.add_argument("--bodies", default=None, metavar="A,B",
                    help="pin both wrestlers' bodies: eval body names or pNN (league percentile), e.g. p75,p85")
    ap.add_argument("--reset-stuck", action="store_true",
                    help="once this chunk, reset the policy's stuck hidden units without changing what it does "
                         "(sumo/unit_reset.py, docs/capacity.md)")
    ap.add_argument("--arch", choices=["mlp", "moe"], default="mlp",
                    help="a fresh policy's actor (without --init): the plain MLP, or the multi-expert actor "
                         "(sumo/moe_policy.py, docs/multi_expert.md). A policy from --init keeps its own")
    ap.add_argument("--experts", type=int, default=8, help="--arch moe: number of experts")
    ap.add_argument("--expert-hidden", default="256,256", help="--arch moe: each expert's hidden sizes")
    ap.add_argument("--expert-inputs", default="P", help="--arch moe: what the experts see (moe_policy.EXPERT_INPUTS: "
                                                          "P proprioception, PC + the command, F everything)")
    ap.add_argument("--gate-temp", type=float, default=1.0, help="--arch moe: the gate softmax's temperature")
    ap.add_argument("--moe-balance", type=float, default=0.01,
                    help="weight of the gate's balance term (KL of the minibatch's mean gate weight from uniform; "
                         "multi-expert policies only, needs SymmetricPPO)")
    ap.add_argument("--n-steps", type=int, default=512,
                    help="steps per worker per rollout (samples per update = this x --n-envs)")
    ap.add_argument("--minibatches", type=int, default=4, help="minibatches per epoch")
    ap.add_argument("--n-epochs", type=int, default=5, help="PPO epochs per update")
    ap.add_argument("--obs-window", type=float, default=0.0,
                    help="give the observation and reward normalizers a finite memory of ~this many samples "
                         "(sumo/frozen_rms.py; saved with them, so later chunks keep it). 0: as saved")
    ap.add_argument("--obs-count", type=float, default=0.0,
                    help="treat the saved observation normalizer as measured over this many samples "
                         "(count raised to it), so training moves them by that share; with --obs-window the same: "
                         "a long memory (a distilled student's 1e7-sample stats drifted in one rung)")
    ap.add_argument("--distil-from", default="", metavar="ZIP",
                    help="distil this frozen policy into the fresh one (--arch; no --init) instead of PPO "
                         "(sumo/distil.py, docs/multi_expert.md): its states from these workers, teacher driving "
                         "first then the student (DAgger), its own normalizer, the student's fresh")
    ap.add_argument("--distil-beta", default="2e6,8e6", metavar="A,B",
                    help="the teacher drives every rollout for A steps, then a share falling to 0 at B")
    ap.add_argument("--distil-also", default="", metavar="NAME:E:HIDDEN:INPUTS;...",
                    help="more students distilled alongside, sharing the states and taking turns to drive, each "
                         "a multi-expert actor (E experts of HIDDEN e.g. 256-256, inputs P / PC / F; E 1 with "
                         "512-256-128 and F is a fresh LayerNorm MLP); saved to <run>/students/NAME/")
    ap.add_argument("--distil-pool", type=int, default=400_000, help="states kept for distillation (a ring)")
    ap.add_argument("--distil-lr", type=float, default=3e-4)
    ap.add_argument("--distil-grad-steps", type=int, default=8, help="minibatches of 4096 per rollout")
    ap.add_argument("--input-lr", default="", metavar="BLOCK=K,...",
                    help="the first layer's weights on these observation blocks take K times the optimizer's "
                         "step (e.g. self_segs=30): for new inputs starting from zero under the KL-adaptive "
                         "rate's floor (docs/capacity.md)")
    ap.add_argument("--reset-stuck-max-kl",type=float, default=0.03,
                    help="roll the reset back if the action distribution moves past this KL on any step")
    ap.add_argument("--body-difficulty", dest="body_difficulty", type=float, default=0.0,
                    help="body randomization: each episode a made-up wrestler spread over this share of the "
                         "league (0 = off, 1 = all of it); see roster.random_athlete")
    ap.add_argument("--push-difficulty", dest="push_difficulty", type=float, default=None,
                    help="push strength for the shoved stages (the ladder's push difficulty); default: the stage's own")
    ap.add_argument("--dials", default=None,
                    help="adaptive difficulty (sumo/difficulty.py): the dials and their ranges, e.g. "
                         "'push=0.4:0.6,body=0.5:1'. Overrides --push-difficulty / --body-difficulty")
    ap.add_argument("--difficulty", type=float, default=0.0,
                    help="starting difficulty when the run has no difficulty.json yet")
    ap.add_argument("--difficulty-max", type=float, default=1.0,
                    help="the most the difficulty rises to; past 1 only the push dial goes on "
                         "(sumo/difficulty.py OVERSHOOT), training harder than the gate judges")
    ap.add_argument("--difficulty-up", type=float, default=0.6, help="raise at this success share or more")
    ap.add_argument("--difficulty-down", type=float, default=0.3, help="lower below this success share")
    ap.add_argument("--difficulty-step", type=float, default=0.02)
    ap.add_argument("--difficulty-window", type=int, default=60, help="episodes per decision")
    ap.add_argument("--backslide", type=float, default=0.2,
                    help="the difficulty never falls more than this below its high-water mark")
    ap.add_argument("--teacher", action=argparse.BooleanOptionalAction, default=True,
                    help="lean training toward the episode types it is behind on (sumo/teacher.py)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--save-every", type=float, default=500_000)
    ap.add_argument("--restart-file", default=None,
                    help="stop just after a checkpoint save while this file exists, writing <run>/restart.json "
                         "(the steps done); ladder.py then runs the rest of the chunk on the code on disk")
    ap.add_argument("--torch-threads", type=int, default=4)
    ap.add_argument("--device", default="cuda",
                    help="where PPO's networks train and act (cuda: the update is ~15x faster than "
                         "on the CPU; falls back to cpu when there is no GPU)")
    ap.add_argument("--lockstep", action="store_true",
                    help="SB3's rollout loop (every env stepped in lockstep from the trainer) instead of "
                         "each worker playing its own rollout with a policy copy (sumo/worker_rollouts.py)")
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--kl-lr", type=float, default=None, metavar="KL",
                    help="adapt the learning rate to keep each update's approx KL near KL (sumo/adaptive_lr.py; "
                         "--lr is then the first chunk's start, later chunks resume from runs/<run>/lr.json)")
    ap.add_argument("--target-kl", type=float, default=0.03,
                    help="PPO's early stop: an update's epochs stop once a minibatch's approx KL passes 1.5 x this. "
                         "Raise it with --kl-lr's target (both are in noise-std units, so the noise cap made every "
                         "move of the mean cost ~10-100x the KL: docs/capacity.md)")
    ap.add_argument("--clip-range", type=float, default=0.2,
                    help="PPO's ratio clip (also in noise-std units: see --target-kl)")
    ap.add_argument("--ent-coef", type=float, default=0.0, help="PPO entropy bonus (keeps exploration up)")
    ap.add_argument("--noise-shrink", type=float, default=0.0,
                    help="cap the action noise at the --init policy's std / K, every dim (2026-12-01: at H 0.57 the "
                         "policy falls in every sampled episode of the balance stages at its own noise, and still at "
                         "a quarter of it). The cap is kept in <run>/noise_cap.json, so later chunks keep it rather "
                         "than shrinking again; it holds after every update (the entropy bonus can't lift it)")
    ap.add_argument("--min-log-std", type=float, default=None,
                    help="raise the --init policy's action noise to at least this log-std (fresh exploration "
                         "when a new skill starts from a converged policy)")
    ap.add_argument("--mirror", type=float, default=0.0,
                    help="mirror-symmetry loss weight (sumo/symmetric_ppo.py; 0 = plain PPO)")
    ap.add_argument("--mirror-ramp", type=float, default=2e6,
                    help="timesteps from the rung's start over which the mirror weight ramps in")
    ap.add_argument("--mirror-vf", type=float, default=0.5, help="critic's share of the mirror loss")
    ap.add_argument("--distill", type=float, default=0.0,
                    help="goal self-distillation weight (sumo/goal_distill.py: no-goal opponent samples pulled "
                         "toward the policy's own action with the goal filled in from the opponent; 0 = off)")
    ap.add_argument("--distill-fade", type=float, default=0.0,
                    help="timesteps from the run's first distilled step over which the weight fades to 0 (0 = never)")
    ap.add_argument("--allow-unimitated", action="store_true",
                    help="train a stage whose hand-hold overrides actions declared \"imitate\" with --imitate 0 "
                         "(an A/B of the imitation itself; stages.help_problems)")
    args = ap.parse_args(_drop_retired(sys.argv[1:]))
    envs_per_proc(args)
    if not args.lockstep:            # game mode (sumo/game_mode.py): fewer worker processes, the same envs
        from sumo import game_mode
        p = game_mode.procs_for(args.n_envs, args.procs)
        if p != args.procs:
            print(f"game mode: {args.n_envs} envs in {p} worker processes (was {args.procs or args.n_envs})",
                  flush=True)
            args.procs = p

    from sumo.full_speed import opt_out
    opt_out()                     # never parked on the E-cores, however it was launched
    torch.set_num_threads(args.torch_threads)
    if args.device.startswith("cuda") and not torch.cuda.is_available():
        print(f"--device {args.device}: no CUDA GPU here, training on the CPU", flush=True)
        args.device = "cpu"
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
    if args.cost_weights:
        from sumo.costs import parse_weights
        stage_kwargs["cost_weights"] = parse_weights(args.cost_weights)
        if args.lockstep:
            raise SystemExit("--cost-weights needs the worker rollouts (no --lockstep): they run the cost critic's GAE")
        print("cost weights: " + "  ".join(f"{k} {v:g}" for k, v in stage_kwargs["cost_weights"].items()), flush=True)
    if args.stage_set:
        sset = {}
        for kv in filter(None, args.stage_set.split(",")):
            k, v = kv.split("=", 1)
            old = getattr(STAGES[args.stage], k)
            if isinstance(old, bool):
                v = v.lower() in ("1", "true", "on", "yes")
            elif isinstance(old, (int, float)):
                v = type(old)(v)
            sset[k] = v
        stage_kwargs["stage_set"] = sset
        print("stage set: " + "  ".join(f"{k}={v!r}" for k, v in sset.items()), flush=True)
    # this process is training the run (runs/<run>/train_pid.json, removed on a clean exit;
    # live.py tells the viewer, whose header then shows the run as training, ladder or not)
    from sumo import ladder_pid
    ladder_pid.write_trainer(run_dir)
    # progress beats (<run>/heartbeat.json) for the ladder's watchdog and the viewer's hung icon; a main thread
    # stuck past hang_watch.DUMP_S dumps its stacks to <run>/hang/ (sumo/hang_watch.py)
    from sumo import hang_watch
    beat = hang_watch.Beat(run_dir)
    dials, adapter, diff_state = None, None, {}
    # what this run trains, for anything that follows a run it can't tell from its name
    # (live.py: a run outside the ladder, e.g. scripts/step_apart.py's): rewritten each chunk
    with open(os.path.join(run_dir, "run_info.json"), "w") as f:
        json.dump({"stage": args.stage, "wrestler": args.wrestler, "bodies": args.bodies or "", "dials": args.dials or "",
                   "stage_set": stage_kwargs.get("stage_set", {}), "rehearse": args.rehearse,
                   # (live.py turns the intent labels on too, so its replays log them for the
                   # body card's imitation rings)
                   "imitate": args.imitate, "intent_label": args.intent_label, "trunk_floor": args.trunk_floor,
                   # and the import-time $SUMO_* ones (an open A/B's: runs.env_names; live.py restarts itself
                   # under them)
                   "env": _runs_env_now(),
                   # the code it trains on (a checkout of it replays the run on its own body: runs.git_commit)
                   "commit": _runs_git_commit(),
                   # $SUMO_GAIT_SET, the gait's overrides it trained on (GaitParams.load; live.py applies them)
                   "gait_set": os.environ.get("SUMO_GAIT_SET", ""),
                   "started": time.strftime("%Y-%m-%d %H:%M:%S")}, f, indent=1)
    if args.dials:
        dials = diff_mod.parse_dials(args.dials)
    if args.stage in STAGES:          # the hand-hold's action help against its imitation (docs/hand_holds.md)
        bad = help_problems(args.stage, args.imitate, helped=bool(dials) and "hand_hold" in dials)
        if bad and not args.allow_unimitated:
            raise SystemExit("train: " + "\n  ".join(bad) + "\n(--allow-unimitated to train it anyway)")
        for p in bad:
            print(f"WARNING (--allow-unimitated): {p}", flush=True)
        if args.imitate > 0 and "imitate" not in STAGES[args.stage].action_help.values() and not args.intent_label:
            print(f"--imitate {args.imitate}: {args.stage} declares no imitated help; nothing to imitate", flush=True)
    if args.dials:
        diff_state = diff_mod.load(run_dir) or {}
        adapter = diff_mod.Adapter(diff_state.get("difficulty", args.difficulty), diff_state.get("high_water"),
                                   up=args.difficulty_up, down=args.difficulty_down, step=args.difficulty_step,
                                   window=args.difficulty_window, backslide=args.backslide, top=args.difficulty_max)
        vals = diff_mod.dial_values(dials, adapter.difficulty)
        print(f"difficulty {adapter.difficulty:.2f} (high water {adapter.high_water:.2f}): "
              + "  ".join(f"{k} {v:g}" for k, v in vals.items()), flush=True)
        if "push" in vals:
            args.push_difficulty = vals["push"]
        if "body" in vals:
            args.body_difficulty = vals["body"]
    if args.push_difficulty is not None:
        stage_kwargs["push_scale"] = args.push_difficulty
        print(f"push difficulty {args.push_difficulty}", flush=True)

    env_kwargs = {}
    if args.wrestler:
        env_kwargs["athletes"] = [roster.resolve_athlete(args.wrestler)]
        os.environ["SUMO_WRESTLER"] = args.wrestler     # (workers inherit it) stages.find_policy
    if args.bodies:                                     # (both wrestlers' bodies pinned: lift_only)
        env_kwargs["athletes"] = [roster.body_named(n) for n in args.bodies.split(",")]
    if args.body_difficulty > 0:
        env_kwargs["body_difficulty"] = args.body_difficulty
        print(f"body difficulty {args.body_difficulty}", flush=True)

    rehearse = [r for r in args.rehearse.split(",") if r]
    for r in rehearse:
        assert r in CURRICULUM, f"unknown stage {r}"
    # rehearsal workers each draw a stage from the whole list every episode (SumoEnv
    # with several stages), run as at the end of its rung (SumoEnv rehearsal): with
    # one fixed stage per worker, a list longer than the workers lost its tail
    n_reh = round(args.n_envs * args.rehearse_frac) if rehearse else 0
    reh = ",".join(rehearse)
    env_stages = [args.stage] * (args.n_envs - n_reh) + [reh] * n_reh
    env_fns = []
    for i, st in enumerate(env_stages):
        main = i < args.n_envs - n_reh
        env_fns += make_env_fns(st, 1, args.seed + i, stage_kwargs if main else None,
                                env_kwargs if main else {**env_kwargs, "rehearsal": True})
    beat.beat("starting workers")
    print("workers:", {args.stage: args.n_envs - n_reh}, f"+ {n_reh} rehearsing {reh} (drawn per episode)"
          if n_reh else "", flush=True)
    if args.lockstep:
        if args.procs and args.procs != args.n_envs:
            raise SystemExit("--procs needs the worker rollouts (no --lockstep)")
        venv = SubprocVecEnv(env_fns, start_method=MP_START)
    else:
        from sumo.worker_rollouts import RolloutVecEnv
        venv = RolloutVecEnv(env_fns, start_method=MP_START, procs=args.procs)
    from sumo import bench               # training-speed timing, only with SUMO_BENCH set
    venv = bench.wrap_venv(venv)
    bench_venv = venv
    reh_idx = list(range(args.n_envs - n_reh, args.n_envs))
    if n_reh and args.rehearse_dials:
        with open(args.rehearse_dials) as f:
            sd = {k: v for k, v in json.load(f).items() if k in rehearse}
        if sd:
            venv.env_method("set_stage_dials", sd, indices=reh_idx)
            print("rehearsing at their own difficulty: " + ", ".join(sd), flush=True)
    beat.beat("workers up")
    types = venv.env_method("episode_types", indices=[0])[0]    # worker 0 trains the rung's stage
    if adapter is not None:
        adapter.types = types
        if len(types) > 1:
            adapter = diff_mod.TypedAdapter.from_state(
                types, diff_state, args.difficulty, up=args.difficulty_up, down=args.difficulty_down,
                step=args.difficulty_step, window=args.difficulty_window, backslide=args.backslide, top=args.difficulty_max)
            print("difficulty per episode type: " + "  ".join(f"{t} {s.difficulty:.2f}"
                                                              for t, s in adapter.by.items()), flush=True)
    venv = VecMonitor(venv)
    venv = VecNormalize(venv, norm_obs=True, norm_reward=True, clip_obs=10.0, gamma=0.99)
    venv.obs_layout = OBS_LAYOUT     # saved with it (pickled): which inputs the policy has (env.OBS_LAYOUTS)

    n_steps = args.n_steps
    ppo_kwargs = dict(
        n_steps=n_steps, batch_size=n_steps * args.n_envs // args.minibatches, n_epochs=args.n_epochs,
        learning_rate=args.lr, gamma=0.99, gae_lambda=0.95, clip_range=args.clip_range,
        ent_coef=args.ent_coef, vf_coef=0.5, max_grad_norm=0.5, target_kl=args.target_kl,
        tensorboard_log=os.path.join(run_dir, "tb"), seed=args.seed, device=args.device, verbose=0,
    )
    algo = PPO
    cost_critic = bool(args.cost_weights)
    if args.mirror > 0 or args.distill > 0 or args.anchor > 0 or args.imitate > 0 or args.trunk_floor > 0 or cost_critic or args.caps:
        from sumo.symmetric_ppo import SymmetricPPO
        algo = SymmetricPPO
    if args.lockstep:
        from sumo.cpu_rollouts import with_cpu_rollouts
        algo = with_cpu_rollouts(algo)
    else:
        from sumo.worker_rollouts import with_worker_rollouts
        algo = with_worker_rollouts(algo)
    if args.kl_lr:
        from sumo.adaptive_lr import with_adaptive_lr
        algo = with_adaptive_lr(algo)
    if args.distil_from:
        if args.init or args.imitate or args.kl_lr or args.anchor or args.noise_shrink:
            raise SystemExit("--distil-from: a fresh student (no --init) without --imitate / --kl-lr / --anchor / "
                             "--noise-shrink (its update is the distillation)")
        from sumo.distil import with_distil
        algo = with_distil(algo)
    silenced = np.zeros(0, int)     # (inputs whose weights silence_flat_inputs zeroed: MeasureSilencedCallback)
    if args.init:
        print(f"initialising from {args.init}")
        model = load_init(args.init, venv, ppo_kwargs, algo)
        vn = args.init[:-4] + "_vecnormalize.pkl"
        if os.path.exists(vn):
            with open(vn, "rb") as f:
                obs_rms = widen_obs_rms(pickle.load(f))   # (other layouts moved to today's)
            venv.obs_rms = obs_rms                         # keep observation scaling consistent
            # inputs that never varied in the earlier stages (e.g. a velocity command that was
            # always 0) would be divided by ~0 and clip to +-10 once they do vary: give them
            # unit scale instead, so they enter the network at their raw size
            flat = (obs_rms.var < 1e-6) & (np.abs(obs_rms.mean) < 1e-6)
            venv.obs_rms.mean[flat], venv.obs_rms.var[flat] = 0.0, 1.0
            silence_unseen_opponent(model, venv.obs_rms)
            silence_flat_inputs(model, np.flatnonzero(flat))
            # and inputs silenced in an earlier chunk that are still zero: after the reset above a long
            # memory (--obs-count) keeps their placeholder variance ~1, so `flat` misses them; their weights
            # are still all zero, so measure them when they vary as well
            quiet = np.zeros(len(flat), bool)
            quiet[silent_inputs(model, len(flat))] = True
            quiet &= np.abs(venv.obs_rms.mean) < 1e-6
            silenced = np.flatnonzero(flat | quiet)
        if args.min_log_std is not None:
            with torch.no_grad():
                model.policy.log_std.clamp_(min=args.min_log_std)
            print(f"action noise raised to log-std >= {args.min_log_std}", flush=True)
    elif args.arch == "moe":
        from sumo.moe_policy import MoEPolicy, policy_kwargs as moe_kwargs
        pk = moe_kwargs(dict(experts=args.experts, hidden=[int(h) for h in args.expert_hidden.split(",")],
                             expert_inputs=args.expert_inputs, temp=args.gate_temp))
        model = algo(MoEPolicy, venv, policy_kwargs=pk, **ppo_kwargs)
    else:
        policy_kwargs = dict(net_arch=dict(pi=[512, 256, 128], vf=[512, 256, 128]),
                             activation_fn=torch.nn.ELU, log_std_init=-1.0)
        model = algo("MlpPolicy", venv, policy_kwargs=policy_kwargs, **ppo_kwargs)
    from sumo.policy_net import describe, is_moe
    print(f"network: {describe(model.policy)}", flush=True)
    _ri = os.path.join(run_dir, "run_info.json")
    with open(_ri) as f:
        _info = json.load(f)
    _info["network"] = describe(model.policy)
    _info["ppo"] = {"n_steps": args.n_steps, "n_envs": args.n_envs, "minibatches": args.minibatches,
                    "n_epochs": args.n_epochs, "procs": args.procs or args.n_envs}
    with open(_ri, "w") as f:
        json.dump(_info, f, indent=1)
    if is_moe(model.policy):
        if not hasattr(model, "set_symmetry"):
            raise SystemExit("the multi-expert actor needs SymmetricPPO (its balance term): add --mirror")
        model.moe_balance = args.moe_balance
        if args.reset_stuck:
            raise SystemExit("--reset-stuck: not ported to the multi-expert actor yet (docs/multi_expert.md)")
    if args.intent_label > 0:
        if args.imitate <= 0:
            raise SystemExit("--intent-label needs --imitate (its rows are imitation labels)")
        venv.env_method("set_intent_label", args.intent_label)
        print(f"walk command intent labels at weight {args.intent_label} on every worker", flush=True)
    mask_privileged(model)
    if args.input_lr:
        boost_input_lr(model, args.input_lr)
    if args.mirror > 0:
        from sumo.mirror import symmetrize_rms
        symmetrize_rms(venv.obs_rms)       # (again below; freezing needs the symmetric values)
    # held stats: the asked velocity (docs/running.md), and the static blocks once
    # scripts/rescale_inputs.py has given them their real scale (holding the placeholders of a
    # policy it hasn't seen, or a fresh run's, would keep them wrong for good)
    rescaled = getattr(venv.obs_rms, "rescaled", None)
    venv.obs_rms = freeze_obs_stats(venv.obs_rms, FROZEN_OBS if rescaled else FROZEN_CMD_OBS)
    if args.distil_from:      # the student's normalizer: fresh, but held columns as the teacher holds them
        with open(args.distil_from[:-4] + "_vecnormalize.pkl", "rb") as f:
            t_vn = pickle.load(f)
        t_rms = widen_obs_rms(t_vn)
        fr = venv.obs_rms
        if hasattr(t_rms, "frozen_cols"):
            at = {int(c): i for i, c in enumerate(t_rms.frozen_cols)}
            for i, c in enumerate(fr.frozen_cols):
                if int(c) in at:
                    fr.frozen_mean[i], fr.frozen_var[i] = t_rms.frozen_mean[at[int(c)]], t_rms.frozen_var[at[int(c)]]
            fr.mean[fr.frozen_cols], fr.var[fr.frozen_cols] = fr.frozen_mean, fr.frozen_var
        import copy as _copy
        venv.ret_rms = _copy.deepcopy(t_vn.ret_rms)
        teacher = load_init(args.distil_from, venv, {**ppo_kwargs, "device": args.device}, PPO)
        a, b = (float(x) for x in args.distil_beta.split(","))
        from sumo.distil import parse_students
        from sumo.moe_policy import MoEPolicy, policy_kwargs as moe_kwargs
        extras = {n: PPO(MoEPolicy, venv, policy_kwargs=moe_kwargs(cfg),
                         **{k: v for k, v in ppo_kwargs.items() if k != "tensorboard_log"})
                  for n, cfg in parse_students(args.distil_also).items()}
        for n, m in extras.items():
            print(f"  also distilling into {n}: {describe(m.policy)}", flush=True)
        model.setup_distil(teacher.policy.to(model.device), t_rms, venv.epsilon, venv.clip_obs, (a, b),
                           pool=args.distil_pool, grad_steps=args.distil_grad_steps, lr=args.distil_lr, seed=args.seed,
                           extras=extras, run_dir=run_dir)
        print(f"distilling {args.distil_from} ({describe(teacher.policy)}) into this {describe(model.policy)['arch']}: "
              f"teacher drives for {a:.3g} steps, none from {b:.3g}; pool {args.distil_pool}", flush=True)
    if args.obs_window:
        from sumo.frozen_rms import windowed
        venv.obs_rms = windowed(venv.obs_rms, args.obs_window)
        venv.ret_rms = windowed(venv.ret_rms, args.obs_window)
    if args.obs_count:
        from sumo.frozen_rms import trusted
        # not ret_rms: --init never loads it, so this would pin a fresh one at variance 1 (moe_fertility_drills2
        # x trained on rewards scaled ~8x c's that way)
        trusted(venv.obs_rms, args.obs_count)
        print(f"observation normalizer counts as {args.obs_count:.3g} samples", flush=True)
    if getattr(venv.obs_rms, "window", 0):
        print(f"normalizers remember ~{venv.obs_rms.window:.3g} samples", flush=True)
    if args.init and not rescaled:
        print(f"WARNING: {args.init}'s input normalization was never re-measured; inputs added after the "
              f"first rungs may reach the network at a fraction of their scale: run scripts/rescale_inputs.py "
              f"on it", flush=True)
    if args.kl_lr:
        lr0 = model.setup_adaptive_lr(args.kl_lr, args.lr, os.path.join(run_dir, "lr.json"))
        print(f"KL-adaptive learning rate: target KL {args.kl_lr}, starting at {lr0:.2e}", flush=True)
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

    if args.distill > 0:
        if args.mirror <= 0:
            model.set_symmetry(0.0)
        # the fade counts from the first chunk of this run that distilled, and the
        # teacher is the policy as it was then (a frozen copy: sumo/goal_distill.py)
        mark = os.path.join(run_dir, "distill_start.txt")
        teacher_zip = os.path.join(run_dir, "distill_teacher.zip")
        if not os.path.exists(teacher_zip):
            if not args.init:
                raise SystemExit("--distill needs a teacher: --init (the first chunk's) is copied as it")
            shutil.copyfile(args.init, teacher_zip)
            shutil.copyfile(args.init[:-4] + "_vecnormalize.pkl", teacher_zip[:-4] + "_vecnormalize.pkl")
            with open(mark, "w") as f:
                f.write(str(model.num_timesteps))
        with open(mark) as f:
            t0 = int(f.read().strip())
        with open(teacher_zip[:-4] + "_vecnormalize.pkl", "rb") as f:
            t_vn = pickle.load(f)
        # (a teacher saved with another observation layout is moved to today's, as --init is)
        teacher, t_rms = frozen_teacher(teacher_zip, t_vn, venv, model.device)
        model.set_distill(args.distill, args.distill_fade, t0, teacher=teacher,
                          teacher_rms=t_rms, teacher_eps=t_vn.epsilon)
        print(f"goal self-distillation {args.distill} toward the frozen {teacher_zip}, fading over "
              f"{args.distill_fade:.0f} steps from step {t0} (now {model.num_timesteps}: "
              f"{model.current_distill_coef():.3f})", flush=True)

    if args.anchor > 0 and n_reh:
        if args.mirror <= 0 and args.distill <= 0:
            model.set_symmetry(0.0)
        a_zip = os.path.join(run_dir, "anchor_teacher.zip")
        if not os.path.exists(a_zip):           # the run's starting policy, once
            if not args.init:
                raise SystemExit("--anchor needs a starting policy: the first chunk's --init is copied as it")
            shutil.copyfile(args.init, a_zip)
            shutil.copyfile(args.init[:-4] + "_vecnormalize.pkl", a_zip[:-4] + "_vecnormalize.pkl")
        with open(a_zip[:-4] + "_vecnormalize.pkl", "rb") as f:
            a_vn = pickle.load(f)
        anchor, a_rms = frozen_teacher(a_zip, a_vn, venv, model.device)
        model.set_anchor(args.anchor, reh_idx, teacher=anchor, teacher_rms=a_rms,
                         teacher_eps=a_vn.epsilon, free=ANCHOR_FREE)
        print(f"anchor {args.anchor} on the {n_reh} rehearsal workers, toward the frozen {a_zip} "
              f"(action dims {ANCHOR_FREE} free)", flush=True)

    if args.z_gain != 1.0:
        from sumo.env import block_slices
        zc = list(range(*block_slices()["strat"].indices(OBS_DIM)))
        if not hasattr(model, "set_input_gain"):
            raise SystemExit("--z-gain needs SymmetricPPO (mirror, distill, anchor or imitate on)")
        model.set_input_gain(zc, args.z_gain)
        print(f"z gain {args.z_gain}: strategy inputs {zc[0]}..{zc[-1]} learn {args.z_gain}x as fast", flush=True)

    if args.imitate > 0:
        if args.mirror <= 0 and args.distill <= 0 and not (args.anchor > 0 and n_reh):
            model.set_symmetry(0.0)
        own = stage_kwargs.get("stage_set", {}).get("self_distills", getattr(STAGES.get(args.stage), "self_distills", False))
        # self-distillation rows (Drills' pull cues, `self_distills`) come from the rung's own stage or
        # from a rehearsed one; either way they need the frozen teacher (without it the live policy is
        # its own teacher, and the cheapest fit is to stop listening to the cues: goal_distill v1,
        # 2026-11-18). Until 2026-11-24 only the rung's own stage was checked.
        cued = bool(own) or any(getattr(STAGES.get(r), "self_distills", False) for r in rehearse)
        if cued:                             # self-distillation: the chunk's starting policy, frozen, on the cued view
            if not args.init:
                raise SystemExit("self-distilled cues need --init: its frozen copy is the self-distillation teacher")
            with open(args.init[:-4] + "_vecnormalize.pkl", "rb") as f:
                i_vn = pickle.load(f)
            i_teacher, i_rms = frozen_teacher(args.init, i_vn, venv, model.device)
            model.set_imitate(args.imitate, teacher=i_teacher, teacher_rms=i_rms, teacher_eps=i_vn.epsilon)
            print(f"helped imitation {args.imitate}, self-distilled cues: every action toward the frozen {args.init} "
                  f"on the cued inputs, from the unhelped ones", flush=True)
        else:
            model.set_imitate(args.imitate)
            print(f"helped imitation {args.imitate}: on helped steps, the help's actions from unhelped inputs", flush=True)

    if hasattr(model, "set_caps"):               # (every chunk: a loaded zip keeps the last one's)
        model.set_caps(args.caps)
        if args.caps:
            print(f"CAPS on the mean action: temporal {model.caps_t:g}", flush=True)

    if hasattr(model, "set_floor"):              # (every chunk: a loaded zip keeps the last one's)
        from sumo.wrestler import A_EFFORT
        floors = {A_EFFORT.start + 4: 2.0 * args.trunk_floor - 1.0} if args.trunk_floor > 0 else {}
        model.set_floor(floors, args.floor_coef)
        if floors:
            print(f"trunk effort floor {args.trunk_floor} (action {2.0 * args.trunk_floor - 1.0:+.2f}) at "
                  f"weight {args.floor_coef}, every state", flush=True)

    if cost_critic:
        from sumo.costs import priced
        if args.mirror <= 0 and args.distill <= 0 and not (args.anchor > 0 and n_reh) and args.imitate <= 0:
            model.set_symmetry(0.0)
        w = stage_kwargs["cost_weights"]
        names = priced(w)
        side = args.init[:-4] + "_costcritic.pt" if args.init else None
        got = bool(side and os.path.exists(side) and model.load_cost_critic(side, names))
        model.set_costs(names, w)
        print(f"cost critic for {', '.join(names)} ({'from ' + side if got else 'fresh'}), multipliers "
              + "  ".join(f"{k} {w[k]:g}" for k in names), flush=True)

    from stable_baselines3.common.callbacks import CallbackList
    cbs = [SaveCallback(run_dir, int(args.save_every), pool_every, env_stages, save_best=not args.no_best,
                        restart_file=args.restart_file)]
    if adapter is not None:
        cbs.append(DifficultyCallback(run_dir, args.stage, env_stages, dials, adapter, diff_state))
    if types:
        cbs.append(TeacherCallback(run_dir, args.stage, env_stages, types, args.teacher, int(args.save_every)))
    if n_reh and args.rehearse_teacher and len(rehearse) > 1:
        remembered = None
        if args.rehearse_remember:
            with open(args.rehearse_remember) as f:
                remembered = json.load(f)
            print(f"rehearsal: forgotten stages, slipping from their remembered success: {remembered}", flush=True)
        cbs.append(RehearseTeacherCallback(run_dir, rehearse, reh_idx, int(args.save_every), remembered))
    if args.body_difficulty > 0 and args.stage in env_stages:
        regions = venv.env_method("body_regions", indices=[env_stages.index(args.stage)])[0]
        if regions:
            cbs.append(TeacherCallback(run_dir, args.stage, env_stages, regions, args.teacher,
                                       int(args.save_every), body=True))
    bench_cb = bench.callback(bench_venv)
    if bench_cb is not None:
        cbs.append(bench_cb)
    if args.noise_shrink:
        cbs.append(_noise_cap(model, run_dir, args.noise_shrink))
    if args.imitate > 0 or args.caps:             # (also hands CAPS each step's info["caps_free"])
        cbs.append(ImitateCallback())
    if len(silenced):
        cbs.append(MeasureSilencedCallback(silenced, venv))
    if args.reset_stuck:
        if args.lockstep:
            raise SystemExit("--reset-stuck doesn't work with --lockstep (its rollouts run on a CPU copy)")
        cbs.append(ResetStuckCallback(run_dir, int(args.seed), args.reset_stuck_max_kl))
    cbs.append(hang_watch.beat_callback(beat))
    cb = CallbackList(cbs)
    beat.beat("first rollout")
    print(f"training stage '{args.stage}' -> {run_dir} with {args.n_envs} envs", flush=True)
    from sumo.moe_policy import keep_cols
    keep_cols(model)            # (a multi-expert policy's columns saved with it)
    try:
        model.learn(total_timesteps=int(args.steps), callback=cb, tb_log_name=args.stage,
                    reset_num_timesteps=not bool(args.init))
    finally:
        if args.kl_lr:
            model.save_lr_state()
        if args.distil_from:
            model.save_students()
        beat.beat("saving")
        save_pair(model, venv, os.path.join(run_dir, "latest"))
        venv.close()
    beat.close()


if __name__ == "__main__":
    main()
