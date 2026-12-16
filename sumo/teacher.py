"""The teacher: leans a rung's training toward the episode types it is behind on
(docs/glossary.md "Teacher"), within limits, so the rest don't slide back.

A stage with several episode types (Stage.episode_types: crouch_walk's modes,
harder_perturbed's shikiri starts and modes) draws them at nominal shares. The
teacher watches the rung's own training episodes and, every `EVERY` of them,
sets new shares (Stage.set_type_weights) on the workers training the rung's
stage (rehearsal workers are left alone):

  gap_t    = (nominal-weighted mean success over the types) - success_t (< 0: a cut)
  target_t = nominal_t x max(0, 1 + GAIN x gap_t), renormalized, each kept within
             [FLOOR, CAP] x nominal_t
  shares  <- shares moved EASE of the way to the target

success_t is what the ladder's latest eval of the rung's policy (its pundit eval: unhelped,
every dial at its top) measured for the type, `JUDGED_FILE` in the run, written by
ladder.py after each eval and read at each chunk's start (`judged`); a type the eval
didn't measure (or no eval yet) falls back to an EMA over ~FAST of the type's training
episodes. Since 2026-12-14: training's own success is helped and at the rung's difficulty,
so it saw strike / lift ~0.15 under the mean (a 1.3x boost) while the gate had them 0 of 25
against push's 24, and push and own kept ~0.86 of their nominal shares.
A type that is failing in training and not getting anywhere (training's fast EMA under
HOPELESS and less than PROGRESS over the slow one, ~SLOW episodes) gets no boost: more
of a task with no gradient yet only takes samples from the others (Teacher-Student
Curriculum Learning, Matiisen et al. 2017; ALP-GMM, Portelas et al. 2019: sample by
learning progress, not by failure).

Only training's sampling changes. The difficulty adapts on nominal-weighted
success (difficulty.Adapter), and the gate and pundit score judge every type at
its nominal share, so a type sampled more doesn't move either by itself.
State (shares, EMAs, history: [step, shares, {type: fast success}]) persists across
chunks in runs/<run>/teacher.json.

The body teacher is a second Teacher, on body-randomized rungs: its "types" are
body regions (roster.body_region: the size plane split by the nearest eval body),
at their nominal shares of the size draws (roster.region_shares: even since roster.REGION_EVEN), and its shares
pick the region of each training episode's wrestler A (SumoEnv.set_body_weights),
within the same limits. The gate still judges every eval body alike. Its gaps, like the
type teacher's, go by the latest eval: JUDGED_FILE's "bodies" (each eval body's success, the
regions being named after them; since 2026-12-16, before which it went by training's helped
EMA, which hid how far the gate's failing bodies were behind). State in
runs/<run>/body_teacher.json (BODY_FILE).
"""
from __future__ import annotations

import json
import os

from . import run_dirs

STATE_FILE = "teacher.json"
JUDGED_FILE = "pundit_eval.json"   # {"types": {type: success}, "bodies": {body: success}, ...}: the ladder's latest eval (ladder.note_judged)
BODY_FILE = "body_teacher.json"
FLOOR = 0.5         # x nominal: no type's share falls under half its nominal one
CAP = 2.0           # x nominal: and none rises over twice it (harder_perturbed's shikiri: 0.25 -> 0.5)
GAIN = 2.0          # boost per unit of success gap (a gap of 0.5 reaches the cap)
# The EMAs are plain means of the episodes so far until there are n of them (step 1/min(k, n)),
# so they don't start at the first episode's outcome: with SLOW = 250, that one outcome still
# held ~80% of the slow EMA after 50 episodes, which made the rehearsal teacher's high-water
# marks (taken from then on) mostly a coin flip (2026-11-21: recover's 0.90 and drills_simple's
# 0.92 against ~0.4 / ~0.6, boosting them all run; harder_perturbed's and stand_perturbed's too
# low to ever count as slipping). States saved before the fix (no "ema" key) have their
# high-water marks restarted from the slow EMA.
EMA_VERSION = 2
FAST = 50           # episodes (of that type) the fast success EMA averages over
SLOW = 250          # and the slow one (fast - slow: the type's learning progress)
HOPELESS = 0.05     # success under this with no progress: no boost
PROGRESS = 0.02     # "progress": the fast EMA this far over the slow one (not just noise)
EVERY = 100         # rung-stage training episodes between updates
EASE = 0.5          # each update moves the shares this far toward the target
HISTORY_MAX = 1000  # shares kept for the viewer's episode-mix chart (sumo/train_info.py)


def _clip_shares(nominal: dict, raw: dict) -> dict:
    """nominal x raw, normalized, each within [FLOOR, CAP] x nominal (renormalizing
    the rest after each clip)."""
    s = {t: nominal[t] * raw[t] for t in nominal}
    for _ in range(50):
        tot = sum(s.values())
        s = {t: v / tot for t, v in s.items()}
        c = {t: min(max(v, FLOOR * nominal[t]), CAP * nominal[t]) for t, v in s.items()}
        if all(abs(c[t] - s[t]) < 1e-9 for t in s):
            break
        s = c
    tot = sum(s.values())
    return {t: v / tot for t, v in s.items()}


class Teacher:
    """Episode-type shares from training success (module docstring)."""

    def __init__(self, nominal: dict[str, float], state: dict | None = None,
                 judged: dict[str, float] | None = None):
        tot = sum(nominal.values())
        self.nominal = {t: w / tot for t, w in nominal.items()}
        st = state if state and set(state.get("nominal", {})) == set(self.nominal) else {}
        old = st.get("nominal", {})
        # nominal shares changed (e.g. roster.REGION_EVEN): the saved shares were leaning off
        # the old ones, so start again from the new (the success EMAs still hold)
        moved = any(abs(float(old.get(t, 0.0)) - w) > 0.02 for t, w in self.nominal.items()) if old else False
        self.fast: dict[str, float | None] = {t: st.get("fast", {}).get(t) for t in self.nominal}
        self.slow: dict[str, float | None] = {t: st.get("slow", {}).get(t) for t in self.nominal}
        # episodes seen per type (older states: as many as the slow EMA's window, so warmed)
        self.count = {t: int(st.get("count", {}).get(t, SLOW if self.slow[t] is not None else 0))
                      for t in self.nominal}
        self.weights = dict(self.nominal if moved else (st.get("weights") or self.nominal))
        self.history: list = list(st.get("history", []))
        self.n = 0
        # the latest eval's success per type (module docstring), in place of the fast EMA for the gaps
        self.judged = {t: float(v) for t, v in (judged or {}).items() if t in self.nominal and v is not None}

    def add(self, kind: str | None, ok: bool) -> bool:
        """One finished rung-stage episode. True when it is time to update()."""
        if kind not in self.nominal:
            return False
        x = float(ok)
        self.count[kind] += 1
        for ema, n in ((self.fast, FAST), (self.slow, SLOW)):
            ema[kind] = x if ema[kind] is None else ema[kind] + (x - ema[kind]) / min(self.count[kind], n)
        self.n += 1
        return self.n % EVERY == 0

    def progress(self, kind: str) -> float:
        f, s = self.fast[kind], self.slow[kind]
        return 0.0 if f is None or s is None else f - s

    def success(self, kind: str) -> float | None:
        """The type's success the gaps go by: the latest eval's, else training's fast EMA."""
        return self.judged.get(kind, self.fast[kind])

    def learnable(self, kind: str) -> bool:
        """Known and not hopeless. Hopeless by training's own episodes: a type the eval fails but
        training still wins some of, helped, has a gradient."""
        f = self.fast[kind]
        return self.success(kind) is not None and (f is None or f >= HOPELESS or self.progress(kind) > PROGRESS)

    def mean_success(self) -> float | None:
        """Nominal-weighted over the learnable types (a hopeless one left out, so it cuts no other)."""
        known = [t for t in self.nominal if self.learnable(t)]
        if not known:
            return None
        return sum(self.nominal[t] * self.success(t) for t in known) / sum(self.nominal[t] for t in known)

    def target(self) -> dict[str, float]:
        mean = self.mean_success()
        if mean is None:
            return dict(self.nominal)
        raw = {}
        for t in self.nominal:
            s, learnable = self.success(t), self.learnable(t)
            # (both ways since 2026-12-14: a type over the mean is cut as one under it is boosted,
            # down to FLOOR; before, only renormalizing took anything from it)
            raw[t] = max(0.0, 1.0 + GAIN * (mean - s)) if learnable else 1.0
        return _clip_shares(self.nominal, raw)

    def update(self, step: int | None = None) -> dict[str, float]:
        tgt = self.target()
        w = {t: (1 - EASE) * self.weights.get(t, self.nominal[t]) + EASE * tgt[t] for t in self.nominal}
        tot = sum(w.values())
        self.weights = {t: round(v / tot, 4) for t, v in w.items()}
        if step is not None:
            # with each type's success (the fast EMA) then, for the viewer's episode mix
            self.history.append([int(step), self.weights,
                                 {t: round(v, 3) for t, v in self.fast.items() if v is not None}])
            if len(self.history) > HISTORY_MAX:     # thin the older half, so it still spans the run
                half = len(self.history) // 2
                self.history[:half] = self.history[:half:2]
        return self.weights

    def state(self) -> dict:
        r = lambda d: {t: (None if v is None else round(v, 4)) for t, v in d.items()}  # noqa: E731
        return {"nominal": r(self.nominal), "weights": self.weights, "fast": r(self.fast), "count": self.count,
                "slow": r(self.slow), "judged": r(self.judged), "history": self.history}


def load(run_dir: str, name: str = STATE_FILE) -> dict | None:
    p = os.path.join(run_dir, name)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def load_judged(run_dir: str, key: str = "types") -> dict[str, float] | None:
    """The latest eval's success per episode type (`key` "types") or per eval body ("bodies",
    the body teacher's regions) from JUDGED_FILE, or None."""
    st = load(run_dir, JUDGED_FILE)
    return (st or {}).get(key) or None


def save(run_dir: str, state: dict, name: str = STATE_FILE):
    p = os.path.join(run_dir, name)
    with open(p + ".tmp", "w") as f:
        json.dump(state, f, indent=1)
    run_dirs.replace(p + ".tmp", p)


# ---------------------------------------------------------------------- rehearsal
REHEARSE_FILE = "rehearse_teacher.json"
REHEARSE_LEAN_FILE = "rehearse_lean.json"   # {stage: factor on its nominal share}, read at each chunk start
SLIP_GAIN = 4.0     # boost per unit of (slip + |progress|): a 0.25 slip doubles a stage's share
SLIP_CAP = 3.0      # x nominal
SLIP_FLOOR = 0.5    # x nominal
SLIP_WARMUP = SLOW // 2   # episodes of a stage before its high-water mark counts (its mean by then: +-0.04)


class SlipTeacher:
    """Shares of the rehearsed stages on the rehearsal workers (SumoEnv.set_stage_weights),
    leaning toward the ones slipping (Teacher-Student Curriculum Learning, Matiisen et al.
    2017: sample a task by the absolute value of its learning progress, so one being
    forgotten, progress < 0, is revisited). Per stage, from its rehearsal episodes'
    success: a fast and a slow EMA (FAST, SLOW episodes), progress = fast - slow, and the
    slow EMA's high-water mark (after SLIP_WARMUP episodes); slip = high water - fast.

      target_s = nominal_s x (1 + SLIP_GAIN x (slip_s + |progress_s|)), within
                 [SLIP_FLOOR, SLIP_CAP] x nominal_s;  shares <- EASE of the way there

    Nominal shares are even, unless `lean` ({stage: factor}, the run's REHEARSE_LEAN_FILE) scales
    some (renormalized; the floor and cap scale with them). State in runs/<run>/rehearse_teacher.json (REHEARSE_FILE),
    kept across chunks; a stage new to the list starts fresh.

    `remembered` ({stage: success}, ladder.py's forgotten rungs: their own policy's gate
    success) sets a floor under a stage's high-water mark, so one forgotten before the
    run began slips from that level, not from its first scores (kept in the state)."""

    def __init__(self, stages: list[str], state: dict | None = None, remembered: dict | None = None,
                 lean: dict | None = None):
        k = {s: max(float((lean or {}).get(s, 1.0)), 0.0) for s in stages}
        self.nominal = {s: k[s] / sum(k.values()) for s in stages}
        self.remembered = {s: float(v) for s, v in (remembered or {}).items() if s in self.nominal}
        st = state or {}
        g = lambda k: st.get(k, {})   # noqa: E731
        self.fast = {s: g("fast").get(s) for s in stages}
        self.slow = {s: g("slow").get(s) for s in stages}
        self.high = {s: g("high").get(s) for s in stages}
        self.count = {s: int(g("count").get(s, 0)) for s in stages}
        if st and st.get("ema") != EMA_VERSION:      # high-water marks from the biased EMAs: restart
            self.high = {s: self.slow[s] if self.count[s] >= SLIP_WARMUP else None for s in stages}
        old = g("weights")
        self.weights = _clip_shares(self.nominal, {s: (old.get(s, self.nominal[s]) / self.nominal[s])
                                                   for s in stages}) if old else dict(self.nominal)
        self.history: list = list(st.get("history", []))
        self.n = 0

    def add(self, stage: str, ok: bool) -> bool:
        """One finished rehearsal episode. True when it is time to update()."""
        if stage not in self.nominal:
            return False
        x = float(ok)
        self.count[stage] += 1
        for ema, n in ((self.fast, FAST), (self.slow, SLOW)):
            ema[stage] = x if ema[stage] is None else ema[stage] + (x - ema[stage]) / min(self.count[stage], n)
        if self.count[stage] >= SLIP_WARMUP:
            h = self.high[stage]
            self.high[stage] = self.slow[stage] if h is None else max(h, self.slow[stage])
        self.n += 1
        return self.n % EVERY == 0

    def slip(self, s: str) -> float:
        h, f = self.high[s], self.fast[s]
        if s in self.remembered:
            h = max(h or 0.0, self.remembered[s])
        return 0.0 if h is None or f is None else max(0.0, h - f)

    def progress(self, s: str) -> float:
        f, sl = self.fast[s], self.slow[s]
        return 0.0 if f is None or sl is None else f - sl

    def update(self, step: int | None = None) -> dict[str, float]:
        raw = {s: 1.0 + SLIP_GAIN * (self.slip(s) + abs(self.progress(s))) for s in self.nominal}
        s = {t: self.nominal[t] * raw[t] for t in raw}
        for _ in range(50):          # normalize, clip to [FLOOR, CAP] x nominal, repeat
            tot = sum(s.values())
            s = {t: v / tot for t, v in s.items()}
            c = {t: min(max(v, SLIP_FLOOR * self.nominal[t]), SLIP_CAP * self.nominal[t]) for t, v in s.items()}
            if all(abs(c[t] - s[t]) < 1e-9 for t in s):
                break
            s = c
        tot = sum(s.values())
        w = {t: (1 - EASE) * self.weights.get(t, self.nominal[t]) + EASE * s[t] / tot for t in self.nominal}
        tot = sum(w.values())
        self.weights = {t: round(v / tot, 4) for t, v in w.items()}
        if step is not None:
            self.history.append([int(step), self.weights,
                                 {t: round(v, 3) for t, v in self.fast.items() if v is not None}])
            if len(self.history) > HISTORY_MAX:
                half = len(self.history) // 2
                self.history[:half] = self.history[:half:2]
        return self.weights

    def state(self) -> dict:
        r = lambda d: {t: (None if v is None else round(v, 4)) for t, v in d.items()}  # noqa: E731
        return {"weights": self.weights, "fast": r(self.fast), "slow": r(self.slow), "high": r(self.high),
                "count": self.count, "history": self.history, "remembered": self.remembered, "ema": EMA_VERSION}
