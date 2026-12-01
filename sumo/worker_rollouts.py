"""Rollouts collected inside the env workers, each at its own pace.

SB3's on-policy loop steps every env in lockstep: the trainer runs the policy on all
observations, sends the actions, and waits for the slowest worker before the next
step. Our env steps vary a lot (a solo step ~2 ms, a two-wrestler one ~5 ms, a reset
30-100 ms), so on the 12-worker ladder setup the trainer waited on workers 84% of
each rollout while the workers sat idle ~67% of it (docs/perf_plan.md).

Here each worker holds a CPU copy of the policy and plays its env for the whole
rollout (n_steps) on its own: normalize the observation with the VecNormalize stats
as they were when the rollout began, sample the action, step, reset on episode end.
It returns arrays, and the trainer replays them step by step through what SB3 would
have done in between: VecNormalize's statistics (obs_rms updated with each step's
observations, ret_rms with each step's discounted returns, in the same order, so the
saved stats evolve as before), VecMonitor's episode records, the callbacks' on_step
(infos, dones, num_timesteps), the info buffer, timeout bootstrapping, the rollout
buffer and the final GAE.

What differs from SB3's loop: within one rollout the observations are normalized with
the stats from its start (SB3 updates them every step), and callbacks that change the
envs (dials, teachers, stage weights) take effect from the next rollout (they run in
the replay, after the workers have played it). Both are slow-moving. Action noise comes
from each worker's own torch generator (seeded per worker), or with a noise beta
(train.py --noise-beta) from its sumo/colored_noise.py stream, one sequence per episode.

A judge (train.py --human-judge det, `set_judge`): each worker also holds a second env
on the rehearsed stages and plays it `k` steps a rollout with the policy's mean action
(no noise), off the books (nothing of it reaches the buffer or the callbacks' steps);
its finished episodes (stage, success, the body schedule's level they ran at) come back
in the rollout's "judge" list (WorkerRollouts.judge_results), for sumo/human.py's pacer.
Its settings arrive by env_method names prefixed "judge:" (only the judge env gets them).

Used by train.py unless --lockstep.
"""
from __future__ import annotations

import multiprocessing as mp
import time
from typing import Any

import numpy as np
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor, VecNormalize
from stable_baselines3.common.vec_env.base_vec_env import CloudpickleWrapper, VecEnv
from stable_baselines3.common.vec_env.patch_gym import _patch_env


class _FastActorCritic:
    """policy(obs[None]) -> (action, value, log_prob) and predict_values, for one
    observation, as bare torch ops on the policy's own parameters (so load_state_dict
    refreshes it): SB3's forward costs ~1 ms per call at batch 1, mostly overhead,
    about 30% of a worker's step. Same math as SB3's DiagGaussian: action = mean +
    std * N(0, 1), log_prob = the Normal's, summed over the action. None if the policy
    isn't the plain MLP + diagonal Gaussian shape (then the policy itself is used)."""

    @classmethod
    def build(cls, policy):
        import torch
        from stable_baselines3.common.distributions import DiagGaussianDistribution
        from stable_baselines3.common.torch_layers import FlattenExtractor
        if (policy.squash_output or policy.use_sde or not isinstance(policy.action_dist, DiagGaussianDistribution)
                or not isinstance(policy.pi_features_extractor, FlattenExtractor)
                or not isinstance(policy.vf_features_extractor, FlattenExtractor)):
            return None
        nets = []
        for seq in (policy.mlp_extractor.policy_net, policy.mlp_extractor.value_net):
            layers = []
            for layer in seq:
                if isinstance(layer, torch.nn.Linear):
                    layers.append((layer.weight, layer.bias))
                elif isinstance(layer, (torch.nn.ELU, torch.nn.Tanh, torch.nn.ReLU)):
                    layers.append((layer, None))
                else:
                    return None
            nets.append(layers)
        self = cls()
        self.pi, self.vf = nets
        self.action_net, self.value_net, self.log_std = policy.action_net, policy.value_net, policy.log_std
        return self

    @staticmethod
    def _mlp(x, layers):
        import torch.nn.functional as F
        for a, b in layers:
            x = a(x) if b is None else F.linear(x, a, b)
        return x

    def __call__(self, obs):
        import math
        import torch
        import torch.nn.functional as F
        mean = F.linear(self._mlp(obs, self.pi), self.action_net.weight, self.action_net.bias)
        value = F.linear(self._mlp(obs, self.vf), self.value_net.weight, self.value_net.bias)
        std = torch.ones_like(mean) * self.log_std.exp()
        action = torch.normal(mean, std)
        lp = -((action - mean) ** 2) / (2 * std ** 2) - std.log() - math.log(math.sqrt(2 * math.pi))
        return action, value, lp.sum(dim=-1)

    def mean(self, obs):
        """The deterministic action (before the action box's clip)."""
        import torch.nn.functional as F
        return F.linear(self._mlp(obs, self.pi), self.action_net.weight, self.action_net.bias)

    def act(self, obs, eps=None):
        """(action, log_prob) without the critic: the trainer values the whole rollout
        in one batch afterwards (in a busy worker the MLPs are memory-bound, ~5x their
        standalone cost, so the critic was half the policy's share of a step). `eps`: this
        step's standard normal noise (colored noise), else drawn here (white)."""
        import math
        import torch
        import torch.nn.functional as F
        mean = F.linear(self._mlp(obs, self.pi), self.action_net.weight, self.action_net.bias)
        std = torch.ones_like(mean) * self.log_std.exp()
        action = torch.normal(mean, std) if eps is None else mean + std * torch.as_tensor(eps)
        lp = -((action - mean) ** 2) / (2 * std ** 2) - std.log() - math.log(math.sqrt(2 * math.pi))
        return action, lp.sum(dim=-1)

    def predict_values(self, obs):
        import torch.nn.functional as F
        return F.linear(self._mlp(obs, self.vf), self.value_net.weight, self.value_net.bias)


def _play(env, obs, policy, n_steps, norm, low, high, noise=None, judge=None):
    """One worker's rollout: (arrays, last raw obs). `noise`: a colored_noise.ColoredNoise
    (the policy must be the fast one); `judge`: the worker's judge state (_judge_play)."""
    import torch
    mean, var, eps, clip = norm

    def normalize(o):
        if mean is None:
            return np.asarray(o, dtype=np.float32)
        return np.clip((o - mean) / np.sqrt(var + eps), -clip, clip).astype(np.float32)

    if noise is not None:
        def act(o):
            return policy.act(o, noise.next()[None])
    elif hasattr(policy, "act"):
        act = policy.act
    else:
        def act(o):
            a, _, lp = policy(o)
            return a, lp
    dim = obs.shape[0]
    n_act = low.shape[0]
    out = {
        "obs_n": np.empty((n_steps, dim), np.float32),       # what the policy saw (the buffer's obs)
        "new_raw": np.empty((n_steps, dim), np.float32),     # the raw obs each step returned (obs_rms)
        "actions": np.empty((n_steps, n_act), np.float32),
        "log_probs": np.empty(n_steps, np.float32),
        "rewards": np.empty(n_steps, np.float64),
        "dones": np.empty(n_steps, bool),
        "infos": [],
    }
    o_n = normalize(obs)
    busy = 0.0
    t_play = time.perf_counter()
    for t in range(n_steps):
        with torch.no_grad():
            a, lp = act(torch.from_numpy(o_n)[None])
        a = a.numpy()[0]
        t0 = time.perf_counter()
        new, r, term, trunc, info = env.step(np.clip(a, low, high))
        done = term or trunc
        info["TimeLimit.truncated"] = trunc and not term
        if done:
            info["terminal_observation"] = new
            new, _ = env.reset()
            if noise is not None:
                noise.reset()
        busy += time.perf_counter() - t0
        out["obs_n"][t] = o_n
        out["new_raw"][t] = new
        out["actions"][t] = a
        out["log_probs"][t] = float(lp[0])
        out["rewards"][t] = r
        out["dones"][t] = done
        out["infos"].append(info)
        o_n = normalize(new)
    if judge is not None:
        t0 = time.perf_counter()
        out["judge"] = _judge_play(judge, policy, normalize, low, high)
        busy += time.perf_counter() - t0
    out["busy"] = busy
    out["play"] = time.perf_counter() - t_play
    return out, new


def _judge_level(env):
    h = getattr(getattr(env, "unwrapped", env), "human", None)
    return None if h is None else float(h[0])


def _judge_play(judge, policy, normalize, low, high) -> list[dict]:
    """`judge["k"]` steps of the judge env with the policy's mean action; its finished episodes."""
    import torch
    from .difficulty import episode_success
    env, done_eps = judge["env"], []
    for _ in range(judge["k"]):
        with torch.no_grad():
            o = torch.from_numpy(normalize(judge["obs"]))[None]
            a = policy.mean(o) if hasattr(policy, "mean") else policy.get_distribution(o).mode()
        new, r, term, trunc, info = env.step(np.clip(a.numpy()[0], low, high))
        if term or trunc:
            st = info.get("stage") or judge.get("stage")
            if st is not None:
                done_eps.append({"stage": st, "ok": bool(episode_success(st, not (trunc and not term), trunc and not term, info)),
                                 "level": judge["level"]})
            new, _ = env.reset()
            judge["level"] = _judge_level(env)
        judge["obs"] = new
    return done_eps


def _worker(remote, parent_remote, env_fn_wrapper) -> None:
    """SB3's SubprocVecEnv worker, plus "policy" (install / update the policy copy)
    and "rollout" (play n steps)."""
    from stable_baselines3.common.env_util import is_wrapped

    parent_remote.close()
    env = _patch_env(env_fn_wrapper.var())
    obs = None
    policy = fast = noise = judge = None
    reset_info: dict[str, Any] | None = {}
    while True:
        try:
            cmd, data = remote.recv()
            if cmd == "step":
                observation, reward, terminated, truncated, info = env.step(data)
                done = terminated or truncated
                info["TimeLimit.truncated"] = truncated and not terminated
                if done:
                    info["terminal_observation"] = observation
                    observation, reset_info = env.reset()
                obs = observation
                remote.send((observation, reward, done, info, reset_info))
            elif cmd == "reset":
                maybe_options = {"options": data[1]} if data[1] else {}
                observation, reset_info = env.reset(seed=data[0], **maybe_options)
                obs = observation
                remote.send((observation, reset_info))
            elif cmd == "policy":
                import torch
                torch.set_num_threads(1)
                blob, state, seed, beta = data
                if blob is not None:
                    policy = CloudpickleWrapper.__new__(CloudpickleWrapper)
                    policy.__setstate__(blob)
                    policy = policy.var
                    policy.set_training_mode(False)
                    torch.manual_seed(seed)
                    fast = _FastActorCritic.build(policy)
                    if beta:
                        from .colored_noise import ColoredNoise
                        assert fast is not None, "colored noise needs the plain MLP policy (_FastActorCritic)"
                        noise = ColoredNoise(beta, policy.action_space.shape[0], seed)
                if state is not None:          # (numpy arrays: RolloutVecEnv.send_policy)
                    policy.load_state_dict({k: torch.as_tensor(v) for k, v in state.items()})
                remote.send(None)
            elif cmd == "rollout":
                n_steps, norm, low, high = data
                out, obs = _play(env, obs, fast or policy, n_steps, norm, low, high, noise, judge)
                remote.send(out)
            elif cmd == "render":
                remote.send(env.render())
            elif cmd == "close":
                env.close()
                remote.close()
                break
            elif cmd == "get_spaces":
                remote.send((env.observation_space, env.action_space))
            elif cmd == "judge":
                fn_blob, k = data
                fn = CloudpickleWrapper.__new__(CloudpickleWrapper)
                fn.__setstate__(fn_blob)
                jenv = _patch_env(fn.var())
                jobs, _ = jenv.reset()
                judge = {"env": jenv, "obs": jobs, "k": int(k), "level": _judge_level(jenv)}
                remote.send(None)
            elif cmd == "env_method" and data[0].startswith("judge:"):
                remote.send(None if judge is None else
                            judge["env"].get_wrapper_attr(data[0][6:])(*data[1], **data[2]))
            elif cmd == "env_method":
                method = env.get_wrapper_attr(data[0])
                remote.send(method(*data[1], **data[2]))
            elif cmd == "get_attr":
                remote.send(env.get_wrapper_attr(data))
            elif cmd == "has_attr":
                try:
                    env.get_wrapper_attr(data)
                    remote.send(True)
                except AttributeError:
                    remote.send(False)
            elif cmd == "set_attr":
                remote.send(setattr(env, data[0], data[1]))
            elif cmd == "is_wrapped":
                remote.send(is_wrapped(env, data))
            else:
                raise NotImplementedError(f"`{cmd}` is not implemented in the worker")
        except EOFError:
            break
        except KeyboardInterrupt:
            break


class RolloutVecEnv(SubprocVecEnv):
    """SubprocVecEnv (one env per process) whose workers can also play whole rollouts."""

    def __init__(self, env_fns, start_method: str | None = None):
        self.waiting = False
        self.closed = False
        n_envs = len(env_fns)
        if start_method is None:
            start_method = "forkserver" if "forkserver" in mp.get_all_start_methods() else "spawn"
        ctx = mp.get_context(start_method)
        self.remotes, self.work_remotes = zip(*[ctx.Pipe() for _ in range(n_envs)], strict=True)
        self.processes = []
        for work_remote, remote, env_fn in zip(self.work_remotes, self.remotes, env_fns, strict=True):
            process = ctx.Process(target=_worker, args=(work_remote, remote, CloudpickleWrapper(env_fn)), daemon=True)
            process.start()
            self.processes.append(process)
            work_remote.close()
        self.remotes[0].send(("get_spaces", None))
        observation_space, action_space = self.remotes[0].recv()
        VecEnv.__init__(self, n_envs, observation_space, action_space)
        self._policy_sent = False

    def send_policy(self, policy, seed: int, beta: float = 0.0):
        """Install (first call: the whole module) or refresh (its weights) every worker's copy.
        `beta`: the workers' colored exploration noise (sumo/colored_noise.py; 0 white), fixed
        at the first call."""
        import torch
        # numpy copies, not tensors: a torch tensor goes through the pipe by shared memory,
        # and a worker opening it raced the trainer (Windows fatal exception 0xc000070a in
        # torch rebuild_storage_filename, a worker dying at a policy refresh; 2026-11-22)
        state = {k: v.detach().cpu().numpy().copy() for k, v in policy.state_dict().items()}
        if not self._policy_sent:
            opt, policy.optimizer = getattr(policy, "optimizer", None), None     # (not Adam's state)
            try:
                import copy
                cpu = copy.deepcopy(policy).to("cpu")
            finally:
                policy.optimizer = opt
            blob = CloudpickleWrapper(cpu).__getstate__()
            seeds = np.random.SeedSequence(seed).generate_state(self.num_envs)
            for remote, s in zip(self.remotes, seeds):
                remote.send(("policy", (blob, None, int(s), float(beta))))
            self._policy_sent = True
        else:
            for remote in self.remotes:
                remote.send(("policy", (None, state, 0, 0.0)))
        for remote in self.remotes:
            remote.recv()
        del torch

    def set_judge(self, env_fns, k: int):
        """A judge env per worker (env_fns[i]), played `k` deterministic steps a rollout."""
        for remote, fn in zip(self.remotes, env_fns):
            remote.send(("judge", (CloudpickleWrapper(fn).__getstate__(), k)))
        for remote in self.remotes:
            remote.recv()

    def rollout(self, n_steps: int, norm, low, high) -> list[dict]:
        for remote in self.remotes:
            remote.send(("rollout", (n_steps, norm, low, high)))
        return [remote.recv() for remote in self.remotes]


def _chain(env):
    """(VecNormalize or None, VecMonitor or None, RolloutVecEnv) under `env`."""
    vn = mon = None
    e = env
    while True:
        if isinstance(e, VecNormalize):
            vn = e
        elif isinstance(e, VecMonitor):
            mon = e
        if isinstance(e, RolloutVecEnv):
            return vn, mon, e
        if not hasattr(e, "venv"):
            return vn, mon, None
        e = e.venv


class WorkerRollouts:
    """Mixin for an SB3 on-policy algorithm (put it first in the bases): rollouts played
    in the RolloutVecEnv's workers. Falls back to SB3's loop on any other VecEnv."""

    def collect_rollouts(self, env, callback, rollout_buffer, n_rollout_steps) -> bool:
        import torch as th
        vn, mon, base = _chain(env)
        if base is None or self.use_sde:
            return super().collect_rollouts(env, callback, rollout_buffer, n_rollout_steps)
        assert self._last_obs is not None, "No previous observation was provided"
        self.policy.set_training_mode(False)
        rollout_buffer.reset()
        callback.on_rollout_start()

        t_start = time.perf_counter()
        base.send_policy(self.policy, seed=int(self.seed or 0) * 1_000_003 + self.num_timesteps,
                         beta=float(getattr(self, "noise_beta", 0.0) or 0.0))
        if vn is not None and vn.norm_obs:
            norm = (vn.obs_rms.mean.copy(), vn.obs_rms.var.copy(), vn.epsilon, vn.clip_obs)
        else:
            norm = (None, None, 0.0, 0.0)
        low, high = self.action_space.low, self.action_space.high
        t_sent = time.perf_counter()
        res = base.rollout(n_rollout_steps, norm, low, high)
        t_played = time.perf_counter()
        n_envs = env.num_envs
        S = lambda k: np.stack([r[k] for r in res], axis=1)        # (steps, envs, ...)
        obs_n, new_raw, actions = S("obs_n"), S("new_raw"), S("actions")
        log_probs, rewards_raw, dones = S("log_probs"), S("rewards"), S("dones")
        with th.no_grad():      # the critic on the whole rollout at once (on the training device)
            flat = th.as_tensor(obs_n.reshape(-1, obs_n.shape[-1])).to(self.device)
            values = self.policy.predict_values(flat).cpu().reshape(n_rollout_steps, n_envs)
        self.judge_results = [e for r in res for e in r.get("judge", ())]
        self._worker_busy = [r["busy"] for r in res]
        self._worker_play = [r["play"] for r in res]
        cc = getattr(self, "cost_critic", None)     # behaviour costs' own critic (symmetric_ppo.py set_costs)
        if cc is not None:
            K = len(self.cost_names)
            costs = np.zeros((n_rollout_steps, n_envs, K), np.float32)   # info["cost_signal"]; 0 where none
            for i, r in enumerate(res):
                for t, info in enumerate(r["infos"]):
                    c = info.get("cost_signal")
                    if c is not None:
                        costs[t, i] = c
            c_values = self.cost_values(obs_n.reshape(-1, obs_n.shape[-1])).reshape(n_rollout_steps, n_envs, K)

        all_rewards, all_infos, cut = [], [], []      # cut: (t, env, normalized terminal obs)
        for t in range(n_rollout_steps):
            infos = [r["infos"][t] for r in res]
            d = dones[t]
            r_raw = rewards_raw[t]
            if mon is not None:       # VecMonitor: episode return / length on the info that ends one
                mon.episode_returns += r_raw
                mon.episode_lengths += 1
                for i in np.flatnonzero(d):
                    info = infos[i].copy()
                    info["episode"] = {"r": mon.episode_returns[i], "l": mon.episode_lengths[i],
                                       "t": round(time.time() - mon.t_start, 6)}
                    mon.episode_count += 1
                    mon.episode_returns[i] = 0
                    mon.episode_lengths[i] = 0
                    infos[i] = info
            if vn is not None:        # VecNormalize: stats, then this step's normalized reward
                if vn.training and vn.norm_obs:
                    vn.obs_rms.update(new_raw[t].astype(np.float32))
                if vn.training:
                    vn._update_reward(r_raw)
                rewards = vn.normalize_reward(r_raw)
                for i in np.flatnonzero(d):
                    if "terminal_observation" in infos[i]:
                        infos[i]["terminal_observation"] = vn.normalize_obs(infos[i]["terminal_observation"])
                vn.returns[d] = 0
            else:
                rewards = r_raw.astype(np.float32)
            new_obs = obs_n[t + 1] if t + 1 < n_rollout_steps else None
            self.num_timesteps += n_envs
            callback.update_locals({"infos": infos, "dones": d, "rewards": rewards, "new_obs": new_obs,
                                    "actions": actions[t], "n_steps": t})
            if not callback.on_step():
                return False
            self._update_info_buffer(infos, d)
            for i in np.flatnonzero(d):
                if infos[i].get("terminal_observation") is not None and infos[i].get("TimeLimit.truncated", False):
                    cut.append((t, i, infos[i]["terminal_observation"]))
            all_rewards.append(rewards)
        if cut:     # timeouts bootstrapped with the value of where they were cut off (as SB3)
            with th.no_grad():
                tv = self.policy.predict_values(
                    th.as_tensor(np.stack([np.asarray(c[2], np.float32) for c in cut])).to(self.device)).cpu().numpy()[:, 0]
            for (t, i, _), v in zip(cut, tv):
                all_rewards[t][i] += self.gamma * v
            if cc is not None:
                tc = self.cost_values(np.stack([np.asarray(c[2], np.float32) for c in cut]))
                for (t, i, _), v in zip(cut, tc):
                    costs[t, i] += self.gamma * v
        for t in range(n_rollout_steps):
            rollout_buffer.add(obs_n[t], actions[t], all_rewards[t], self._last_episode_starts,
                               values[t], th.as_tensor(log_probs[t]))
            self._last_episode_starts = dones[t]

        # the obs every env goes on from, normalized with the stats as they are now (as SB3's
        # loop would have it), and its value for the GAE bootstrap
        last_raw = new_raw[-1]
        self._last_obs = vn.normalize_obs(last_raw) if vn is not None else last_raw
        if vn is not None:
            vn.old_obs = last_raw
        with th.no_grad():
            last_values = self.policy.predict_values(th.as_tensor(self._last_obs, dtype=th.float32).to(self.device))
        rollout_buffer.compute_returns_and_advantage(last_values=last_values, dones=dones[-1])
        if cc is not None:          # the same GAE, per cost (RolloutBuffer.compute_returns_and_advantage)
            last_c = self.cost_values(np.asarray(self._last_obs, np.float32)[None] if np.ndim(self._last_obs) == 1
                                      else self._last_obs)
            starts = rollout_buffer.episode_starts                     # (steps, envs), not yet flattened
            adv = np.zeros_like(costs)
            gae = np.zeros((n_envs, K), np.float32)
            for t in reversed(range(n_rollout_steps)):
                if t == n_rollout_steps - 1:
                    nonterm, nxt = 1.0 - dones[-1].astype(np.float32), last_c
                else:
                    nonterm, nxt = 1.0 - starts[t + 1].astype(np.float32), c_values[t + 1]
                delta = costs[t] + self.gamma * nxt * nonterm[:, None] - c_values[t]
                gae = delta + self.gamma * self.gae_lambda * nonterm[:, None] * gae
                adv[t] = gae
            self._cost_adv, self._cost_ret = adv, adv + c_values
            self._cost_mean = costs.mean(axis=(0, 1))
        self._rollout_times = {"send_policy": t_sent - t_start, "play": t_played - t_sent,
                               "replay": time.perf_counter() - t_played}
        callback.update_locals({"infos": infos, "dones": dones[-1]})
        callback.on_rollout_end()
        return True


    def _excluded_save_params(self) -> list[str]:
        return super()._excluded_save_params() + ["_worker_busy", "_worker_play", "_rollout_times", "_cost_mean",
                                                  "judge_results", "noise_beta"]


def with_worker_rollouts(cls):
    return type(f"WorkerRollouts{cls.__name__}", (WorkerRollouts, cls), {})
