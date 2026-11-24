# Speed-scheduled gait generator, 0 to 4 m/s: research notes

Notation: L = leg length (hip height standing), Fr = v^2/(gL), stride = two footsteps (one full
cycle of one foot), f = stride frequency (Hz), f* = f*sqrt(L/g), lambda = stride length, DF = duty
factor (share of a stride a foot is on the ground).
Tags: [V] verified against the source text in this session; [S] taken from search snippets or
secondary summaries, not read in the original; [C] my own calculation or inference.

## 1. Human data

### 1.1 Alexander's fit (stride length vs Froude)
- Alexander (1976, Nature 261:129) speed-from-trackway equation: v = 0.25 g^0.5 lambda^1.67 h^-1.17
  (h = hip height) [V, as quoted in Mazzetta & Blanco 2001, Acta Palaeont. Polonica 46:235].
  Rearranged: **lambda/h = 2.3 Fr^0.3** [C, exact algebra: (16 Fr)^(1/3.34)]. This is the fit you remembered.
- The same source: mammals switch from walk to run/trot at **lambda/h ~ 2.0**; Thulborn's gait bands:
  walk < 2.0, trot 2.0-2.9, run > 2.9 [V].
- Implied dimensionless frequency: **f* = Fr^0.5 / (2.3 Fr^0.3) = 0.435 Fr^0.2** [C].

### 1.2 Walking at 1 g, measured (Donelan & Kram 1997, JEB 200:3193, Table 1, 10 subjects) [V]
| Fr | v (m/s) | DF | lambda/L | f* [C] | Alexander lambda/L [C] |
|---|---|---|---|---|---|
| 0.1 | 0.93 | 0.66 | 1.26 | 0.251 | 1.15 |
| 0.2 | 1.31 | 0.64 | 1.54 | 0.290 | 1.42 |
| 0.3 | 1.61 | 0.63 | 1.74 | 0.315 | 1.60 |
| 0.4 | 1.86 | 0.62 | 1.89 | 0.335 | 1.75 |
- So Alexander's fit is ~8% short of these walkers; a walking-only fit is closer to
  **lambda/L ~ 2.5 Fr^0.3** (f* ~ 0.40 Fr^0.2) [C, eyeball fit to the 4 rows].
- DF in walking: 0.66 falling to 0.62 as Fr goes 0.1 to 0.4; always > 0.5 [V].
- Caveat from the same paper: under simulated low gravity DF matched at equal Fr (within 2%) but
  lambda/L differed up to 67%, so Froude scaling is good for DF/timing, weaker for stride length [V].
- Step length ~ v^0.42 in self-selected walking (Grieve; cited by Kuo-type models; year given as
  1966 or 1968 by different citers) [S]. Close to Alexander's lambda ~ (v^2)^0.3 = v^0.6 but flatter;
  both say frequency rises with speed only weakly in walking [C].
- Bertram & Ruina 2001 (J Theor Biol 209:445): the speed-frequency relation depends on the
  constraint (fixed speed vs metronome vs footmarks), explained as cost-of-transport minimisation
  under the constraint [S]. Implication: there is no single "true" curve; a schedule is a prior.

### 1.3 Walk-run transition
- Humans switch at **Fr ~ 0.5**, and keep it under simulated reduced gravity (Kram, Domingo & Ferris
  1997, JEB 200:821) [V via abstract quote]. Preferred transition speed ~**2.0 m/s** [S, Wikipedia
  citing Hreljac et al.]. Theoretical walking ceiling Fr = 1 [S].
- For our bodies: L 0.85-1.06 m gives v_transition = sqrt(0.5 g L) = **2.04-2.28 m/s** [C].
- Hysteresis between walk-run and run-walk: not verified in this session.

### 1.4 Running
- Group fit from wearable data, 1.64-4.68 m/s: **SF (strides/min) = 75.0 + 3.0 v**, i.e. 1.40 Hz at
  3 m/s, 1.48 Hz at 4.5 m/s [S, PubMed 31079578]. Individuals are better fitted by a 2nd-order polynomial [S].
- Speed is gained mostly by longer strides up to ~7 m/s, by frequency above (Dorn, Schache & Pandy
  2012, JEB 215:1944; note an erratum exists) [S].
- Swing time is nearly constant across runners (Weyand et al. 2000, J Appl Physiol 89:1991): ~0.12 s
  aerial per step, ~1/3 s+ to reposition the limb; faster runners shorten contact by pressing harder [S].
- Running DF ~0.25-0.40 at 2.8-3.3 m/s, highly variable between runners [S, Frontiers study].
- In our units at L = 0.95: 3 m/s is Fr 0.97, f* 0.42, lambda/L 2.4; 4 m/s is Fr 1.72; Alexander gives
  lambda/L 2.7 -> lambda ~2.6 m, f ~1.56 Hz [C].
- Cassie 100 m study (arXiv 2508.03070): optimised running frequency was *lower* than their hand
  schedule and flat between ~2 and 4 m/s, rising only at top speed, matching the human shape
  (frequency flat, stride length concave-down in speed) [V].

### 1.5 Heavy / obese walkers
- Wider steps: 0.16 vs 0.08 m (Spyropoulos 1991); ~30% wider at 0.5-1.75 m/s and not changing
  with speed (Browning & Kram 2007, MSSE) [S, via Wikipedia "Obesity and walking"].
- Shorter strides: 1.25 vs 1.67 m (Spyropoulos 1991); Browning & Kram 2007 found no stride-length
  difference at matched speeds [S].
- More stance and double support (several studies; no percentages found) [S].
- Preferred speed: slower in several studies (~1.2 vs 1.4 m/s in one review), but the same in
  Browning & Kram 2005/2006 [S]. BMI/mass, not fat %, correlates with stance/double-support timing [S].

## 2. How RL locomotion handles speed with a clock or trajectory generator

| Work | Frequency | Speed range | Velocity reward | Stability measures |
|---|---|---|---|---|
| PMTG (Iscen 2018) | **policy output** each step (TG frequency, amplitude, height) + residuals; phase += f dt | up to 0.8 m/s (Minitaur) | - | speed ramped in-episode; policy was seen to raise both amplitude and frequency with speed [V] |
| Lee 2020 ANYmal (Sci. Robot.) | f0 = **1.25 Hz fixed** + **per-leg frequency offsets output by the policy** (16-D action: 4 freq + 12 foot residuals); phase_i += (f0+df_i) dt | ~0.4-0.6 m/s | exp(-2(v_pr - 0.6)^2) if v_pr < 0.6 else 1 (one-sided: no penalty for going faster) | state machine: **f0 = 0 after 0.5 s of zero command; f0 back to 1.25 Hz when commanded OR when measured base speed > 0.3 m/s**; adaptive terrain curriculum [V] |
| Siekmann 2021 (Cassie, periodic reward) | clock input; swing ratio and L/R offsets are commands; standing = swing ratio near 0 | not stated in text | 1 - exp(-2 abs(v_des - v)) cost | varying the ratios with fixed offsets trained walk-to-run; varying offsets too needed transition penalties (hop symmetry, standing cost) [V] |
| Dao 2021 (Cassie running, OSU) | **scheduled by commanded speed**: 0-1 m/s 1 Hz / 40% swing; 1-3 m/s linear 1->1.5 Hz, 40->80% swing; 3-4 m/s 1.5 Hz / 80% | trained 0-4, 3.2 m/s on hardware | Siekmann-style | none beyond the schedule [V] |
| Cassie 100 m (arXiv 2508.03070) | hand schedule 1.25-1.875 Hz, ratio 0.4-0.8, trained with offsets up to +-0.625 Hz / +-0.2 around it, then the best mapping searched | 0-5 m/s, 4.1 m/s hardware | clock-aligned dense reward | stepping-to-standing switch failed >90% unless at apex phase; running policy drifted forward at 0 command [V] |
| Duan et al. (Cassie stepping stones) | **policy outputs clock period**, constrained to 0.65-1.2 s | - | - | - [S] |
| Walk These Ways (Margolis 2022, Go1) | **commanded independently of speed**, 1.5-4.0 Hz sampled uniformly | vx -1..3 m/s (curriculum) | exp(-err^2/sigma); sigma not legible in text [V]; legged_gym default 0.25 [V for legged_gym] | total = r_task * exp(0.02 r_aux) so penalties can't make dying attractive; Fig. 10: **2 Hz trot cannot reach high speed, 4 Hz needed**; grid curriculum [V] |
| Rapid Locomotion (Margolis 2022, Mini Cheetah) | no clock | 3.9 m/s real (Fr 5.1) | exp(-err^2/sigma) | **grid adaptive curriculum**: 0.5 m/s x 0.5 rad/s bins, start [-1,1], unlock 4-neighbours of a bin when its reward exceeds threshold; **uniform sampling to 4 m/s "fails"** [V] |
| legged_gym (Rudin 2022) | no clock | lin_vel_x [-1,1] default | **exp(-sum err^2 / 0.25)** | curriculum: +0.5 m/s to the range when tracking > 80% of max; commands with norm < 0.2 zeroed; only_positive_rewards; terminate on base contact [V] |
| humanoid-gym (XBot) | **fixed** cycle_time 0.64 s; phase = t / cycle_time (not integrated) | -0.3..0.6 m/s | exp(-err^2 * 5) | base-contact termination; reference keeps cycling at zero command [V] |
| unitree_rl_gym G1/H1 | **fixed** period 0.8 s, offset 0.5, stance = phase < 0.55 | - | legged_gym | [V] |
| Li et al. 2024 Cassie (IJRR) | walking: gait library at **fixed 0.8 s period**; running: one mocap reference at 3 m/s | walk -1..1 | exp(-alpha err) | early termination on foot-height deviation (otherwise "remains mostly on the ground"), tolerance relaxed over training; task-error termination tightened; long perturbations hurt running learning [V] |
| Radosavovic 2024 Digit | no gait library or clock in main text | 0.15-1 m/s shown | in supplement (not read) | small commands zeroed [V] |

Summary: frequency is fixed in most walking-only humanoid work (0.64-0.8 s), scheduled by
*commanded* speed in the Cassie running work, and a bounded policy output in PMTG / Lee 2020 /
Duan. Nobody in this set schedules on measured speed, except Lee 2020's restart condition
(measured speed > 0.3 m/s restarts the clock).

## 3. Recommendations for us

### 3.1 The schedule (one curve, Froude-normalised)
Our walk today: 0.8 s stride (1.25 Hz) at 0.6 m/s. For L ~0.95 m that is f* = 0.39 at Fr = 0.039,
where humans use f* ~0.23 (~0.73 Hz, 1.4 s stride) [C]. So today's walk is a quick short-stepping
shuffle (lambda/L 0.5 vs human ~0.9), which suits sumo suriashi. The useful fact [C]:
**the human walking curve f* = 0.40-0.435 Fr^0.2 only reaches f* = 0.39 (1.25 Hz) at Fr ~0.55-0.6,
i.e. at the walk-run transition, and running stays at 1.4-1.55 Hz to 4 m/s.** So:
- f(v) = 1.25 Hz flat from 0 to Fr 0.5 (~2.1 m/s), then easing to ~1.5 Hz (f* ~0.45) by 4 m/s.
  Stride length = v / f carries the speed: 0.48 m at 0.6 m/s, ~1.7 m at 2.1 m/s, ~2.7 m at 4 m/s.
- Scale by sqrt(g/L) per body if you want Froude-normal (L 0.85-1.06 m -> 3.40-3.04 /s: about
  +-6% around the mid body); keep the 0.6 m/s point fixed at 0.8 s for the existing policy's sake,
  i.e. normalise only the part above the current walk.
- DF: walking ~0.62-0.66 (heavier bodies: higher, keep ~0.65), cross 0.5 around Fr 0.5-0.6, running
  ~0.35 at 3 m/s down to ~0.3 at 4 m/s (Dao used 20% stance at 3-4 m/s on Cassie; humans 25-40%).
  Blend walk->run over Fr ~0.4-0.6 rather than a hard switch.
- Step width: keep the heavy-body wide stance in walking (obese +30-100%); narrow toward the
  midline as speed rises (my inference, not from a source).
This keeps the generator bit-identical below 0.6 m/s (the existing residual policy is unchanged
there) and makes the change above it mostly stride length, which is what both humans and the
Cassie search converged on.

### 3.2 Scheduled vs policy-output frequency
- Least disruptive: **scheduled period plus a small bounded policy residual on frequency**
  (Lee 2020 style df, e.g. +-15-20%, starting at zero). PMTG/Duan-style full policy-controlled period adds an action the existing policy
  never used and lets it stall the clock; Cassie 100 m found the best frequencies differ from
  the hand schedule by up to ~0.5 Hz, so a residual has value, but give it a prior.
- The project's own lesson (CLAUDE.md, run rung) applies: a new output left at zero doesn't learn
  unless labelled/seeded; a frequency residual needs the same treatment or a reward that pays for it.

### 3.3 Commanded vs measured speed
- Commanded-only (Dao, Cassie 100 m) flings long strides out from a standstill. Measured-only
  can't start (no speed -> no stride -> no speed).
- Suggested [C]: v_sched = min(v_cmd, v_meas + v_lead), v_lead ~0.5-1.0 m/s, then rate-limited
  (e.g. dv_sched/dt <= ~2 m/s^2) and low-passed; frequency and stride length both read v_sched.
  Lee 2020's rule for the stop/start: clock off after ~0.5 s of zero command and low speed, on when
  commanded or when measured speed > 0.3 m/s (disturbance), which also covers being shoved.
- Integrate the phase (phi += f dt); do not compute phi = t / period with a varying period
  (humanoid-gym and unitree_rl_gym do t mod period, fine only because their period is fixed).
- Ring: the dohyo is 4.55 m across; at 4 m/s a stride is ~2.6 m, and reaching 4 m/s from rest across
  the full diameter needs ~1.8 m/s^2 sustained [C]. High speed is mostly acceleration, so the
  measured-speed lead matters more than the steady-state curve.

### 3.4 Reward, curriculum, terminations
- Tracking: legged_gym exp(-err^2/0.25) has a ~0.5 m/s width: lenient at 0.6 m/s (an 80% error
  still pays ~0.24) and strict at 4 m/s in relative terms. Either keep it absolute (same m/s error
  everywhere) or widen sigma with commanded speed [C]; Lee's one-sided form (full reward at or above target)
  helps reach speed. Multiply task by exp(c * aux) (WTW, c = 0.02) so penalties can't make an early fall pay.
- Curriculum: uniform commands to 4 m/s fail (Margolis); widen the range by ~0.5 m/s when tracking
  > 80% (legged_gym) or by grid bins.
- Running needs a flight-phase guard: Li et al. terminate on foot-height deviation early in training,
  otherwise the robot stays on the ground; their running perturbations were kept short (0.1-1 s).

### 3.5 Pitfalls from the literature
- Low fixed frequency caps speed (WTW Fig. 10, 2 Hz trot).
- Hand-set frequency too high raises ground forces at a given speed (Cassie 100 m); human runners
  go faster by stride length and force, not frequency, up to ~7 m/s.
- Stopping from a run: switching straight to standing failed >90%; wait for apex phase or command a
  slightly negative speed (Cassie 100 m). A running policy drifted forward at 0 command.
- Varying gait offsets and ratios together produced fused/asymmetric gaits without extra
  transition penalties (Siekmann 2021).
- Torque limits capped ground force above ~3 m/s on Cassie; 90-200 kg bodies will hit the same wall
  earlier: check peak vertical GRF ~2.5-3x body weight is available before targeting 4 m/s with flight.

## Sources
- Alexander 1976 eq. via Mazzetta & Blanco 2001: https://www.app.pan.pl/archive/published/app46/app46-235.pdf
- Donelan & Kram 1997: https://www.sfu.ca/locomotionlab/assets/dynsimwalk1997.pdf
- Kram, Domingo & Ferris 1997: https://pubmed.ncbi.nlm.nih.gov/9076966/ ; https://en.wikipedia.org/wiki/Transition_from_walking_to_running
- Running stride frequency fit: https://pubmed.ncbi.nlm.nih.gov/31079578/
- Dorn et al. 2012: https://pubmed.ncbi.nlm.nih.gov/22573774/ ; Weyand 2000: https://pubmed.ncbi.nlm.nih.gov/11053354/
- Obesity gait: https://en.wikipedia.org/wiki/Obesity_and_walking
- Grieve & Gear 1966: https://pubmed.ncbi.nlm.nih.gov/5976536 ; Bertram & Ruina 2001 (J Theor Biol 209:445)
- PMTG: https://arxiv.org/abs/1910.02812 ; Lee 2020: https://arxiv.org/abs/2010.11251
- Siekmann 2021: https://arxiv.org/abs/2011.01387 ; Dao 2021: OSU Dynamic Walking 2021 abstract (squarespace PDF)
- Cassie 100 m: https://arxiv.org/html/2508.03070v1 ; Li et al. 2024: https://arxiv.org/abs/2401.16889
- Walk These Ways: https://arxiv.org/abs/2212.03238 ; Rapid Locomotion: https://arxiv.org/abs/2205.02824
- legged_gym: github.com/leggedrobotics/legged_gym (legged_robot.py, legged_robot_config.py)
- humanoid-gym: github.com/roboterax/humanoid-gym ; unitree_rl_gym: github.com/unitreerobotics/unitree_rl_gym (g1_env.py)
- Radosavovic 2024: https://arxiv.org/abs/2303.03381 ; Duan stepping stones [S]: https://arxiv.org/pdf/2203.07589
