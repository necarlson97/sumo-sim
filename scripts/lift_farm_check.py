"""Does stalling ever pay more than winning? drills lift: "hold them part-lifted (pushing against the
brace) until time up" against "lift them and finish".

  .venv\\Scripts\\python.exe scripts\\lift_farm_check.py [--model Z] [--n 24] [--seed 7000] [--farm] [--out DIR]

The argument (the bound this checks), from any state s of a drills episode, gamma g:
  a win now pays    W = win_bonus + F / (1 - g)            (Drills.evaluate; F = Drills._full_pay)
                    and the shaping potentials close (env.step: shaping_end = -Phi(s))
  any continuation without a win pays at most
                    sum_k g^k r_k + g^n V(time up)  <=  F / (1 - g) + Phi_max - Phi(s)
                    if no step pays over F (potential steps aside) and the time-up bootstrap V is
                    itself such a continuation (the critic's value of a stall: its pay with no end)
  so W - (best stall) >= win_bonus - Phi_max  (Phi_max: the hand potential's top, 2 x hand_phi), > 0.
Two things can break it, and this checks both:
  1. a step paying over F: the slot's shaping over `shape_max` (lift: LIFT_BELT x 2 + LIFT_CARRY +
     LIFT_AIR [+ the form pay, if on]); checked from the constants and on every step of every episode
     (reward less the hand potential's step, terminal steps aside);
  2. win_bonus <= Phi_max.
Then on episodes (helped lift, the ladder's dials; --farm keeps the brace on all episode, the old farm):
each episode's discounted return from its start, a time-up's closed with the most a bootstrap can add
(F / (1 - g) + Phi_max) and with the stall's own rate (its last second's mean pay / (1 - g)), against
the wins'; and at every step of every non-win episode, W - (what it went on to earn + that bootstrap).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=None)
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--seed", type=int, default=7000)
    ap.add_argument("--farm", action="store_true", help="brace on all episode (the farm before 2026-12-08)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    from sumo.full_speed import lower_priority
    lower_priority()
    import torch
    torch.set_num_threads(1)
    import numpy as np
    from sumo import difficulty as difficulty_mod
    from sumo import roster, run_dirs, strategies as st
    from sumo.env import SumoEnv
    from sumo.opponent import FrozenPolicy
    import ladder
    from sumo.runs import parse_run

    stage, run = "drills_advanced", "median_drills_advanced"
    zp = os.path.abspath(args.model) if args.model else os.path.join(run_dirs.path(run), "latest.zip")
    wrestler, _ = parse_run(run)
    if wrestler:
        os.environ["SUMO_WRESTLER"] = wrestler
    ladder.WRESTLER = wrestler
    rung = ladder.BY_STAGE.get(stage, {})
    env = SumoEnv(stage, record=False, athletes=[roster.resolve_athlete(wrestler)] if wrestler else None)
    policy = FrozenPolicy(zp)
    env.set_body_difficulty(ladder.body_difficulty(rung))
    d = {k: v for k, v in ladder.dials(rung).items() if k != "body"}
    env.set_dials(difficulty_mod.dial_values(d, ladder.rung_difficulty(rung)))
    per = (difficulty_mod.load(ladder.run_dir(stage)) or {}).get("types")
    env.set_type_dials({t: dict(e.get("values", {})) for t, e in per.items()} if per else None)
    try:
        from sumo.train_info import _num_timesteps
        with open(os.path.join(os.path.dirname(zp), "rung_start.txt")) as f:
            env.set_progress(max(0, _num_timesteps(zp) - int(f.read().strip())))
    except (OSError, TypeError, ValueError):
        pass
    S = env.stage
    S.set_goal("lift")
    S.force_helped = True
    if args.farm:
        S.lift_brace_time = S.lift_brace_until = 1e9

    # the bound's constants
    g = float(S.gamma)
    S._low = False
    F = float(S._full_pay())
    W = float(S.win_bonus + F / (1.0 - g))
    phi_max = 2.0 * float(S.hand_phi)
    form_on = st.LIFT_FORM or os.environ.get("SUMO_LIFT_FORM") == "1"
    lift_top = 2 * st.LIFT_BELT + st.LIFT_CARRY + st.LIFT_AIR + (st.LIFT_SINK + st.LIFT_LEGS if form_on else 0.0)
    print(f"{os.path.relpath(zp, ROOT)}  gamma {g}  F {F:.3f}  W {W:.1f}  win_bonus {S.win_bonus}  "
          f"Phi_max {phi_max}  lift shaping top {lift_top:.2f} vs shape_max {S.shape_max}"
          f"{'  (brace all episode: --farm)' if args.farm else ''}", flush=True)
    ok_const = lift_top <= S.shape_max + 1e-9 and S.win_bonus > phi_max
    print(f"constants: lift shaping {'<=' if lift_top <= S.shape_max + 1e-9 else '>'} shape_max, "
          f"win_bonus {'>' if S.win_bonus > phi_max else '<='} Phi_max  ->  "
          f"{'OK' if ok_const else 'BROKEN'}", flush=True)

    rows, step_max, margin_min = [], -1e9, 1e9
    boot_max = F / (1.0 - g) + phi_max
    for i in range(args.n):
        seed = args.seed + i
        obs, _ = env.reset(seed=seed)
        S._helped = True
        rs, bound = [], []
        while True:
            obs, r, term, trunc, info = env.step(env.drive(0, policy, obs))
            terms = dict(getattr(S, "terms", {}) or {})
            rs.append(float(r))
            if not term:
                bound.append(float(r) - float(terms.get("hand_reach", 0.0)))
            if term or trunc:
                break
        win = bool(info.get("win"))
        end = info.get("kimarite") or ("A_lost" if info.get("loss") else ("time" if trunc else "ended"))
        rs = np.asarray(rs)
        disc = g ** np.arange(len(rs))
        ret = float(rs @ disc)
        step_max = max(step_max, max(bound) if bound else -1e9)
        row = dict(seed=seed, end=end, win=win, t=round(env.t, 2), ret=round(ret, 1),
                   step_max=round(max(bound) if bound else float("nan"), 3),
                   share_peak=info.get("lift_share_peak"), lean=info.get("lift_lean"))
        if trunc and not term:
            last = float(np.mean(rs[-int(round(1.0 / env.dt)):]))
            gn = g ** len(rs)
            row["ret_boot_own"] = round(ret + gn * last / (1.0 - g), 1)
            row["ret_boot_max"] = round(ret + gn * boot_max, 1)
            # at every step k: W against what it went on to earn from k (discounted to k) + the worst bootstrap
            tail = np.zeros(len(rs) + 1)
            for k in range(len(rs) - 1, -1, -1):
                tail[k] = rs[k] + g * tail[k + 1]
            n_left = len(rs) - np.arange(len(rs))
            stall = tail[:len(rs)] + g ** n_left * boot_max
            row["margin_min"] = round(float(np.min(W - stall)), 1)
            margin_min = min(margin_min, row["margin_min"])
        rows.append(row)
        extra = (f"  +boot own {row['ret_boot_own']:7.1f}  +boot max {row['ret_boot_max']:7.1f}  "
                 f"min margin {row['margin_min']:6.1f}") if "margin_min" in row else ""
        print(f"seed {seed}  {end:>11s}  t {row['t']:5.2f}  return {ret:7.1f}  step max {row['step_max']:6.3f}  "
              f"share pk {row['share_peak']}{extra}", flush=True)

    wins = [r["ret"] for r in rows if r["win"]]
    stalls = [r for r in rows if "ret_boot_own" in r]
    print(f"\nsteps: most any non-terminal step paid (less the hand potential) {step_max:.3f} vs F {F:.3f}  ->  "
          f"{'OK' if step_max <= F + 1e-9 else 'BROKEN'}")
    if wins:
        print(f"wins {len(wins)}: return min {min(wins):.1f} mean {np.mean(wins):.1f}")
    if stalls:
        own = [r["ret_boot_own"] for r in stalls]
        mx = [r["ret_boot_max"] for r in stalls]
        print(f"time-ups {len(stalls)}: return + own bootstrap max {max(own):.1f} mean {np.mean(own):.1f}; "
              f"+ worst bootstrap max {max(mx):.1f}")
        print(f"from every state of every time-up: W - (its continuation + worst bootstrap) >= {margin_min:.1f}  ->  "
              f"{'OK' if margin_min > 0 else 'BROKEN'}")
    if wins and stalls:
        print(f"weakest win {min(wins):.1f} vs best time-up {max(r['ret_boot_own'] for r in stalls):.1f} (own rate), "
              f"{max(r['ret_boot_max'] for r in stalls):.1f} (worst bootstrap)")
    others = [r for r in rows if not r["win"] and "ret_boot_own" not in r]
    if others:
        print(f"other endings {len(others)} (falls, off-slot finishes): return max {max(r['ret'] for r in others):.1f}")
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "lift_farm_check.json"), "w") as f:
            json.dump({"F": F, "W": W, "phi_max": phi_max, "gamma": g, "rows": rows}, f, indent=1)
    broken = not ok_const or step_max > F + 1e-9 or (stalls and margin_min <= 0)
    sys.exit(1 if broken else 0)


if __name__ == "__main__":
    main()
