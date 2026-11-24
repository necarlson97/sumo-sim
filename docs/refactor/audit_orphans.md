# sumo-sim orphan / remnant audit (read-only)

Date: 2026-11-24. Nothing in the repo was edited.

**WARNING: the working tree changed during the audit.** `git status` shows `sumo/env.py`, `sumo/gait.py`, `sumo/stages.py`, `sumo/wrestler.py` and `scripts/ladder.py` modified, plus a new `sumo/gate.py`. Someone was already refactoring:
- gait.py has already lost sprint, run guide and march. It now has `c_top`, `v_ext`, `stride_*`, `v_jog` and `*_jog`.
- `env._pad_action` now truncates to N_ACTIONS.

Line numbers are approximate (HEAD or the working copy as read). Re-grep the symbol before editing. The tree is inconsistent right now: wrestler.py:466 still feeds `[march_cmd, sprint_cmd]` to the gait, and env/stages still call `sprint_for`, `sprint_action`, `walk_run_speed` and `.march_apart`.

Legend: **R** = remove, **K** = keep, **C** = make a constant / drop the switch and keep the behaviour, **M** = merge, **N** = rename.

---------------------------------------------------------------------
## 1. Observation and action layout
---------------------------------------------------------------------

### 1a. Actions (`sumo/wrestler.py:43-61`)

| const | idx | used by | rec | reason |
|---|---|---|---|---|
| A_TARGETS 0-14, A_EFFORT 15-19, A_GRIP 20-21, A_TWIST 22, A_GAZE 23-24, A_FOOT 25-30, A_PELVIS 31 | 0-31 | everything; observed back as "last_action" (env.observe `w.action[:A_GAIT.start]`) | K | core |
| A_GAIT 32-34 | 32-34 | gait cmd; observed (self block tail) | K | core |
| A_HEIGHT 35 | 35 | gait height; NOT observed as last action | K | used by crouch / harder / recover / drills |
| **A_MARCH 36** | 36 | see 1c | **R** | decided |
| **A_SPRINT 37** | 37 | Run, sprint_seed, mirror, walk_lab, mocap_lab, body_stamina.gd | **R** | decided |
| N_ACTIONS 38 | | becomes **36** | | |
| N_ACTIONS_PRE_GAIT / PRE_HEIGHT / PRE_MARCH / PRE_SPRINT (:44-47) | | referenced nowhere except comments | **R** | dead constants |

**Good news on the shrink.** 36 and 37 are the last two dims, and neither is fed back into the observation:
- The self block holds only `action[:32]` and `action[32:35]`.
- So removing them needs **no obs-column change**. Slice `action_net.weight[:36]`, `.bias[:36]` and `log_std[:36]`. Every index 0-35 stays put, and so do Godot's hard-coded indices (`body_stamina.gd` A_GAIT 32, A_HEIGHT 35, IMI_ARROWS 32-34).

**Caveat:** `train.load_init` (train.py ~360-402) only widens. Its branches `wide[:a_old] = w` and `torch.cat([log_std, new])` fail when a_old (38) > N_ACTIONS (36). It needs a truncate branch, or a one-shot conversion script.
- Also hit by the 38→36 shrink: `opponent.FrozenPolicy` (env._pad_action now truncates, OK), anchor_teacher.zip, the self-distillation teacher, `sprint_seed.npz` (goes), and `imitate` masks (N_ACTIONS-long, built fresh, OK).
- The replay "train" "imitate" arrays are length 38 in old replays. `body_stamina.gd` `_imitation()` derives `dims` from IMI_GROUPS' max index, so it adapts once "sprint": [37] is dropped.

### 1b. Observation blocks (`sumo/env.py:30-178`)

Today: `v13_beat` = self 198 | gait 6 | opp 37 | cmd 12 | clock 2 | time_left 1 | body | hand 2 | trait | height 2 | foot 10 | touch | strat 8 | late | beat 2 | priv.

| block / dims | filled by | always 0 on ladder? | rec |
|---|---|---|---|
| self (198) | observe | no. It includes last_action[:32], ring-centre xy, edge distance | K |
| gait (6) | `w.action[A_GAIT]` + phase sin/cos + `engaged` | no | K. `engaged` changes meaning once march goes (it becomes |cmd|/lift_full only). Rename only if the gait's term changes. |
| opp (37) | bout / opponent stages | zero on solo stages by design | K |
| cmd.vel (C_VEL 0-1) | locomotion, goto hints | no | K |
| cmd.goal (C_GOAL 2-4) | goto_facing; goto_opponent's hand-hold spot (stages ~2546) | no | K |
| cmd.face (C_FACE 5-7) | goto_*, drills pull (~3526/3532) | no | K |
| **cmd.gaze (C_GAZE 8-11)** | **only `GotoGaze`** (`stages.py:~2202-2240`, `cmd_world["gaze"]`), which is **not on the ladder** ("kept for older runs", stages.py:23) | **YES, always zero** | **R**, with GotoGaze. Drop 4 obs columns, `mirror._cmd_map` "cmd.gaze" and the `C_GAZE` slice. Needs a new layout and a first-layer column slice. Only worth doing in the same retrain/shrink. |
| clock (C_CLOCK 12-13) | Locomotion, GotoOpponent, Drills command_obs | no | K |
| time_left (1) | every stage | no | K |
| body / hand / trait / late | per-wrestler mods | zero for the untagged median, not under body DR | K |
| height (2) | CrouchWalk / Harder / Recover / goto_opponent / Drills | no | K |
| foot (10), touch | observe | no | K |
| strat (8) | Drills / Sumo | no; slots 7-8 are ("offensive_legs", leg slots) in progress | K |
| beat (2) | Drills strike only | no (strike) | K |
| priv (PUSH_PRIV 8 + hidden errors) | Pushes; `_hidden_errors` from `roster.random_athlete`'s `shown` | no | K |
| retired: `box` 17, `cmd_box` 3, `cmd_fight` 1 in OBS_BLOCKS | none | n/a | R once no old-layout zip is loaded (below) |

**Old layouts** (`OBS_LAYOUTS` v0 … v12_no_box, `UNTAGGED_LAYOUTS`, `_BY_DIM`, `layout_of` by size, `saved_layout`):
- Most ladder bests are still old layouts. Checked by unpickling `*_vecnormalize.pkl`:
  - `obs_layout` None (untagged): median_stand, shikiri_rise, stand_perturbed, walk_forward/backward, strafe, crouch_walk, harder_perturbed.
  - v12_no_box: drills_simple, goto_facing, goto_opponent, recover.
  - v13_beat: only median_run and the drills_advanced latest.
- These are found as opponents and rehearsal B policies (`stages.find_policy`; drills' B = stand_perturbed's best).
- **R only after the retrain replaces them all.** Otherwise keep the machinery: it is consistent and tested (`scripts/check_layouts.py`).

**FROZEN_OBS / encode_vel / VEL_LINEAR** (env.py:49-64, 270-272, observe ~1331); `sumo/frozen_rms.py`; train.py:35-36, ~778 `freeze_obs_stats`:
- These exist so that run speeds past 1 m/s don't rescale the walks' cmd.vel normalisation. Only the run rung asked past 1 m/s.
- **R with the run**, unless the working copy's new forward command up to `c_top` (~4 m/s, `v_jog`) will be asked through C_VEL past 1 m/s. In that case **K** and rename (it is no longer sprint-specific).
- frozen_rms is pickled in median_run / median_run_v1 / snap_run_* / ab_body* pkls, which are run-rung archives only.

`SELF_DIM_PRE_GAIT` (env.py:36) is used as the "self" block size. **N** → `SELF_DIM` (with the current `SELF_DIM` becoming `SELF_DIM + GAIT_OBS`) when old layouts go.

### 1c. Where "march" lives (`grep -i march`: 129 hits; canon_time "March" and tegata "marching" are unrelated)

What it does:
- Action 36, `max(0, ·)` after the gait dead zone, slewed at `cmd_rate` (gait.py ~511).
- It sets how far the gait generator is engaged: `engaged = apart*march + (1-apart)*max(|cmd|/lift_full, march)` (gait.py ~559-568).
- `march_apart` = 1 means only the march marches.
- **Every ladder policy has `march_apart` = 0.0 or absent** (checked in all vecnormalize pkls). In practice the march is therefore a second way to switch the gait on. Policies learned to keep it ≤0 (step_apart v6 NOTE, ladder.log 1692: "authority 0.0").
- It was born as `A_STEP` (SUMO_STEP A/B, ladder.log 1660) and renamed march on 2026-11-22.

Places it lives:
- **wrestler.py**: `A_MARCH` :59, docstring; `march_cmd` :385, :443, :459, :466 (appended to the gait input).
- **gait.py**: `march_apart` field ~403, `self.march` ~412, step() ~494-512, 559-568 (working copy may already have dropped these).
- **env.py**: `march_apart` list :333, `march_apart_dial` :342, `set_dials` 398-409 (with the `"step_apart"` alias :404), `drive()` 751-760, step 777, 787-793, reset 946-949.
- **stages.py**: `Stage.opponent_action` / `drive_b` ~349-356; OpponentStage ~2432/2453. Comment-only: 516-517, 2061, 3862-3867.
- **opponent.py**: `FrozenPolicy.march_apart` :26-37 (with the `step_apart` pickle fallback).
- **mirror.py**: import :36, label :172.
- **difficulty.py**: :76 `DIAL_RENAMED = {"step_apart": "march_apart"}`.
- **train.py**: `--march-apart/--step-apart` :460-462, :751-768 (reads the init pkl, writes `venv.march_apart`), `--anchor-free gait` group :840-842 (imports A_MARCH).
- **scripts**:
  - `step_apart.py` (30 hits), `imitate_walk_ab.py` (6): R.
  - `leg_lab.py` :493-530 sets `a[A_MARCH] = -1`.
  - `help_check.py` :55 group "march".
  - `check_mirror.py` :213, :249.
  - `live.py` :356-359.
- **Godot**: `body_stamina.gd:94 const A_MARCH := 36`, defined and never read.
- **docs**: glossary "Marching" (lines 265-273, plus the Gate note at :36), experiments.md, CLAUDE.md (Sprint paragraph: "The same lesson as the march").
- **Rec: R everything.** Keep the glossary "Marching" concept only if the gait still marches by command (it does: engaged by |cmd|). Reword it to drop the action, `march_apart` and `step_apart`.

### 1d. Mirror maps (`sumo/mirror.py`)
- `ACT` (`_action_map` 146-175): drop the A_MARCH / A_SPRINT labels (:172-173) and the imports (:36).
- `ACT_PRE_GAIT` (:178) is **not legacy**. It is the map of the 32 actions observed back (`last_action`, `_obs_map` :220). **N** → `ACT_OBSERVED`, or define `A_POSTURE = slice(0, 32)` in wrestler.py and use it in both `env.observe` and mirror.
- `CMD` (`_cmd_map`): "cmd.gaze" goes if C_GAZE goes.
- `scripts/check_mirror.py` must lose its march_apart lines.

### 1e. scripts/check_layouts.py
- K. Re-run after the shrink.
- It covers obs layouts only. Nothing checks **action-count** conversion: add a check that load_init and FrozenPolicy agree on a 38-action zip loaded into 36.

---------------------------------------------------------------------
## 2. Environment-variable switches
---------------------------------------------------------------------
No `.gd` reads an env var.

| var | where (default) | set in practice? | rec | reason |
|---|---|---|---|---|
| SUMO_WRESTLER | stages.py:~2347 find_policy (None) | yes: `median`, set by train / ladder / probe / live / etc. | K | how workers learn the body; could become an explicit argument later |
| SUMO_SHIKIRI_TABLE | shikiri.py:58 (table; `none` = old SHIKIRI_POSE) | never (escape hatch from 2026-11-16) | R the `none` branch and the SHIKIRI_POSE / SHIKIRI_PITCH fallback, or C a path constant | table is the only path used |
| SUMO_SHIKIRI_IK | shikiri.py:406 (off) | never | R (or a shikiri_lab flag) | experiment remnant |
| SUMO_CROUCH_TABLE | posture.py:253 | never | R / C | unused hook |
| SUMO_TISSUE | body.py:248 (`uniform` = old single FLESH_TIMECONST) | never since 11-19 | R the uniform branch | compat for pre-11-19 models |
| SUMO_MUSCLE_TEST | muscles.py:35 | once: the run body A/B (`runs/ab_body/run_arm.ps1`, ladder.log 1936) | R (with the run) | finished A/B |
| SUMO_MUSCLE_SAT | muscles.py:57; `_sat_count` called from Wrestler.compute_torque (hot path) | by hand, run investigation | R (or K if verified free when off) | run investigation tool |
| SUMO_BENCH(+_ITERS, _WARMUP) | bench.py | bench_train.py | K | perf infrastructure |
| SUMO_SA_KEY, GODOT | voiceover.py, venue_value.py | user | K | infra |
| LEG_LATCH (0), LEG_SLIDE*, LEG_SNAP_R, LEG_FADE, LEG_EASE*, LEG_POLICY | leg_lab.py:73-312 | hand only | K for now (lab). R `LEG_LATCH`'s force part ("added nothing"); keep the Latch geometry, which still judges hooks (leg_lab ~563, 656) | lab knobs; latch force is dead |
| SUMO_STEP, SUMO_GAIT | only docs/experiments.md | already gone from code | (doc history) | |

---------------------------------------------------------------------
## 3. CLI flags
---------------------------------------------------------------------

### train.py (add_argument ~441-552)

**R:**
- `--march-apart` / `--step-apart` (460): no caller; march.
- `--intent-label` / `--honest-label` (480): only the run rung and step_apart. Takes with it env `set_intent_label` / `set_honest_label` / `intent_command` / `_intent_row` (env.py ~712-748), train.py 611/621/769-773, and live.py ~336-340.
- `--anchor-free` (485): only step_apart (`gait` group with A_MARCH). Also R `symmetric_ppo.set_anchor(free=)` (~116-122, 257-261).
- `--shared-difficulty` (518): only step_apart; plus the single-adapter branch (~688).
- `--stage-set` (463): train.py's copy is only used by step_apart and imitate_walk_ab. R, or K as a cheap experiment hook. probe.py's `--stage-set` stays.
- `--push-difficulty` / `--push-scale` (502): no external caller; `--dials` supersedes it. Keep the internal path.
- `--act-on-device` (532): unused perf option, plus branches ~670 and ~709.
- Aliases `--body-dr` (499) and `--push-scale`: old names.

**C** (never passed, always the default):
- `--difficulty-step` 0.02, `--difficulty-window` 60, `--save-every` 5e5, `--lr` 3e-4 (only the start for kl-lr), `--mirror-vf` 0.5.
- `--backslide` and `--difficulty-max` are always ladder's 0.2 / 1.5: C, or set the defaults to those values.
- `--kl-lr` is always 0.01 (the `if KL_TARGET` test is always true).

**Defaults worth flipping:** `--teacher` and `--rehearse-teacher` are always on from the ladder; `--n-envs` default 10 while the ladder always passes 12.

**K:**
- `--lockstep`: only while bench_train.py stays.
- `--opponent-wrestlers`: finetune_roster.
- `--allow-unimitated`: a deliberate escape hatch, documented in hand_holds.md.
- `--seed`, `--device`.
- Every other flag the ladder passes.

Also R (sprint, train.py side):
- `SPRINT_LABEL_STEP` :357, the sprint_seed blocks ~738-746 and ~834-839, `set_imitate_floor` ~888-891.
- `symmetric_ppo.set_imitate_floor` / `imitate_floor` (~63-66, 147-149, 209-215).
- The `dim_scale` path (env.imitate_info ~205-206, symmetric_ppo ~220-228).
- `env.SPRINT_LABEL_WEIGHT` :57.

### ladder.py
- **R:**
  - `--seed-from` (~1581): a one-time migration from the default-body ladder.
  - `--no-body-dr` / `NO_BODY_DR`: never used.
- **K:** `--from`, `--only`, `--eval`, `--regress`, `--episodes`, `--n-envs`, `--torch-threads`.
- `--wrestler`: always `median`. Consider defaulting to it and dropping the default-body (`WRESTLER=None`) path, which caused the 11-23 orphan `runs/_live/shikiri_rise` mishap (ladder.log 1859).
- **Rung keys read but never set by any rung:** `body_dr`, `opponent` (every branch dead: ~735, 781, 1170, 1455/1485, 1552), `rehearse_teacher`, `forward_rehearse_frac`, `anchor`, `teacher`, `mirror_ramp`. **R / C.**
- **Rung key set but never read:** `init=None` on the stand rung (line 80). **R.**
- The `intent_label` key goes with the run rung (ladder ~141-157, ~1190).
- Legacy state: `_difficulty()` reads old `"scale"` / `"level"` keys, and `rung_difficulty` falls back to `push.json` / `body_dr.json` (pre-adaptive runs). **R after the retrain**; the glossary paragraph on it goes too.

### probe.py
- All flags are K (`--run --which --model --goal --n --seed --set --stage-set --helped --unassisted --out --trips --median --features`).
- Its `--help` example `pull_mode=slap` goes when pull_mode goes.
- probe sets `force_helped` (:130), which is declared only on `Run` (stages ~1906, read with getattr at ~3956). **Move `force_helped = None` onto Stage/Drills** before deleting Run.

---------------------------------------------------------------------
## 4. Disabled / single-valued stage attributes, dials, terms
---------------------------------------------------------------------

### Run rung (decided)
- `stages.Run` (~1822-2115, ~295 lines), STAGES entry (~4761), ladder rung, and `"speed"` in `difficulty.OVERSHOOT` (difficulty.py:51).
- `speed_readout` → `env.speed_log` (~628, 1626-1630), replay.py ~273, `godot_viewer/speed_readout.gd`: **R chain**.
- `labels_sprint`: R.
- `Stage.asks_velocity` / `intent_velocity` (~524-534) and the five `asks_velocity = True` lines (599, 614, 742, 791, 1858): no reader left. **R**.
- `Stage.gait_honest` / `gait_honest_sigma` (~509-521, 536-543), default 0, step_apart only: **R**.
- `Locomotion.command_led` (~1210-1242, 989) and its `action_help["command_led"]`, step_apart only: **R**.

### wrestler.py (sprint)
- `RUN_FOOT_SPEED`, `FEET_MASK`, `RUN_PD_FF` (:130-135), `qd_des` (~401-405, 553-568, 838), the run term of the target slew (~481): **R**.
- Check first whether the working copy's `Gait.jog` wants the wider foot slew: its docstring mentions RUN_FOOT_SPEED.

### Locomotion
- `start_mix = (1,0,0)` (~801). Every override sets the same value (ladder ~505, gate_replays:83, push_falls:60, report_card:229, build_walk_guide:50).
  - Stagger / swing starts are unreachable: `moving_start_frac`, `swing_start_frac`, `stagger`, `swing_hip/knee`, `stance_hip`, `swing_hip_back`, `swing_amp`, `swing_air` (~815-824).
  - Code: ~955-1007.
  - **R** (and the 5 overrides).
- `gait_period` (~835), labelled "(unused)": **R**.
- `guide_modes = ()` (~842-853), never non-empty, so the walk-guide reward never runs.
  - Code: `_walk_guide` / `_GUIDE` (105-119), `guide_feet` / `guide_reward` (~1112-1140), the branch ~1331-1336, set_progress ~1102-1103.
  - Fields: `guide_weight/sigma/ramp/scale/stride`.
  - Files: `data/walk_guide.json`, `scripts/build_walk_guide.py`.
  - **R**.
- `assist_modes = ()`, `assist_ramp`, `assist_scale` (~869-871, 1100-1101, 1143-1144): never non-empty. **R the mode ramp.** Keep the spring (`Locomotion.assist`), which CrouchWalk's hand-hold uses (~1662). Consider moving it into CrouchWalk.
- `aid_modes` etc.: used by Strafe. K.
- `gravity_min = 1.0` (~896, use ~981), never overridden: **R**. Keep `_g0` for Recover.grav_min.
- Glossary "Assist / aid" then shrinks to strafe's aid.

### CrouchWalk
- `hold_slots` (~1539-1542), "(unused since…)": **R**.
- `DIALS["hold"]` alias (~1534): **R** once no live `difficulty.json` says "hold".
- `press_down`, `shikiri_share`, `lead_settle`: K.

### GotoGaze (~2202-2240), StaticOpponent (~2469-2472)
- Off the ladder; no script uses goto_gaze.
- **R both.** `OpponentStage.name = "static_opponent"`: rename (N) or leave; also difficulty.py:56.
- R hand_holds.md:80's goto_gaze mention.
- GotoGaze is the only filler of C_GAZE (1b).

### Pushes
- `moment_sized = True` (~691/726): False only via `push_falls.py --raw-force`. **C.**
- `moment_floor`: C.
- `push_log` hook (~730-737): only push_falls. R with it.

### Drills / DrillsAll: always one value (all never overridden by ladder / probe / scripts unless noted)

**R (dead feature):**
- `hand_yield` / `hand_yield_max` (~2923-2928, 4188).
- `strike_up` / `strike_spread` (~2960-2967, 4112): strike_lab sets the defaults.
- `thrust_mode = "clock"` + all "state" machinery (`thrust_tol/drive_max/reload_max/alternate/cp/stall`, `_cp_ahead`, `_thrust`, `_thrust_drive` ~4125-4152, ~4194, 3959, 3603). strike_lab already says "state lost".
- `pull_mode = "pull"`: the "slap" path (`pull_over`, `pull_sink` ~3019-3030; ~3397, 4204, 3798). Every `pull_mode == "pull"` test becomes True (~12 sites).
- `pull_room = 0` (~3057).
- `pull_back_time = inf` (~3064, 3412).
- `pull_in = 0` (~3053, 4228).
- `pull_charge_speed = 0` + `pull_charge_height`, `_charge_track` (~3066-3081, 4065-4074, 3907).
- `still_start = 0` (~3103, 3973).
- `still_after = "back"`: the "pull" option (~3125-3132, 3384, 4181, `still_pull`).
- `pull_pre_side`, `pull_give_side`, `pull_near` (~3155-3160, 3388-3409).
- `recover = False` (the Drills attribute, ~3162-3174) + `recover_cp/foot/hold`, `_update_recover` (~3551-3576), 3792, the `_recovering` tests: off since 2026-11-19.
- `edge_pivot = 0` + `edge_strafe/turn`, `_edge_pivot` (~3501-3525), oracle "edge": "left off".
- `dodge_hint = False` + `dodge_near`, `side_speed` (~3194-3198, 3375): off since 11-23.
- `pull_feet = 0` (~3242-3252, 4263).
- `hh_charge_slow = 0` (~3271, 4050).
- `oracle = ""` + `oracle_turn_k/hold`, `_oracle_pieces/_oracle_action` (~3681-3750), and the `oracle=` param of hint_local / `_apply_cues(force)`: probe-only diagnostic, ~70 lines. **R** (K only if the "perfect imitation" probe is still wanted).
- `imitate_walk`, `imitate_hips`, `walk_target` (~3860-3893): imitate_walk_ab only. Also train.py:465's help text.
- `help_mode = "cues"` (~3644-3657): **R the switch**. The "full" pull path (~3776, 4016) and `pull_height` (~3147) go with it. train.py ~873 decides the self-distill teacher by reading `help_mode` through stage_set: replace that with a class flag.
- Lift arm plan (`lift_sink/gather/time/up/in/height/pitch`, `_lift_t0`; ~3002-3018, 4232-4243): never runs, because lift is in `no_arm_help_types` and not in label_types. Keep `lift_spread` and `lift_walk`.
- `DIALS "grip"` / `grip = 1` (~2853-2859, 3995): dial never moved.
- `DIALS "pull_advance"` / `pull_advance = 1` (~2869-2873, 4448, 4054): always 1.

**C (switch always True, keep the behaviour):**
- `hand_help = 1` (~2884, 4249), `hand_reach = 1` (~2922), `belt_hold = 1` (~2920, 4006).
- `pull_centred`, `pull_hold_only`, `overcommit_always`, `pull_by_motion`, `stand_pay_touched`, `arm_label`, `hh_letgo`, `lift_close`, `lift_gate`.

**K (two values / dialled):** `pull_yank`, `low_share`, `off_slot_rest`, `still_press`, `label_only_types`, `snap_types`, `hh_aim`, `hh_dodge_edge`, `dodge_touch`, `lift_assist`, `thrust_hz`, `thrust_back`, `thrust_depth`, `strike_walk` (strike_lab knob: K or R).

`strike_lab.py`'s base dict (~145-146) and its mode naming (~56-67) must follow these removals.

### Recover
- `footstep_plan = 0` / `footstep_plan_set` (~4627): "off since 2026-11-21, changed nothing". **R the chain:**
  - Python: `recover.FootstepPlan` (recover.py ~251-357), stages ~4654 / 4744-4754, `Stage.footstep_plan_now` (~431-434), `env.plan_log` (~626, 1638-1640), replay.py ~310-321.
  - Godot: `footstep_plan.gd`, the shot_plan.gd moments `plan`, `plan_lift`, `plan_land`, `plan_drop`.
  - Docs: the CLAUDE.md paragraph and the glossary "Catch footstep" mention.
- `rescue = 0` / `rescue_set` (~4616): diagnostic, "never in training". `recover.Rescue` (recover.py ~358-780, ~420 lines) and stages ~4653 / 4707-4716. **R**, or move it to a script if the recoverability probe is still wanted.
- `release`, `grav_min`, `free_time`, `height_back`, `cap_*`: K.

### gait.py (working copy)
- `touch_sync = False` / `touch_early` (~98-99, 407-415): R.
- Heel lift: `heel_kp = 0`, `heel_margin`, `heel_max`, `heel_kp_low = NaN` (~127-134, 182, 520-529, LOW_PARAMS): R.
- `ankle_bias = 0` / `ankle_bias_low` (~125, 181): R (`ankle_kp` stays: `ankle_kp_low = 4.70` in the json).
- `place`, `stance`, `upright`, `torso`, `support`, `level_swing` (bools, always True): C.
- `pitch_jog = 0` (new): R unless it will be tuned.
- `helpers_idle`: K (lab knob, leg_lab relies on it).
- `data/gait_params.json` has **no** run / sprint / march / guide fields (all were defaults), so nothing needs migrating. The extra `params.feet_effort` is read by walk_lab and tune_gait: K.

### env / strategies / symmetric_ppo / teacher
- `env.set_honest_label` alias; the `"step_apart"` dial alias: R.
- `strategies.LEGACY` / `renamed()` (~118-127; old slot names oshi / hiki / …): R after the retrain (old replays' icons use it: check event_icons.gd).
- `strategies.py:103` `winner_into`/`winner_adv` fallback: kimarite.py still writes `winner_adv`. **N** one name in kimarite + strategies.
- `symmetric_ppo.set_distill(stand_off=0.3)`: duplicates `GotoOpponent.stand_off`. C / read from the stage.
- `teacher.EMA_VERSION` migration (~47-54, 201): R after the retrain.
- `Stage.label_weight` 0.5, never overridden: C (optional).

Approximate dead Python: ~1,400 lines, plus experiment scripts and Godot.

---------------------------------------------------------------------
## 5. One-off scripts (scripts/ and selected sumo/ modules)
---------------------------------------------------------------------

| file | status | imported / run by | rec |
|---|---|---|---|
| step_apart.py | march migration v1-v6, all stopped (ladder.log 1683-1692) | nothing; mentioned in comments in live.py, live.ps1:18, train.py, gait, env, stages, difficulty:76, ladder_pid:99, opponent:37, sprint_seed, symmetric_ppo:120, train_info:119, glossary, CLAUDE.md `--live` paragraph | **R** + scrub mentions |
| imitate_walk_ab.py | A/B stopped at ~3M (1681-1683); imports A_MARCH | stages.py:3867 comment, experiments.md | **R** |
| sprint_seed.py | sprint | train.py | **R** |
| build_run_guide.py, mocap_dump.gd, data/run_guide.json, mocap_lab.py, godot_viewer/mocap_lab.gd/.tscn, runs/mocap_lab | run guide | gait.py, mocap scene (OS.execute at mocap_lab.gd:34) | **R** (also the replay_grid.gd:122 comment, docs/running.md, the CLAUDE.md running paragraph) |
| build_walk_guide.py, data/walk_guide.json | dead (guide_modes empty) | comment only | **R** |
| lift_probe.py | superseded by lift_lab | strategies.py:215 comment, strategies.md:208, CLAUDE.md:431 | **R** (fix the CLAUDE.md sentence) |
| push_falls.py | finished diagnostic (moment_sized) | the stages Pushes.push_log hook | R with the hook + `moment_sized` switch (or K as small and working) |
| warm_start_walk.py | manual BC of the walk command before walk_forward; WalkForward's docstring (~1347) relies on it; not called by ladder.py | docs/ceremonies.md:39, rl_techniques.md:386 | **K if the retrain climbs walk_forward from scratch again**, and wire it into the ladder or CLAUDE.md. Otherwise R and fix the docstring. Its only stage edits reset `aid_modes` / `assist_modes` (check after assist_modes goes). |
| tinker.py | the documented way to unfreeze the Tinkerer (ladder.py:225) | | K |
| report_card.py | active diagnostic (written 11-23), undocumented | | K; add to CLAUDE.md |
| strength_table.py | 37-line torque print, unreferenced | | K (or R) |
| finetune_roster.py | planned per-wrestler step | strategies.md:429 | K |
| bench_env.py, bench_train.py (+ sumo/bench.py) | perf tools (docs/perf_plan.md) | | K |
| continue_bout.py | continuation test | CLAUDE.md | K (default policy paths go stale after the retrain) |
| watch.py | named by the viewer's "no replay" hint | | K |
| museum_bodies.py, build_crouch_table.py | live data generators | | K |
| check_mirror.py, help_check.py, leg_lab.py, live.py, walk_lab.py (+ walk_lab.gd), tune_gait.py (`--space run`, RUN_COMMANDS / RUN_STRESS) | live | | K but **EDIT** (they import A_MARCH / A_SPRINT / run bits and will break) |
| runs/ab_body/run_arm.ps1 | run A/B | | archive / R |
| sumo/frozen_rms.py | see 1b | | R with the run (unless the jog asks > 1 m/s) |
| sumo/tinkerer, goal_distill, full_speed, cpu_rollouts, worker_rollouts, ladder_pid, adaptive_lr, train_info, posture, shaping, strikes, glyph | live | | K |

**Godot readers of fields that go away:**
- `body_stamina.gd`:
  - Docstrings :23-24 and :57/:64.
  - `const A_MARCH := 36` :94 (unused).
  - `A_SPRINT := 37` :95, IMI_SINGLE "sprint" :135, IMI_GROUPS "sprint": [37] :144 (sets `dims`).
  - :287 `actions[0].size() > A_SPRINT` (the chevron; degrades safely), :571-572, :603.
- `dir_pad.gd`: the sprint chevron (:7-9, 34-37, 68-74, 101, 110-118).
- `walk_lab.gd`:
  - Sprint input: F key / trigger, `--sprint`, 4th `--cmd` number.
  - Telemetry: `m["sprint"]`, `m["run"]`, `m["guide"]`.
  - The RUN panel section and sliders (~9-14, 32, 63-65, 113-117, 214-216, 352, 431-434, 513-543, 685, 725-731, 786-789, 857-858).
- `mocap_lab.gd/.tscn`: R.
- `speed_readout.gd` (env.speed_log): R.
- `footstep_plan.gd` and `shot_plan.gd` plan_* moments: R with footstep_plan.
- `stat_card.gd:157` passes `train.imitate` through: no length assumption, K.
- Nothing in Godot reads `run_share`, `authority` or `intent`.

---------------------------------------------------------------------
## 6. Confusing names: renames worth doing now
---------------------------------------------------------------------

1. **"teacher" means five things.**
   - `sumo/teacher.py` `Teacher`: episode-type shares, `teacher.json`.
   - `SlipTeacher`: rehearsal shares, `rehearse_teacher.json`.
   - The body teacher: `body_teacher.json`.
   - The **anchor teacher** (`anchor_teacher.zip`, a frozen policy).
   - The **self-distillation teacher** (frozen `--init` on the cued view, Drills cues; goal_distill's too).
   - **N**: the samplers → "tutor" or "mix" (`TypeMix`, `RehearseMix`, `BodyMix`; `--type-mix`); keep "teacher" for the frozen policies only.
2. **"step"**: `env.step` vs footstep (glossary is clear) vs `Gait.step()` (the per-physics-step update; N → `Gait.update`) vs `Stage.step` (stages.py:565, HeadCentre) vs `IMITATE_STEP` / `--difficulty-step` / the sprint label's "least step". Once step_apart and `StepPlan` are gone, `Gait.step` is the main remaining clash.
3. **"run"**: the training lineage vs the run rung / `stages.Run` / `*_run` gait params / `run_share` / `run_info.json`. With Run and the run gait gone, "run" means only the lineage. Make sure the new gait says "jog", which the working copy does, and that no `run_*` gait name survives. `--run` in probe / showcase = lineage, fine.
4. **"gate"**:
   - The ladder gate.
   - The new `sumo/gate.py`.
   - `DrillsAll.lift_gate` / `lift_gate_v` / `_gate_open` (~4393-4466): **N** → `lift_assist_fade` / `lift_hold_off`.
   - The gait's old "gate" (now "engaged").
5. **"difficulty" vs "dial"**: `--body-difficulty` / `set_body_difficulty` / `body_difficulty` are the **body dial's value**, not a difficulty (the glossary admits this). **N** → `--body-share` / `set_body_dial`. Also `--push-difficulty` (removal recommended).
6. **Stage class names vs stage names**:
   - `Drills` = "drills_simple", `DrillsAll` = "drills_advanced": **N** → `DrillsSimple` / `DrillsAdvanced`, or `Drills` as the base.
   - `Locomotion.name = "walk_forward"` (~792) and `OpponentStage.name = "static_opponent"`: bases carrying real stage names. Give bases `name = None` / "base".
7. **"mode"**: `Locomotion.mode` / `mode_mix` is the episode type (info says `ep_type`). The word is also used by `help_mode` (going), `thrust_mode` (going) and `pull_mode` (going). **N** `mode` → `ep_type` once the others are gone.
8. **"help / hand_hold / assist / aid / guide / hint / cues"**: assist modes and guide go. What remains: hand-hold (the dial), aid (strafe's pull-along), the assist spring (crouch_walk's hand-hold), hints / cues (inputs). Rename the crouch spring "assist" → part of the crouch hand-hold, so "assist" disappears, or keep only "aid" for strafe.
9. **"label"**: imitation labels (`label_types`, `label_weight`, `label_only_types`) vs `TYPE_LABELS` / `type_label` (display names) vs `SignedPerm.labels` (dim names). **N** `TYPE_LABELS` → `TYPE_NAMES`.
10. **`ACT_PRE_GAIT` / `SELF_DIM_PRE_GAIT`**: named for history, not for what they are. **N** → `ACT_OBSERVED` / `A_POSTURE`; `SELF_DIM_PRE_GAIT` → the self block size.
11. **"recover"**: the Recover stage vs `Drills.recover` (dead, going) vs `Rescue` (going). Fine after the removals.
12. **"own"**: the strategy slot "own" (z = 0, your call) vs "own stage" / "own difficulty". Minor; leave.
13. **`winner_into` vs `winner_adv`**: same quantity, two names (kimarite writes adv, strategies reads into). **N** to one.
14. **"engaged" / "march"**: after march removal, the glossary's Marching entry and the Gate entry's "(the gait's gate … now engaged: see Marching)" need rewording.
