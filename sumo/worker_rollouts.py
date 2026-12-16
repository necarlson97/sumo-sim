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

A worker process can hold several envs (RolloutVecEnv `procs`, train.py --procs): it steps them
together, one batched actor call a step. The multi-expert actor at batch 1 is memory-bound (its ~6.5 MB
of weights read for every step: ~1 ms, ~21% of a worker's time on drills_advanced), and at batch 3-4
costs ~0.4 ms an env step; a process's mix of main and rehearsal envs also evens out the load. Env i
lives in process i % procs; every env index the trainer uses is as before.

What differs from SB3's loop: within one rollout the observations are normalized with
the stats from its start (SB3 updates them every step), and callbacks that change the
envs (dials, teachers, stage weights) take effect from the next rollout (they run in
the replay, after the workers have played it). Both are slow-moving. Action noise comes
from each worker's own torch generator (seeded per worker).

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
    """The actor's act(obs[None]) -> (action, log_prob) for one observation, as bare torch ops
    on the policy's own parameters (so load_state_dict refreshes it): SB3's forward costs ~1 ms
    per call at batch 1, mostly overhead, about 30% of a worker's step. Same math as SB3's
    DiagGaussian: action = mean + std * N(0, 1), log_prob = the Normal's, summed over the
    action. None if the policy isn't the plain MLP (or multi-expert) + diagonal Gaussian shape
    (then the policy itself is used). The critic isn't here: the trainer values the whole
    rollout in one batch afterwards."""

    @classmethod
    def build(cls, policy):
        import torch
        from stable_baselines3.common.distributions import DiagGaussianDistribution
        from stable_baselines3.common.torch_layers import FlattenExtractor
        if (policy.squash_output or policy.use_sde or not isinstance(policy.action_dist, DiagGaussianDistribution)
                or not isinstance(policy.pi_features_extractor, FlattenExtractor)
                or not isinstance(policy.vf_features_extractor, FlattenExtractor)):
            return None
        if hasattr(policy, "fast_mean"):         # the multi-expert actor (sumo/moe_policy.py): its own torch paths
            self = cls()
            self._mean_fn, self.log_std = policy.fast_mean, policy.log_std
            return self
        layers = []
        for layer in policy.mlp_extractor.policy_net:
            if isinstance(layer, torch.nn.Linear):
                layers.append((layer.weight, layer.bias))
            elif isinstance(layer, (torch.nn.ELU, torch.nn.Tanh, torch.nn.ReLU)):
                layers.append((layer, None))
            else:
                return None
        self = cls()
        self.pi = layers
        self.action_net, self.log_std = policy.action_net, policy.log_std
        return self

    _mean_fn = None

    def _mean(self, obs):
        import torch.nn.functional as F
        if self._mean_fn is not None:
            return self._mean_fn(obs)
        return F.linear(self._mlp(obs, self.pi), self.action_net.weight, self.action_net.bias)

    @staticmethod
    def _mlp(x, layers):
        import torch.nn.functional as F
        for a, b in layers:
            x = a(x) if b is None else F.linear(x, a, b)
        return x

    def mean(self, obs):
        """The deterministic action (before the action box's clip)."""
        return self._mean(obs)

    def act(self, obs):
        """(action, log_prob) without the critic: the trainer values the whole rollout
        in one batch afterwards (in a busy worker the MLPs are memory-bound, ~5x their
        standalone cost, so the critic was half the policy's share of a step)."""
        import math
        import torch
        mean = self._mean(obs)
        std = torch.ones_like(mean) * self.log_std.exp()
        action = torch.normal(mean, std)
        lp = -((action - mean) ** 2) / (2 * std ** 2) - std.log() - math.log(math.sqrt(2 * math.pi))
        return action, lp.sum(dim=-1)

def _play(envs, obs, policy, n_steps, norm, low, high):
    """One worker's rollout over its envs, stepped together with one batched actor call a step
    (the actor's weights read once for all of them): ([arrays per env], [last raw obs per env])."""
    import torch
    mean, var, eps, clip = norm

    def normalize(o):
        if mean is None:
            return np.asarray(o, dtype=np.float32)
        return np.clip((o - mean) / np.sqrt(var + eps), -clip, clip).astype(np.float32)

    if hasattr(policy, "act"):
        act = policy.act
    else:
        def act(o):
            a, _, lp = policy(o)
            return a, lp
    K = len(envs)
    dim = obs[0].shape[0]
    n_act = low.shape[0]
    outs = [{
        "obs_n": np.empty((n_steps, dim), np.float32),       # what the policy saw (the buffer's obs)
        "new_raw": np.empty((n_steps, dim), np.float32),     # the raw obs each step returned (obs_rms)
        "actions": np.empty((n_steps, n_act), np.float32),
        "log_probs": np.empty(n_steps, np.float32),
        "rewards": np.empty(n_steps, np.float64),
        "dones": np.empty(n_steps, bool),
        "infos": [],
    } for _ in range(K)]
    o_n = np.stack([normalize(o) for o in obs])
    last = list(obs)
    busy = [0.0] * K
    t_play = time.perf_counter()
    for t in range(n_steps):
        with torch.no_grad():
            a, lp = act(torch.from_numpy(o_n))
        a, lp = a.numpy(), lp.numpy()
        nxt = np.empty_like(o_n)
        for k, env in enumerate(envs):
            t0 = time.perf_counter()
            new, r, term, trunc, info = env.step(np.clip(a[k], low, high))
            done = term or trunc
            info["TimeLimit.truncated"] = trunc and not term
            if done:
                info["terminal_observation"] = new
                new, _ = env.reset()
            busy[k] += time.perf_counter() - t0
            out = outs[k]
            out["obs_n"][t] = o_n[k]
            out["new_raw"][t] = new
            out["actions"][t] = a[k]
            out["log_probs"][t] = float(lp[k])
            out["rewards"][t] = r
            out["dones"][t] = done
            out["infos"].append(info)
            last[k] = new
            nxt[k] = normalize(new)
        o_n = nxt
    play = time.perf_counter() - t_play
    for k, out in enumerate(outs):
        out["busy"], out["play"] = busy[k], play
    return outs, last


def _worker(remote, parent_remote, env_fns_wrapper) -> None:
    """SB3's SubprocVecEnv worker for a group of envs (commands name the envs by their slot in the
    group), plus "policy" (install / update the policy copy) and "rollout" (play n steps on every env)."""
    from stable_baselines3.common.env_util import is_wrapped

    from sumo.hang_watch import worker_guard

    parent_remote.close()
    # each command (and building the envs) running past hang_watch.WORKER_DUMP_S dumps this worker's stacks
    # to $SUMO_HANG_DIR (train.py's <run>/hang/); waiting for the next command is never timed
    guard = worker_guard()
    with guard:
        envs = [_patch_env(fn()) for fn in env_fns_wrapper.var]
    obs = [None] * len(envs)
    policy = fast = None
    while True:
        try:
            guard.idle()
            cmd, data = remote.recv()
            guard.busy()
            if cmd == "step":
                res = []
                for k, (env, action) in enumerate(zip(envs, data, strict=True)):
                    observation, reward, terminated, truncated, info = env.step(action)
                    done = terminated or truncated
                    info["TimeLimit.truncated"] = truncated and not terminated
                    reset_info = {}
                    if done:
                        info["terminal_observation"] = observation
                        observation, reset_info = env.reset()
                    obs[k] = observation
                    res.append((observation, reward, done, info, reset_info))
                remote.send(res)
            elif cmd == "reset":
                res = []
                for k, (env, (seed, options)) in enumerate(zip(envs, data, strict=True)):
                    maybe_options = {"options": options} if options else {}
                    observation, reset_info = env.reset(seed=seed, **maybe_options)
                    obs[k] = observation
                    res.append((observation, reset_info))
                remote.send(res)
            elif cmd == "policy":
                import torch
                torch.set_num_threads(1)
                blob, state, seed = data
                if blob is not None:
                    policy = CloudpickleWrapper.__new__(CloudpickleWrapper)
                    policy.__setstate__(blob)
                    policy = policy.var
                    policy.set_training_mode(False)
                    torch.manual_seed(seed)
                    fast = _FastActorCritic.build(policy)
                if state is not None:          # (numpy arrays: RolloutVecEnv.send_policy)
                    policy.load_state_dict({k: torch.as_tensor(v) for k, v in state.items()})
                remote.send(None)
            elif cmd == "rollout":
                n_steps, norm, low, high = data
                outs, obs = _play(envs, obs, fast or policy, n_steps, norm, low, high)
                remote.send(outs)
            elif cmd == "render":
                remote.send([env.render() for env in envs])
            elif cmd == "close":
                for env in envs:
                    env.close()
                remote.close()
                guard.close()
                break
            elif cmd == "get_spaces":
                remote.send((envs[0].observation_space, envs[0].action_space))
            elif cmd == "env_method":
                slots, name, args, kwargs = data
                remote.send([envs[k].get_wrapper_attr(name)(*args, **kwargs) for k in slots])
            elif cmd == "get_attr":
                slots, name = data
                remote.send([envs[k].get_wrapper_attr(name) for k in slots])
            elif cmd == "has_attr":
                try:
                    for env in envs:
                        env.get_wrapper_attr(data)
                    remote.send(True)
                except AttributeError:
                    remote.send(False)
            elif cmd == "set_attr":
                slots, name, value = data
                remote.send([setattr(envs[k], name, value) for k in slots])
            elif cmd == "is_wrapped":
                slots, cls = data
                remote.send([is_wrapped(envs[k], cls) for k in slots])
            else:
                raise NotImplementedError(f"`{cmd}` is not implemented in the worker")
        except EOFError:
            break
        except KeyboardInterrupt:
            break


class RolloutVecEnv(SubprocVecEnv):
    """SubprocVecEnv whose workers play whole rollouts, each worker process holding one or more envs
    (`procs`: how many processes; env i lives in process i % procs, so with several envs a process
    each one holds a mix of the list's main and rehearsal envs). Env indices are as SB3's everywhere."""

    def __init__(self, env_fns, start_method: str | None = None, procs: int | None = None):
        self.waiting = False
        self.closed = False
        n_envs = len(env_fns)
        procs = procs or n_envs
        if n_envs % procs:
            raise ValueError(f"{n_envs} envs don't split evenly over {procs} worker processes")
        self.groups = [list(range(p, n_envs, procs)) for p in range(procs)]
        self.where = {i: (p, k) for p, g in enumerate(self.groups) for k, i in enumerate(g)}
        if start_method is None:
            start_method = "forkserver" if "forkserver" in mp.get_all_start_methods() else "spawn"
        ctx = mp.get_context(start_method)
        self.remotes, self.work_remotes = zip(*[ctx.Pipe() for _ in range(procs)], strict=True)
        self.processes = []
        for work_remote, remote, g in zip(self.work_remotes, self.remotes, self.groups, strict=True):
            fns = CloudpickleWrapper([env_fns[i] for i in g])
            process = ctx.Process(target=_worker, args=(work_remote, remote, fns), daemon=True)
            process.start()
            self.processes.append(process)
            work_remote.close()
        self.remotes[0].send(("get_spaces", None))
        observation_space, action_space = self.remotes[0].recv()
        VecEnv.__init__(self, n_envs, observation_space, action_space)
        self._policy_sent = False

    def _gather(self, per_proc: list[list]) -> list:
        """Results per process (in group order) -> per env, in env order."""
        out = [None] * self.num_envs
        for g, res in zip(self.groups, per_proc, strict=True):
            for i, r in zip(g, res, strict=True):
                out[i] = r
        return out

    def _ask(self, cmd: str, indices, *args) -> list:
        """`cmd` on the envs `indices` (each process once, with its slots), results in `indices`' order."""
        indices = list(self._get_indices(indices))
        by: dict[int, list[int]] = {}
        for i in indices:
            p, k = self.where[i]
            by.setdefault(p, []).append(k)
        for p, slots in by.items():
            self.remotes[p].send((cmd, (slots, *args)))
        got = {p: dict(zip(slots, self.remotes[p].recv(), strict=True)) for p, slots in by.items()}
        return [got[self.where[i][0]][self.where[i][1]] for i in indices]

    def _get_target_remotes(self, indices) -> list[Any]:
        """The processes holding the envs `indices`, each once (SB3's base: one per env)."""
        ps = dict.fromkeys(self.where[i][0] for i in self._get_indices(indices))
        return [self.remotes[p] for p in ps]

    def step_async(self, actions: np.ndarray) -> None:
        for remote, g in zip(self.remotes, self.groups, strict=True):
            remote.send(("step", [actions[i] for i in g]))
        self.waiting = True

    def step_wait(self):
        results = self._gather([remote.recv() for remote in self.remotes])
        self.waiting = False
        obs, rews, dones, infos, self.reset_infos = zip(*results, strict=True)
        return np.stack(obs), np.stack(rews), np.stack(dones), infos

    def reset(self):
        for remote, g in zip(self.remotes, self.groups, strict=True):
            remote.send(("reset", [(self._seeds[i], self._options[i]) for i in g]))
        results = self._gather([remote.recv() for remote in self.remotes])
        obs, self.reset_infos = zip(*results, strict=True)
        self._reset_seeds()
        self._reset_options()
        return np.stack(obs)

    def get_images(self):
        for remote in self.remotes:
            remote.send(("render", None))
        return self._gather([remote.recv() for remote in self.remotes])

    def get_attr(self, attr_name: str, indices=None) -> list[Any]:
        return self._ask("get_attr", indices, attr_name)

    def set_attr(self, attr_name: str, value: Any, indices=None) -> None:
        self._ask("set_attr", indices, attr_name, value)

    def env_method(self, method_name: str, *method_args, indices=None, **method_kwargs) -> list[Any]:
        return self._ask("env_method", indices, method_name, method_args, method_kwargs)

    def env_is_wrapped(self, wrapper_class, indices=None) -> list[bool]:
        return self._ask("is_wrapped", indices, wrapper_class)

    def send_policy(self, policy, seed: int):
        """Install (first call: the whole module) or refresh (its weights) every worker's copy."""
        import torch
        # numpy copies, not tensors: a torch tensor goes through the pipe by shared memory,
        # and a worker opening it raced the trainer (Windows fatal exception 0xc000070a in
        # torch rebuild_storage_filename, a worker dying at a policy refresh; 2026-11-22)
        state = {k: v.detach().cpu().numpy().copy() for k, v in policy.state_dict().items()}
        if self._policy_sent and getattr(self, "_sent_id", None) != id(policy):
            self._policy_sent = False        # another module (sumo/distil.py's driver switch): install it whole
        self._sent_id = id(policy)
        if not self._policy_sent:
            for m in policy.modules():       # (the multi-expert gate's last weights: a graph, not copyable)
                if getattr(m, "last_weights", None) is not None:
                    m.last_weights = None
            opt, policy.optimizer = getattr(policy, "optimizer", None), None     # (not Adam's state)
            try:
                import copy
                cpu = copy.deepcopy(policy).to("cpu")
            finally:
                policy.optimizer = opt
            blob = CloudpickleWrapper(cpu).__getstate__()
            seeds = np.random.SeedSequence(seed).generate_state(len(self.remotes))
            for remote, s in zip(self.remotes, seeds):
                remote.send(("policy", (blob, None, int(s))))
            self._policy_sent = True
        else:
            for remote in self.remotes:
                remote.send(("policy", (None, state, 0)))
        for remote in self.remotes:
            remote.recv()
        del torch

    def rollout(self, n_steps: int, norm, low, high) -> list[dict]:
        """Every env's rollout, in env order."""
        for remote in self.remotes:
            remote.send(("rollout", (n_steps, norm, low, high)))
        return self._gather([remote.recv() for remote in self.remotes])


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
        # (sumo/distil.py: another policy may drive this rollout, reading inputs through its own normalizer)
        driver = getattr(self, "_driver_policy", None) or self.policy
        base.send_policy(driver, seed=int(self.seed or 0) * 1_000_003 + self.num_timesteps)
        if getattr(self, "_norm_override", None) is not None:
            norm = self._norm_override
        elif vn is not None and vn.norm_obs:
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

        all_rewards, cut = [], []      # cut: (t, env, normalized terminal obs)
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
        return super()._excluded_save_params() + ["_worker_busy", "_worker_play", "_rollout_times", "_cost_mean"]


def with_worker_rollouts(cls):
    return type(f"WorkerRollouts{cls.__name__}", (WorkerRollouts, cls), {})
