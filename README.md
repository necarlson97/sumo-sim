

https://github.com/user-attachments/assets/237dfa05-d598-467d-961c-979e6c198c7b

# sumo-sim

Physically simulated sumo wrestlers trained with reinforcement learning.

* **Physics:** MuJoCo. Each wrestler is a 15-body capsule/sphere/box humanoid with 28 hinge joints.
* **Learning:** Stable-Baselines3 PPO. Runs headless across many processes, with checkpoints and tensorboard logs.
* **Viewing:** a small Godot 4 project (`godot_viewer/`, run with the Flathub `org.godotengine.Godot`) replays recorded episodes. MuJoCo's own viewer works for live debugging.

## A tour

[![A tour of the viewer's scenes](docs/tour/tour_poster.jpg)](docs/tour/tour_short.mp4)

Two videos walk through the Godot viewer's scenes: [the short tour](docs/tour/tour_short.mp4) (~4 min: every
kind of scene once) and [the long tour](docs/tour/tour_long.mp4) (~12 min: every venue, both languages of
every banzuke, both sides of the dohyo-iri, the training montage's policy before, halfway through and after
each rung, the labs). They are recorded by `scripts/tour.py` with Godot's movie writer, one scene at a time,
and are re-made after large additions rather than every change:

```powershell
.venv\Scripts\python.exe scripts\tour.py --cut short     # or long; --list shows the scenes, --only NAME re-records one
```

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu   # or CUDA build on the 2070 box
.venv/bin/pip install -r requirements.txt
```

## Everyday commands

```bash
# train a stage (headless, 10 worker processes)
.venv/bin/python scripts/train.py --stage stand --steps 30e6

# continue with the next stage, starting from the previous one's policy
.venv/bin/python scripts/train.py --stage shikiri_rise --init runs/stand/best.zip

# opponent stages
.venv/bin/python scripts/train.py --stage static_opponent --init runs/goto_facing/best.zip \
    --opponent runs/stand_perturbed/best.zip
.venv/bin/python scripts/train.py --stage sumo --init runs/static_opponent/best.zip --self-play

# progress
.venv/bin/tensorboard --logdir runs

# evaluate / record a replay for Godot / watch live in MuJoCo
.venv/bin/python scripts/watch.py --model runs/stand/best.zip --stage stand --episodes 5
.venv/bin/python scripts/watch.py --model runs/stand/best.zip --stage stand --replay replays/stand.json
.venv/bin/python scripts/watch.py --model runs/stand/best.zip --stage stand --viewer

# open the newest replay in Godot (or open godot_viewer/ in the editor and press F5)
flatpak run org.godotengine.Godot --path godot_viewer
flatpak run org.godotengine.Godot --path godot_viewer -- --replay=$PWD/replays/stand.json

# the kimarite museum: every kimarite posed on the dohyo, with its description
flatpak run org.godotengine.Godot --path godot_viewer res://kimarite_museum.tscn

# the walk lab: the programmatic step cycle walking a grid of body sizes, no policy
# (starts scripts/walk_lab.py --serve itself); WASD / gamepad steer, panel tunes
flatpak run org.godotengine.Godot --path godot_viewer res://walk_lab.tscn

# score the step cycle headless across body sizes and commands, or search its parameters
.venv/bin/python scripts/walk_lab.py --eval --grid 3
.venv/bin/python scripts/tune_gait.py --gens 30

# watch training as it happens: keep replays/live.json fresh from the newest policy
# (the ladder's current rung by default; --run / --which best|latest to choose),
# and have the viewer reload it whenever it changes
.venv/bin/python scripts/live.py
gd-godot-engine-snapcraft --path godot_viewer -- --live
```

On Windows (PowerShell) the Godot editor binary from Steam does the same; the
viewer flags after `--` are unchanged:

```powershell
& "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" --path F:\godot\sumo-sim\godot_viewer -- --live
& "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" --path F:\godot\sumo-sim\godot_viewer -- --replay=F:\godot\sumo-sim\replays\stand.json
```

```bash
# print the strength-vs-angle tables
.venv/bin/python scripts/strength_table.py
```

### Scenes and labs (quick reference)

Every scene lives in `godot_viewer/`. Name it after `--path`; viewer flags go after
`--`. Most take `--shot=ABS_PATH.png [--at=S]` to save one still and quit. The
commands below are PowerShell. On Linux use `flatpak run org.godotengine.Godot
--path godot_viewer` in place of `& $godot --path $viewer`, with the same scene and
flags, and `.venv/bin/python` in place of `.venv\Scripts\python.exe`.

In any scene, **F3** opens the scene switcher: every scene below with its defaults, and
"← Back" to the last one.

`scripts\env.ps1` sets `$godot`, `$viewer`, `$py` (`.venv`) and `$pyv` (`.venv-voice`).
To load it in every terminal opened inside the repo, add this line to your
PowerShell profile (`notepad $PROFILE`):
`if ((Get-Location).Path -like "F:\godot\sumo-sim*") { . "F:\godot\sumo-sim\scripts\env.ps1" }`

```powershell
. scripts\env.ps1      # if your profile doesn't already load it

# replay viewer (main.tscn): live training, or one replay
#   --sagari=auto|stiff|rope|mixed|none, --yaw/--pitch/--dist/--look=X,Y,Z place the camera
& $godot --path $viewer -- --live
& $godot --path $viewer -- --replay=F:\godot\sumo-sim\replays\stand.json
powershell -ExecutionPolicy Bypass -File scripts\live.ps1      # live.py kept alive + viewer

# diagnosis stills: no HUD, cards, panel or gyoji (--clean; --extra-clean drops the event icons too),
#   at named moments, from set views (only the start: H HUD, C cards, T panel, G gyoji, A crowd, I icons bring them back)
#   moments: start end result contact grip a_grip b_grip a_tilt b_tilt a_fall b_fall
#            a_down b_down a_out b_out win, with offsets (contact+0.3) and ranges (a_tilt..end:4)
#   views: side far_side above three_quarter a b (--dist=M overrides the fitted distance)
#   --stamp labels each still, --sheet adds <out>_sheet.png (rows times, columns views),
#   --events prints the moments, --size=WxH
& $godot --path $viewer -- --replay=F:\abs\r.json --clean --shot=F:\abs\out.png --at=contact,a_tilt..end:3 --view=side,above --sheet
# a batch of episodes to look at: training conditions, or --unassisted as the gate judges
.venv\Scripts\python.exe scripts\probe.py --goal pull --n 8 [--helped on|off] [--set hand_hold=1] [--which best]
# compare variants on one policy snapshot and the same seeds, paired by seed
.venv\Scripts\python.exe scripts\probe.py --goal pull --n 64 --seed 2000 --model F:\snap\latest.zip --stage-set pull_give=0.3 --out runs\probe\give
.venv\Scripts\python.exe scripts\probe_stats.py runs\probe\base runs\probe\give

# policy showcase: drive a trained policy (starts scripts\showcase.py --serve itself)
& $godot --path $viewer res://policy_showcase.tscn -- --run=median_crouch_walk --which=best
.venv\Scripts\python.exe scripts\showcase.py --check          # headless: every control
.venv\Scripts\python.exe scripts\showcase.py --list

# walk lab: the step cycle on a grid of bodies (starts scripts\walk_lab.py --serve itself)
& $godot --path $viewer res://walk_lab.tscn
.venv\Scripts\python.exe scripts\walk_lab.py --eval                       # headless score
.venv\Scripts\python.exe scripts\walk_lab.py --eval --height 0.9,0.8 --set helpers_idle=1
.venv\Scripts\python.exe scripts\tune_gait.py --space fwd                 # or back; --mode screen|rescore|probe

# shikiri lab: each body's crouch held in place (O swaps in the old pose)
& $godot --path $viewer res://shikiri_lab.tscn
.venv\Scripts\python.exe scripts\shikiri_lab.py --build       # data\shikiri_postures.json
.venv\Scripts\python.exe scripts\shikiri_lab.py --check --roster

# kimarite museum: every kimarite posed on the dohyo
& $godot --path $viewer res://kimarite_museum.tscn
& $godot --path $viewer res://kimarite_museum.tscn -- --sheet=F:\abs\dir --only=yorikiri,oshidashi
.venv\Scripts\python.exe scripts\museum_bodies.py             # after roster / body changes

# makuuchi dohyo-iri: east then west in kesho-mawashi, camera circling
& $godot --path $viewer res://makuuchi_dohyo_iri.tscn
& $godot --path $viewer res://makuuchi_dohyo_iri.tscn -- --side=west --view=30 --shot=F:\abs\out.png

# banzuke posters: kanji, English, and posed wrestlers (--seed=N, --titles=Y,O)
& $godot --path $viewer res://text_banzuke.tscn                           # English (the default)
& $godot --path $viewer res://text_banzuke.tscn -- --kanji                # kanji
& $godot --path $viewer res://text_banzuke.tscn -- --layout=rotated       # English, letters turned like a book spine
& $godot --path $viewer res://picture_banzuke.tscn                        # English, inked print look (the default)
& $godot --path $viewer res://picture_banzuke.tscn -- --kanji             # kanji, rendered
& $godot --path $viewer res://banzuke_shuffle.tscn                        # the text sheet moving from last basho's order to this one's
& $godot --path $viewer res://banzuke_shuffle.tscn -- --picture --demo     # the picture poster's figures, a made-up shuffle

# the other posters, each on its own (--flat: the page laid flat rather than hung as a scroll)
& $godot --path $viewer res://ukiyoe_lab.tscn -- --wrestler=ID            # one ukiyo-e portrait (arrows / space: the next)
& $godot --path $viewer res://ukiyoe_lab.tscn -- --sheet --cols=7         # every portrait
& $godot --path $viewer res://ukiyoe_crowd.tscn -- --seed=3               # the ukiyo-e crowd banzuke (N / B step the seed)
& $godot --path $viewer res://world_map.tscn -- --paper                   # the world map's riso print as a hand scroll
& $godot --path $viewer res://world_map.tscn -- --paper --borderless --flat
& $godot --path $viewer res://tegata_lab.tscn -- --wrestler=ID            # one tegata card
& $godot --path $viewer res://unfurl_lab.tscn -- --page=banzuke --style=kakejiku   # any page unrolling: banzuke|kanji|focus|map|tegata|ukiyoe|F:\abs\img.png
.venv\Scripts\python.exe scripts\ukiyoe.py --pull --export    # Drive drawings -> data\ukiyoe\<id>.png (after a drawing changes)
.venv\Scripts\python.exe scripts\world_map.py --sheet 24      # pick a world seed; --export S --canon

# kensho parade: yobidashi walking the posters (or --banners=sponsors) round the ring
& $godot --path $viewer res://sponsor_flag.tscn
& $godot --path $viewer res://sponsor_flag.tscn -- --banners=sponsors --flags="KUMO SAKE=雲酒|CARP RICE" --venue=royal_bloods

# the canon timeline (stables | wrestlers | top; Tab cycles, F the future, click a line to pin it)
& $godot --path $viewer res://timeline.tscn -- --view=wrestlers
& $godot --path $viewer res://timeline.tscn -- --demo                     # a made-up canon

# versus screen (M cycles cards | stand | compact), post-bout interview, the stare-down
& $godot --path $viewer res://versus.tscn -- --mode=stand
.venv\Scripts\python.exe scripts\interview.py F:\abs\bout.json [--b] [--explain]   # builds interview.json, then plays it
& $godot --path $viewer res://interview.tscn -- --interview=F:\abs\interview.json
& $godot --path $viewer res://stare_down.tscn

# training montage: every milestone policy on every rung's tasks (records what's missing)
.venv\Scripts\python.exe scripts\milestones.py                # list milestones (--extract fills in missing ones)
.venv\Scripts\python.exe scripts\montage.py                   # what's recorded, what's missing
.venv\Scripts\python.exe scripts\montage.py --all             # screen, pick situations, record
& $godot --path $viewer res://training_montage.tscn
& $godot --path $viewer res://training_montage.tscn -- --tick=passed_stand --task=run:lunge

# replay grid: matched replays side by side on one clock (click a cell: full window)
& $godot --path $viewer res://replay_grid.tscn -- --dir=F:\godot\sumo-sim\runs\probe\pull --cols=2
& $godot --path $viewer res://replay_grid.tscn -- --dir=F:\abs\dir --match=*/w100_*.json --page=8 --cols=4
.venv\Scripts\python.exe scripts\gate_replays.py --stage drills_simple     # a rung's gate episodes, for the grid
.venv\Scripts\python.exe scripts\highlights.py --table                     # the sumo rung's kept highlights (prints grid commands)
.venv\Scripts\python.exe scripts\expert_atlas.py                           # what each expert of a multi-expert policy does
# F8 in the viewer snips a frame to runs\snips\<stamp>\; check it renders back the same:
.venv\Scripts\python.exe scripts\snip_check.py runs\snips\<stamp>

# labs for the look: dust, sea, Turing pattern, girth (photos of real wrestlers beside our bodies)
& $godot --path $viewer res://dust_lab.tscn -- --only=impact
& $godot --path $viewer res://sea_lab.tscn
& $godot --path $viewer res://turing_lab.tscn
& $godot --path $viewer res://girth_compare.tscn -- --variant=new --only=hakuho,enho

# scripted-move labs: lift (tsuri), strike help, legs, rituals (pose follower)
.venv\Scripts\python.exe scripts\lift_lab.py --search --set core; & $godot --path $viewer res://lift_lab.tscn -- --set=core
.venv\Scripts\python.exe scripts\strike_lab.py --search --set core; & $godot --path $viewer res://strike_lab.tscn -- --set=core
.venv\Scripts\python.exe scripts\leg_lab.py --search --move hook            # watch with --record and the replay grid
.venv\Scripts\python.exe scripts\choreo_lab.py --record --clips shiko; & $godot --path $viewer res://choreo_lab.tscn -- --clip=shiko

# save a timestamped still of any scene and open it in the photo viewer (a new name
# each run: the viewer keeps the last one open, so Godot can't write over it)
$out = "$env:TEMP\picture_banzuke_$(Get-Date -Format yyyyMMdd_HHmmss).png"; Start-Process -Wait $godot -ArgumentList "--path $viewer res://picture_banzuke.tscn -- --shot=$out"; if (Test-Path $out) { Invoke-Item $out }

# pose library: drag hands / feet / belt to pose the card portraits (saves poses.gd)
& $godot --path $viewer res://pose_library.tscn
& $godot --path $viewer res://pose_library.tscn -- --mode=roster --shot=F:\abs\out.png

# hit lab (blows, bruises, nosebleed), hair lab (H cycles styles), tegata lab
& $godot --path $viewer res://hit_lab.tscn -- --cam=three_quarter --at=9
& $godot --path $viewer res://hair_lab.tscn -- --cam=back --hair=curly
& $godot --path $viewer res://tegata_lab.tscn -- --sheet --cols=7
.venv\Scripts\python.exe scripts\tegata_lab.py --export       # data\tegata\<id>.png

# voiceover: pick a Google Doc script on Drive, build it, watch and rebuild on changes
.venv-voice\Scripts\python.exe scripts\voiceover.py
.venv-voice\Scripts\python.exe scripts\voiceover.py --pick 1 --render     # voiceover\<name>\<name>.webm
# or a local script: build the timeline, then play it in the announcer scene
.venv-voice\Scripts\python.exe scripts\announce.py voiceover\demo\script.txt --watch
& $godot --path $viewer res://announcer.tscn -- --timeline=F:\godot\sumo-sim\voiceover\demo\script.timeline.json
```

`docs/announcer_cheatsheet.md` lists every voiceover cue, scene, marker and pose, and
`docs/glossary.md` defines the training words.

Each run writes `runs/<name>/{latest,best}.zip`, each with a matching `_vecnormalize.pkl`. A model must always be loaded with its pkl. `checkpoints/` holds periodic snapshots, and `pool/` holds self-play opponents.

### Climbing the ladder (`scripts/ladder.py`)

A *ladder climb* (one `ladder.py` invocation, which may take days) trains every stage in order, each starting from the previous stage's best policy. It runs in chunks until an evaluation gate passes, then moves on. A rung that never passes stops the ladder so a human can look.

```bash
.venv/bin/python scripts/ladder.py --wrestler median --seed-from default   # resume where it left off
.venv/bin/python scripts/ladder.py --wrestler median --from walk_forward   # re-open a rung and everything above
.venv/bin/python scripts/ladder.py --wrestler median --eval shikiri_rise   # just run a rung's gate
```

* **Output:** runs go to `runs/median_<stage>/`. Passing writes a `PASSED` file with the eval numbers. The progress summary is in `runs/ladder.log`.
* **Gates:** 20 deterministic evaluation episodes per rung. Success means surviving to the time limit for the balance and locomotion stages, toppling or pushing out the mannequin the commanded way for the mannequin stages, and winning for the opponent stage. Locomotion also requires velocity tracking ≥ 0.5, and the goto stages require a mean goal distance ≤ 0.3 m. `shikiri_rise` is judged only from a full shikiri start.
* **Rehearsal:** 25% of workers keep replaying earlier stages (`--rehearse` in `train.py`), so new skills don't overwrite old ones. Every stage shares the same observation and action layout, so all workers can share one policy.
* **Body randomization** (`BODY_DR` in `ladder.py`, `train.py --body-difficulty`): each episode the learner is a made-up wrestler. It gets a size and two special tags, like a real one (`roster.random_athlete`), and is spread over a share of the league called the *body difficulty*. The policy sees its own height and weight z, its tags' modifiers, and the opponent's size (the last 17 observation inputs, all zero for the median wrestler). Small hidden errors in friction, strength and muscle speed come on top, and the policy is never shown them. The share is the rung's *body dial*, driven by its adaptive **difficulty** (below): 0.5 at difficulty 0, 1 at difficulty 1. The gate is judged at 1, and must hold on *every* eval body (median, giant, tiny, tall-light, short-heavy; 10 episodes each, in place of the usual 20). Bout rungs train at difficulty 1. Randomization is off when climbing as a specific roster wrestler, for a rung marked `body_dr=False`, and with `--no-body-dr`. This follows OpenAI's Automatic Domain Randomization. Because the body is shown in the observation, the policy can learn a style per body (as in Yu et al.'s "universal policies") instead of one cautious average.
* **Adaptive difficulty** (`sumo/difficulty.py`, `DIFFICULTY` in `ladder.py`, `train.py --dials`): each rung has one difficulty, 0 to 1, that drives its *dials* (the body dial above; a rung's `difficulty` key adds others, e.g. `push=(0.4, 0.6)`, the strongest shove). Training adapts it from the rung's own episodes, 60 at a time. If their success share is at least 0.5 (`DIFFICULTY_UP`; the gate, if lower), it goes up 0.02. Below 0.25 (`DIFFICULTY_DOWN`), it goes down 0.02, but never more than 0.2 under its high-water mark. In between, it holds. The gate is always judged with the difficulty at 1. State lives in `runs/<run>/difficulty.json` (its history is drawn in the training panel), and `--from` resets it. Gated rungs with a difficulty judge and keep `latest.zip`, not the best-return `best.zip`, since return falls as the difficulty rises. Bout rungs train with bodies at 1 and don't adapt.
* **Hand-holds** (`Stage.hand_hold`, `HAND_HOLD` in `ladder.py`): a difficulty dial, 1 at difficulty 0 and gone by 0.5, for help that fades: crouch_walk's posture blend and training wheels, a velocity hint toward the goal (goto rungs) or the mannequin (mannequin rungs, which also start nearer it; their `resist` dial separately sets how hard it is to topple and to slide), and static_opponent's start near the edge. See docs/glossary.md.
* **Balance sensing** (`FOOT_OBS` in `sumo/env.py`, `SumoEnv.foot_pressure`): ten inputs for push recovery, all available in a bout. They are each foot's ground force as a share of body weight, each foot's centre of pressure relative to the foot, the capture point (CoM + velocity / ω, ω = √(g / CoM height): where a footstep would stop the body; Pratt et al. 2006), and the capture point minus the overall centre of pressure.
* **Privileged critic** (`PRIV_OBS`, `train.py mask_privileged`): the last observation inputs are for the critic only (asymmetric actor-critic; Pinto et al. 2018). They hold the push being applied (force, point, time left; `Stage.privileged_obs`) and the hidden body-randomization errors. The actor's first layer keeps zero weights on them, zeroed and with their gradient masked, so the trained policy never depends on them, and a bout needs nothing it can't sense. The critic can then tell "that went badly because of a push" from "that went badly because of my action". In bout rungs the same block could carry the opponent's hidden state (centralized training, decentralized execution).
* **Mirror symmetry** (`MIRROR` in `ladder.py`: 1.0 on every rung, 0.3 on the bout rungs, a rung's `mirror` key overrides; `train.py --mirror W`; `sumo/symmetric_ppo.py`): an extra loss that asks the policy to answer the left-right mirror image of a state with the mirror image of its action, and the critic to value both the same (Yu, Turk & Liu 2018). It discourages limping and other one-sided habits without per-gait reward terms. The maps live in `sumo/mirror.py`. They swap left and right, flip the sideways components, and shift the gait clock by half a stride. The weight ramps in over `mirror_ramp` steps, counted from the run's first chunk that used it (`mirror_start.txt`). `scripts/check_mirror.py` tests the maps against the simulation: a mirrored copy of an episode steps bit-for-bit as the mirror image of the original, rewards included. With `--model`, it also measures how one-sided a policy is (`--asym-only --stage walk_forward --model runs/median_walk_forward/best.zip`). **Handedness** (`Athlete.handedness`, a wrestler file's `"handedness"`; +1 right, −1 left, 0 neither) is the last pair of observation inputs, own and opponent's. The mirror flips it, so a lefty is exactly a mirrored righty, and a symmetric policy can still favour a side, keyed on it. A handed wrestler's dominant arm (shoulder and elbow) is stronger and the other arm weaker (`data/tags/handedness.json`, `Modifiers.joint_strength`); the split follows from handedness, so the mirror still holds. Body randomization draws lefties and righties 40% each and 20% with neither (`roster.HANDED_SHARES`). `check_mirror.py --handed` makes wrestler A right-handed.

## Layout

| file | what |
|---|---|
| `sumo/config.py` | Body size/mass, the **strength table** (peak torques, best angles, speeds), and stamina and grip constants. Most tuning happens here. |
| `sumo/body.py` | Generates the MJCF for the wrestler(s), the ground, and the optional box. Early stages get an endless flat floor; the box and bout stages (`SceneSpec(dohyo=True)`) get the raised dohyo. |
| `sumo/dohyo.py` | The dohyo's colliders: clay top, sloped sides, the floor at their foot, the ring of bales and the square of bales along the top's edge. Its shape comes from `data/dohyo.json`, which the viewer reads too (`godot_viewer/dohyo_shape.gd`), so edit the shape there. Touching a ring bale is in; ground beyond it is out. |
| `sumo/muscles.py` | Torque limits by angle (leverage) and by speed (Hill force-velocity), activation lag, and two-tier stamina. |
| `sumo/wrestler.py` | Decodes actions, runs IK + joint PD, and handles grip. |
| `sumo/env.py` | The Gymnasium env: observations, contacts, and win/loss events. |
| `sumo/stages.py` | The curriculum: per-stage reset, command, reward, perturbations, and opponent. |
| `sumo/opponent.py` | Loads a frozen policy to drive wrestler B. |
| `sumo/replay.py` | Exports replay JSON for Godot (converts z-up to y-up). With a policy, it also writes a `train` block: each step's reward split into the stage's named terms (`Stage.terms`), the critic's V(s) next to the discounted return actually collected, and the raw action. |
| `sumo/train_info.py` | Summarises how a policy was trained, for the viewer's training card: timesteps, the last TensorBoard scalars with their history, and the run's ladder gate evaluations. `watch.py` and `live.py` put it in the replay's meta. |
| `sumo/athlete.py` | One wrestler's body size and trait `Modifiers`, and how tag effects map onto them. |
| `sumo/roster.py` | Loads and saves the league data in `data/`: population sampling, size buckets, skin tones, monikers, roster generation. |
| `sumo/bout.py` | Runs a bout between two athletes with two frozen policies, in parallel worker processes. |
| `sumo/kimarite.py` | Names the winning technique. `FinishTracker` keeps the last 1.5 s of every two-wrestler episode (motion, facing, grips with inside/outside, part-to-part contact forces); `classify` turns it into features and ordered rules pick a kimarite. Thresholds are at the top of the file. The name goes in each bout's `kimarite` in `data/honbasho/`, and the name plus features go in a replay's `meta`. |
| `sumo/tinkerer.py` | The Tag Tinkerer: keeps tags close to balanced during the sumo rung by tuning each tag's dependent effect (see **Balancing** below). |
| `sumo/honbasho.py` | Banzuke, daily matchmaking, playoffs, promotion and demotion. |
| `godot_viewer/face.gd` | Cartoon faces in the viewer: resting eyes and mouth from the wrestler's data, plus blinks and reactions to hits, strikes, grabs and low stamina. |
| `godot_viewer/body_marks.gd` | Nipples (small bumps in a darker, redder shade of the skin) and a belly button (a darker shade of the skin, lit by `toon_mark.gdshader` so it shades with the belly): `assets/belly_buttons/outtie.png` for a wrestler with `"outtie": true` in their roster entry (~10% of the roster, as in real people), else the art for their weight tag. |
| `godot_viewer/breath.gd` | Breathing in the viewer only: belly and chest thin front-to-back on each exhale, from ~15 breaths/min when fresh up to ~50 when out of stamina. |
| `assets/` | Face art (`eyes/`, `mouths/`), 720×720 PNGs on a shared face frame. Eye images hold only the image-left eye; the other eye is its mirror image. |
| `data/` | `tags/`, `stables/`, `wrestlers/` (one JSON file each, each holding its `rank`: the banzuke), `honbasho/` results, and `dohyo.json` (the dohyo's shape, shared by physics and viewer). |
| `scripts/` | `train.py`, `watch.py`, `strength_table.py`, `tinker.py`, `make_roster.py`, `honbasho.py` |
| `godot_viewer/` | Replay viewer. Space pauses, arrows step, +/- change speed, O loads the next file, F follows, C toggles stat cards, mouse orbits. `-- --shot=/abs/out.png [--at=S] [--hover=X,Y] [--pitch=RAD] [--yaw=RAD] [--dist=M] [--look=X,Y,Z]` saves one frame and quits (`--look` fixes the camera's target, follow off). Diagnosis stills (`shot_plan.gd`): `--clean` (starts with no HUD, cards, panel, gyoji or crowd; `--extra-clean` no event icons either; H / C / T / G / A / I bring each back), `--at=` moments and ranges, `--view=side,above,...`, `--stamp`, `--sheet`, `--events`. |
| `godot_viewer/style.gd` | The look: palette, fonts, UI boxes and the toon / clay / straw / sky / paper shaders (`*.gdshader`). Skin is redrawn on load: each wrestler's skin is a point on a Memphis hue gradient (snapped onto it), the mawashi takes the complementary hue, and two opponents are kept apart in hue. Feet are drawn as rounded boxes (the colliders stay plain boxes). |
| `godot_viewer/stat_card.gd` | A card per wrestler on screen (left and right, or right alone): rank, shikona, stable, height / weight with their tags, career record and traits; hovering a tag explains it. Reads `data/` fresh on every replay load. |
| `godot_viewer/body_stamina.gd` | The stat card's stamina figure: a flat body whose parts are capsule gauges filling with each joint's stamina (its most tired muscle group), with the torso filling with body stamina; parts draining fast pulse. On the learner's card, limb and head outlines go from the card's light shade to white with that effector's effort, hand icons (`assets/hands`) show each grip command, and a walk pad under the feet shows the walk and turn command. Hover a part for its number. |
| `godot_viewer/dir_pad.gd` | A directional pad of four arrow gauges (`arrow_gauge.gdshader`) showing an x, y input in [-1, 1], plus two curved turn arrows. |
| `godot_viewer/portrait.gd` | The card's live portrait: the wrestler's body rebuilt as a joint tree, posed, and rendered by its own camera to a transparent texture; it keeps blinking, breathing and swaying. |
| `godot_viewer/event_icons.gd` | Icons from `assets/icons` (named for what they show; `USES` maps each use to its art), tinted by whoever is acting: star (tachiai clash), spiral (dazed), `!` (foot at the bales), flying bird (airborne, in their own colour), hook (a leg hooked behind the other's), anger mark (back turned to a close opponent), droplets (effort well above recovery), X on the clay (the touch that ended the bout), gunbai (over the winner, under the guessed kimarite), the training stages' marks (targets, pace arrow, holds, control hands, press, kick), and a 3D arrow for each outside push (the `stand_perturbed` shoves), sized by and labelled with its force. Some events are effects rather than icons: grips glow the hand's outline (`grip_glow.gd`; pulsing in morozashi), hits fling pellets and the win touch rings the clay (`dust.gd`), and a drive leaves fading silhouette echoes of the pusher (`drive_echo.gd`). Data comes from the replay's `events`, `faces`, `result` and `pushes` (see `sumo/replay.py`); I toggles them. |
| `godot_viewer/train_panel.gd` | The training panel (T toggles it): a card with the run's steps, gate evaluations and PPO numbers (each with a sparkline over the run), the raw actions at the playhead with clipped ones in coral, effort per effector, and charts of the reward per step stacked by term and of V(s) against the return collected. Hover a heading or row for what it means. |
| `godot_viewer/gyoji.gd` | The gyoji (referee), purely visual and optional: a child node in `main.tscn` that reads the viewer's `replay` and `play_time`; delete the node and nothing else changes. Thin build of the wrestlers' shapes in a robe the complement of their skin, which is triadic to the wrestlers. They circle just inside the bales, keeping to the spot equidistant from both wrestlers and switching to the far one when the near one gets crowded, then point the gunbai to the winner's starting side (or forward and down with one wrestler). The body is an active ragdoll: point masses pulled toward a few key poses with capped strength, simulated on the replay clock (so pause, scrub and `--shot` work). A hard hit knocks the gyoji over: they clutch where they were hit and slowly curl up on the clay, and the gunbai drops as its own body. G toggles them; P shoves their chest a random way to test the ragdoll (`-- --push-gyoji=S` does it at replay time S). |
| `godot_viewer/sagari.gd` | The sagari: 7 tassels across the front of each wrestler's mawashi, purely visual and optional like the gyoji (a child node in `main.tscn`). Each tassel is a rigid rod (two point masses) or, in rope style, a limp chain of six, swinging freely from its pin low inside the mawashi, knocking against the others and both wrestlers' parts. Z cycles stiff / rope / mixed (`-- --sagari=STYLE`). If the opponent shoves any one tassel too hard, or jams it between things, the whole sagari comes off: a band of rods that falls, lies flat and gets kicked around the clay. Position-based dynamics on the replay clock, with a snapshot every second so scrubbing back is cheap. X tears them all off (`-- --tear-sagari=S` at replay time S). |
| `godot_viewer/kimarite_museum.gd` | The kimarite museum (`kimarite_museum.tscn`): two roster wrestlers on the dohyo, no physics, frozen in the finish of any of the 82 kimarite or 5 non-technique wins. Pick one from the grid on the left; the pair blend into its pose, its name and kanji go up over them in the winner's colour, and the right panel gives the English name, category, how it ends and a description, with a badge on the ones `sumo/kimarite.py` can name. Drag orbits, ↑/↓ steps, N draws a new pair; `-- --pair=ID,ID --kimarite=ID --shot=/abs/out.png` saves a still, `-- --sheet=/abs/dir [--only=ID,ID]` saves a front and side still of every pose. |
| `godot_viewer/kimarite_poses.gd` | The museum's poses, one per kimarite, built from small helpers (stances, falls, belt grips, leg hooks). Each places both wrestlers and sets joint angles; hands and feet can be sent to a point on the opponent ("back-left of the mawashi", "behind the left calf") or the clay. |
| `godot_viewer/posed_wrestler.gd` | A museum wrestler: the replay body as a joint tree, posed by joint angles, dropped onto the clay, then two-bone IK for any hand or foot with a target. |
| `data/kimarite.json` | The 87 kimarite with kanji, category (grouped as on Wikipedia), English name, how the loser loses, a description, and whether our classifier can name it. |
| `scripts/museum_bodies.py` | Exports every roster wrestler's body in the neutral pose to `data/museum_bodies.json` for the museum; re-run it after roster or body-model changes. |
| `sumo/gait.py` | The programmatic step cycle (`Gait`, `GaitParams`): a forward/back + left/right command in [-1, 1] becomes an offset on each foot target (`Wrestler.target_offset`, added to whatever the action asks), plus balance helpers that each switch off: foot placement, stance feedback, pelvis levelling through the stance hips, stance-leg weight support (`Wrestler.tau_ff`), swing feet aimed through the pelvis tilt, and an upright chest. See "Walk lab" below. |
| `scripts/walk_lab.py` | Walks the gait with no policy. `--eval` scores a grid of body sizes over a set of commands plus stress runs (changing commands, shoves); `--record PATH` saves one walk as a replay; `--serve` streams a live grid to `walk_lab.tscn`. `--height 0.9,0.8` does it all at other hip heights (see "Hip height" under "Walk lab"). |
| `sumo/posture.py` | Static postures at a chosen hip height (x neutral standing): feet ahead, pelvis pitch, trunk lean and gaze that keep the centre of mass over the ankles, found by a grid search over the wrestler's own IK. The walk lab uses it to play the policy's part of holding a height. |
| `scripts/tune_gait.py` | Evolution-strategy search over `GaitParams` (and leg effort) for the walk that stays up and tracks best across the grid; writes the best set to `data/gait_params.json`, which `GaitParams.load()` reads. Log in `runs/tune_gait.log`. |
| `scripts/help_check.py` | The hand-hold's action help and its imitation (`docs/hand_holds.md`): `audit` (default) fails on any override not declared in `Stage.action_help` or not covered by its imitation target; `gap --goal G` probes helped / unhelped / gate on the same seeds and pairs them. |
| `scripts/warm_start_walk.py` | Teaches a policy's walk command by imitation (cloning + DAgger) before PPO: `--init` a policy, `--out` the run dir's `latest.zip` for the ladder to resume from. See "Showing the policy the walk command". |
| `godot_viewer/walk_lab.gd` | The walk lab (`walk_lab.tscn`): the live grid of walkers from `scripts/walk_lab.py --serve` (started by the scene if nothing is listening). WASD / arrows / left stick steer all of them; Ctrl walks at half speed, C cruises, Space stops, Shift + direction shoves them, R resets, 1/3/5 switch the grid, H hides the panel. The panel edits the cycle and switches the helpers live. Ground arrows show commanded (coral) and actual (ink) velocity; labels give each body's speed as a share of the asked one, tilt and falls. `-- --shot=/abs/out.png [--at=S] [--cmd=F,L] [--grid=N] [--height=H] [--params=k=v,...]` saves a still. |
| `godot_viewer/poses.gd` | The 8 portrait poses. A wrestler uses the `pose` field of their roster entry if set, else one picked from their id. Browse, tweak and add them in the pose library. |
| `godot_viewer/pose_library.gd` | The pose library (`pose_library.tscn`): one roster wrestler big in one portrait pose, as their card renders it (the shaded strip is what the card's info panel covers), the wrestler in every pose, or the whole roster in their card poses. Drag a hand, foot, the head or the belt across a plane facing the camera: two-bone IK bends the arm or leg (elbows and knees as hinges), the belt shifts the body (a pose's `"pelvis_shift"`, in metres; `"pelvis"` itself turns the hips like any other part) while the feet stay planted, the head bows and leans the chest and neck between them (pulled down it bends over, at most 80°), see-through balls on the elbows and knees swing those joints round to face where they're dragged (hand or ankle held still), a foot pushed into the clay is laid flat on it, and letting go saves `poses.gd`; right-drag turns the camera round the figure, middle-drag slides it and the wheel zooms about the pointer, over a disc of clay where their feet stand (Home resets the view). A joint editor (flex / abduct / twist per part, optionally mirrored, plus the pelvis shift; editing either pelvis row keeps the feet planted) shows and fine-tunes the angles; Save writes every pose back into `poses.gd`, Copy puts one on the clipboard, and "New from this" starts a new pose from the current one. `-- --mode=pose\|poses\|roster --pose=NAME --wrestler=ID [--flip] --shot=/abs/out.png` saves a still. |

## How a wrestler is controlled

**Action (35 floats in [-1, 1])**. All positions are in the wrestler's *heading frame*: the origin is at the waist root, the frame is gravity-aligned, and it is rotated by the pelvis yaw.

| slice | meaning |
|---|---|
| 0-14 | Position targets for the left hand, right hand, left foot, right foot, and head, centred on the neutral stance, so action 0 means "stand neutral". The ranges are asymmetric per axis (`TARGET_POS` / `TARGET_NEG` in `wrestler.py`) and sized for the full repertoire: fists on the clay, feet drawn 0.65 m up into a deep shikiri crouch, a wide shiko stance, and the head down at chest height. The y axis is mirrored so that + means outward on both sides. |
| 15-19 | Effort per effector: neural drive. It scales joint stiffness *and* caps force, from 15% of what the muscles can give at effort 0 to 100% at effort 1. Low effort therefore means a gentle movement even toward a far-away target. |
| 20-21 | Grip for each hand, from 0 (open) to 1 (max force). |
| 22 | Torso twist |
| 23-24 | Gaze yaw and pitch |
| 25-30 | Foot yaw/pitch/roll for each foot, relative to the heading frame. "Flat on the floor" is 0. |
| 31 | Pelvis pitch (forward lean) |
| 32-34 | Walk command for the footstep generator (`sumo/gait.py`): forward/back, left/right, turn (+ = left). Its foot motion is *added* to the foot targets above, and it stays off within a dead zone of 0 (see "Walk lab"). |

Targets are slew-limited (hands 4 m/s, feet 2.5 m/s, head 1.5 m/s), so a sudden change in the action can't teleport a limb. Each IK iteration moves a joint at most 0.15 rad, which stops the solver flipping between solutions near singular poses such as the deep crouch. `Wrestler.hold_action()` returns the action that keeps every current target where it is, which is handy for tests.

**Low-level pipeline**:
1. Once per 50 Hz control step, damped-least-squares IK solves joint angles that put each effector at its target. It also aligns the head and feet with their commanded orientations. The IK assumes the pelvis is at its *commanded* tilt, so when the feet are planted, the legs hold the pelvis at that tilt.
2. On every 200 Hz physics step, a joint PD loop pulls toward those angles, with stiffness and maximum force scaled by effort, plus gravity feed-forward. The muscle model then clips the result.

The policy may output actions up to ±4, but the body only uses [-1, 1]. Every stage charges `0.05 × Σ(excess beyond ±1)²` for the overshoot. Without that slack, PPO's Gaussian means drift past the clip, where they get no learning signal, and the policy freezes into bang-bang control. That's what stalled the first `shikiri_rise` runs: 74% of action means were pinned, with feet at full push and full effort, and the head thrown forward. Training logs a `sat` column (the share of sampled actions outside ±1) so a drift like that shows early.

I first tried pure Jacobian-transpose "virtual springs". They can't support body weight near straight knees, because the Jacobian becomes singular there.

**Muscle model** (`muscles.py`): each joint has two antagonist groups. The torque a group can produce is:

```
peak × strength_scale × f_length(angle) × f_velocity(speed) × joint_stamina × body_stamina
```

* `f_length` is a Gaussian around the angle where the group is strongest, floored at 25%. It produces the leverage effect you asked for. The elbow flexors manage about 59 N·m with the arm straight vs 112 N·m at 90°. Knee extensors manage about 190 N·m near straight vs 390 N·m at about 60° of bend. Run `strength_table.py` to see every joint.
* `f_velocity` is a Hill curve: a group is weaker while it shortens fast and up to 1.5× stronger while it is being stretched (eccentric).
* Activation lag of about 30 ms, so force can't appear instantly.
* Peak torques are literature values for a 75 kg adult, scaled by `strength_scale` (1.5 for the default 130 kg, 1.80 m rikishi).

**Stamina** (constants in `StaminaConfig`):
* **Joint stamina** is tracked per muscle group (56 values). It drains with `effort²` (holding hard) plus `effort × shortening speed` (bursty work), and refills in about 3 s when that group relaxes. At 0, the group keeps 35% of its strength.
* **Body stamina** is a single bar. It drains when average whole-body effort is above a resting level and refills very slowly (about 4 minutes from empty). It scales every joint's limit down to 40% as it empties.
* Grip has its own fast stamina per hand.
* Impacts drain body stamina directly (see below).

**Grip**: when grip > 0.3 and a hand is touching something grippable, the hand latches on with a force-limited spring. If the hand touches several things, it takes the strongest hold. The maximum hold depends on what it grabbed (scaled by grip × strength × stamina):

| surface | max hold per hand | why |
|---|---|---|
| opponent's mawashi | 1000 N | Fingers wrap around the cloth (a hook grip). Strong adults can hang their body weight from one hand. |
| opponent's flesh (anything else) | 180 N | Friction only: squeeze (~500 N) × sweaty-skin friction (~0.35). |
| box edge | 400 N | Fingers hooked over a rigid edge. |

The mawashi is the hip collider (`<prefix>mawashi`), covering the hips, groin and seat where the real belt sits. If the hand is pulled harder than its limit, the anchor slides. If it is stretched more than 12 cm, the grip breaks and the hand can't re-grip for 0.3 s.

**Impacts** (`HitConfig`): contacts with the opponent or the box are summed per region (head / torso / limbs) every physics step. An *impact* is a spike above that region's 0.2 s running average, so a steady push barely counts: a push held at 3 kN for 2 s drains about 1%. When an impact ends, body stamina drops by `(peak − 500 N) / (full_drain − 500 N)`, clipped to [0, 1]:

| region | full drain at | 4 kN blow drains |
|---|---|---|
| head | 4 kN (≈ an elite boxer's punch, a knockout) | ~100% |
| torso | 10 kN | ~35% |
| limbs | 16 kN | ~22% |

Wrestler bodies use soft, flesh-like contact (50 ms time constant; soles stay firm). This keeps collision forces human-scale: with rigid contact, a 0.5 m/s bump read as 4–7 kN. Now a bump does nothing and a 3 m/s full-body charge (tachiai speed) costs about 20% stamina. All thresholds are judgement-call baselines; tune them in `config.py`.

**Head steadiness**: every stage penalises head acceleration, `-0.1 × min((a / 5 m/s²)², 4)` per step. This discourages jitter and bobbing.

**Observation (382 floats, the same layout in every stage)**. Absent things are zero-filled with a "present" flag, so a policy can be carried from stage to stage. The layout is a list of named blocks (`env.OBS_BLOCKS`, `env.OBS_LAYOUTS`: every layout a saved policy may have); policies are saved with their layout's name and moved to today's by block name (`env.layout_map`), so adding or retiring inputs is one new layout entry. `scripts/check_layouts.py` checks every saved layout round-trips.
* **Self:** pelvis height, tilt and velocity; joint angles and velocities; each effector's position, velocity and *target − actual*; centre of mass position and velocity; foot contacts and support centre; chest and face directions; body/joint/grip stamina; grip state; previous action; ring centre and distance to the edge; and, last (added later), the walk command and the footstep generator's phase (sin, cos) and how engaged it is.
* **Opponent:** waist position and velocity, facing, tilt, hand/foot/head positions, centre of mass, distance to the edge, whether they grip you, and their visible fatigue.
* **Touch (52; `env.TOUCH_OBS`):** the opponent's balance (foot loads, centres of pressure, capture point), their rates (pelvis spin, hand/foot/head velocities), what each of your hands holds (them? their mawashi? where, in their pelvis frame), where their hands hold you, and the force you feel from them on your trunk and on your limbs. Before the privileged inputs; older policies load into it with zero weights on it.
* **Command (14):** velocity, goal position, facing, gaze point, and the gait clock. Plus the fraction of time remaining. (The box block, the box-mode one-hot and a "fight" flag were retired 2026-11-19 with the box and mannequin stages.)

Joint angles and velocities are included alongside the target-based quantities because they make learning much easier. They're one block in `env.observe` if you want to try without them.

## Walk lab (`sumo/gait.py`, `scripts/walk_lab.py`, `walk_lab.tscn`)

Walking isn't what we're here to teach, so the plan is to hand the policy a
programmatic step cycle it can lean on: three more action numbers, forward/back,
left/right and turn, that *add* a walking motion to the foot targets instead of
replacing them (the idea of Iscen et al. 2018, "Policies Modulating Trajectory
Generators", and Lee et al. 2020's foot trajectory generator). Before the policy
gets it, the cycle is made to walk on its own, with no policy, across the
whole range of body sizes. That's what the walk lab is for.

We call it the **subconscious gait**: a routine the policy calls on, the way a
person walks without thinking about each step, while it attends to the
wrestling.

**The cycle** (`Gait.step`, every control step) moves each foot target relative
to the hips, in the heading frame. The left foot swings over the first `swing`
share of the stride and the right foot half a stride later. A swinging foot
lifts by `lift` and travels from −S/2 to +S/2 along a cycloid; a standing foot
slides back from +S/2 to −S/2. The stride vector S = v · period · (1 − swing)
is linear in the commanded velocity, so commands mix: half forward plus half
right is the true diagonal. Turning works the same way with an angle: each
foot's spot swings round the hips by its share of the stride angle (yaw rate ×
stance time), and the foot's yaw target turns with it. Feet lift only while
walking, so a zero command stands still. The hips sway over the standing foot. Feet never come closer than
`min_width`, nor than the thighs need on a heavy build (sideways steps squeeze
the stance every other step). Sizes are for a 1.80 m body and scale with height.

**Balance helpers**, each switchable in `GaitParams` and the lab's panel:

| helper | what it does | why it was needed |
|---|---|---|
| `support` | Each standing leg gets the hip and knee torque (−Jᵀ F) that carries its share of body weight, the force acting on the sole under the centre of mass. It goes into `Wrestler.tau_ff`, added to the PD before the muscle limits. | The PD's gravity term only holds the limbs up as if hanging in the air. With one foot up, the standing leg sagged into its PD error and the pelvis rolled over. With this term, the feet hold their targets. |
| `torso` | A PD torque turning the pelvis toward level (and the commanded pitch), delivered through each standing hip in proportion to its weight share. | SIMBICON's torso control. Without it, the pelvis slowly pitched forward even standing still. |
| `level_swing` | A swinging foot is aimed through the pelvis' actual tilt. | The IK places feet as if the hips were level, so a 10° roll threw the swing foot ~15 cm off its target. |
| `place` | The swing foot lands further along by gain × (body velocity − commanded velocity), latched at touchdown and unwound over the stance. | Raibert foot placement: this is what catches a body falling ahead or to the side. |
| `stance` | Standing feet slide with the velocity error (and, standing still, the centre of mass's offset over the feet). | Ankle and hip strategy. With a foot planted, it pushes the hips back toward balance. |
| `upright` | The head target leans against the chest's tilt. | Keeps the trunk over the hips while the legs move. |
| `crouch` | The hips drop while walking. | With straight legs at the back of the stride, the knee locked at 0 and the IK couldn't bend it again for the swing. |
| `touch_sync` (removed 2026-11-24) | A foot landing late in its swing ends the swing there. | Tried; roughly neutral, so it was never on. |

All the helpers scale with how engaged the generator is: fully on from a command
of `lift_full` (0.25) up, and completely off at a zero command. A policy that
never moves its walk command therefore runs on exactly the controller it was
trained on. Since 2026-11-22 the **march** (action 36, `A_MARCH`) engages it
too: marching in place, footsteps with no direction of their own, which the walk
command then steers. `Gait.march_apart` sets how far marching is the march's
alone (1: the walk command only sets direction and speed).

**In the policy's hands**: actions 32–34 are the walk command (forward, left,
turn). `Wrestler.set_action` steps each wrestler's own `Gait` with them every
control step. Inside a dead zone of ±0.1 the command counts as 0, so action
noise doesn't start a walk. The observation ends with the command and the
generator's phase (sin, cos) and engagement, and the locomotion stages' gait
clock *is* the generator's phase. Policies saved before all this (32 actions,
269 inputs) still load everywhere:
* `FrozenPolicy` (watch, live, bouts, opponents) feeds an old policy just the
  inputs it knows, and pads its action with a zero walk command.
* `train.py --init` widens it: old weights copied, zero weights on the new
  inputs, zero weights and bias on the new outputs, and action noise of
  log-std −2 there. The VecNormalize stats are padded the same way. A widened
  `stand`, `shikiri_rise` or `stand_perturbed` policy gives bit-identical
  actions and the same gate scores as the original.

**Showing the policy the walk command.** The first `walk_forward` run from the
widened `stand_perturbed` policy stood still for 5M steps: noise on an action
it had never used didn't add up to a walk. Then it explored and fell, and a
training pull made that worse. Two aids replaced the pull:
* **Imitation warm start** (`scripts/warm_start_walk.py`; kickstarting and
  behaviour cloning, then DAgger). Before PPO, the actor is fitted to an expert:
  - while walking, the walk lab's controller (neutral posture, the lab's
    efforts, walk command = commanded velocity / max speed);
  - otherwise, the original policy with a zero walk command.

  Two pitfalls showed up and are handled:
  - *Copycat*: the last walk command is in the observation, so plain cloning
    learns "keep walking if I was walking" and never starts. Those inputs are
    shuffled across the dataset, so the walk must be read off the velocity
    command.
  - *Drift*: cloned from the expert's states alone, the policy slid back into
    its old stance within half a second. DAgger rounds (Ross et al. 2011) roll
    out the fitted policy itself and label the states it reaches.

  The `stand_perturbed` policy's own posture can't be kept while walking: it
  stands by pressing both feet into the clay with stiff legs, which cancels the
  generator's steps.
* **Walking starts** in training (`Locomotion.walk_start`; jump-start RL,
  Uchendu et al. 2023, played out inside `reset`). In a share of episodes the
  generator alone walks the wrestler at the commanded velocity for 0.6–2 s,
  then hands over mid-stride. None of those steps reach PPO. The share falls
  from 70% to 15% over the rung's first 20M steps, and ladder evals and the live
  viewer never use it.

The mapping from command to walk has to be kept up. Trained on forward walks
alone, the `walk_forward` policy came to ask for a forward walk whatever it was
told: told to walk backward, 96% of its steps still asked forward, and
`walk_backward` started out leaning back on a forward walk. So `walk_forward` now
mixes in still (15%) and backward (10%) episodes, and `walk_backward` was
restarted from a refresher warm start (the same script, run on its own 8M-step
policy).

**Tools**:
* `scripts/walk_lab.py --eval [--grid 3]` walks every body in the grid through
  forward, half forward, back, left, right, two diagonals, turning on the spot
  each way, forward while turning, and still, plus two stress runs: the command
  changing every 1.5 s, and a forward walk shoved sideways and from behind.
  It drives the generator through the action's walk slots, exactly as a policy
  would. It prints, per body and run, the speed along the
  command as a share of the asked speed, the sideways drift, or when it fell.
* `scripts/tune_gait.py` searches the cycle and helper gains (and leg effort)
  for the set that stays up and tracks best over that whole table. The best
  set goes to `data/gait_params.json`, which everything loads by default.
  `--space back` / `--space fwd` search only the backward or forward walk's
  own parameters (below) and merge them into that file, leaving every other
  walk as it was.
* `walk_lab.tscn` runs the same grid live. Steer with WASD or a gamepad, edit
  the cycle and switch helpers from the panel, and shove everyone with
  Shift + a direction. Q / E or the right stick turn. 5×5 runs in real time (the server splits the walkers over
  `--procs` processes).

**Where it stands** (tuned on the 3×3 grid with turning and the helpers gated
off at zero command, 30 generations; `runs/tune_gait.log`, earlier rounds in
`runs/tune_gait_v1.log` / `_v2.log`). On the 3×3 grid, 106 of 117 runs stay up,
at 0.69 of the asked speed on average. On the 5×5 grid, which includes bodies
the tuning never saw, 284 of 325 stay up. Turning on the spot gives 70–85% of
the asked rate on light and medium bodies, about 40% on the heaviest. Weak
spots:
* full-speed forward: slow, and falls on the 285 kg bodies (since fixed by the
  forward walk's own parameters, below);
* strafing right on 160 kg bodies;
* standing with no policy at all, where the 285 kg bodies fall within about
  3 s (the helpers are off at a zero command, so here the policy's own
  balance has to do the work).

The policy's job is to correct these on top of the cycle.

**Walking forward and backward** each have their own cadence and step shape
(`GaitParams.*_fwd` / `*_back`: period, swing share, lift, crouch, sway,
placement and stance gains, plus a trunk lean). Each is blended in by how far
the command points that way; strafing and turning on the spot use the shared
set. With the shared set, backward was
slow and had a dead band: at half command most bodies barely moved, and the
285 kg ones drifted forward. A wrestler gives ground quickly, so the backward
walk was retuned alone (`tune_gait.py --space back`, `v_back` 0.7 m/s, 40
generations). Full backward now reaches 0.82–0.90 of 0.7 m/s for 97–160 kg
bodies (about 0.6 m/s) and 0.73 for 285 kg ones; half backward reaches
0.57–0.67 for 97–160 kg bodies and 0.34–0.38 for 285 kg ones. The tuned
backward walk takes slightly quicker strides (0.72 s against 0.76), holds the
trunk leaned back about 10°, and leans harder on stance feedback. The
`walk_backward` stage asks for 0.15–0.55 m/s, where it used to ask for 0.1–0.35.
The previous set is in `data/gait_params_v3.json`.

The policy then used the backward walk for forward goals too: it was the better
stepping engine at moderate speed, and the policy steered forward with its own
foot targets. So the forward walk was retuned alone as well (`--space fwd`,
40 generations, on forward, half forward, forward-right, forward while turning
and the two stress runs). Full forward went from −0.16–0.59 of the asked speed,
with all three 285 kg bodies falling, to 0.54–0.83 with none falling. Over the
whole table, 118 of 126 runs stay up, where 116 did. The tuned forward walk also
holds the trunk leaned back about 10° and places its feet with a stronger gain
(0.29 against 0.21). Using the backward set for every direction instead was
tried and rejected: half forward got better, but strafing, turning and the
stress runs fell (80 of 126 runs up). The set before this is in
`data/gait_params_v4.json`.

**Hip height** (`sumo/posture.py`; `walk_lab.py --height`, the panel's
POSTURE slider). For a crouch-walking rung: how far does the cycle carry a
wrestler whose hips are held lower (or higher) than the neutral stance? The hip
height is the gait's fourth input, next to forward, left and turn: the action's
`A_HEIGHT` (1 + 0.4 x it, x standing), which the slider sets exactly as a policy
does. The gait ramps to it at 0.3 /s (`gait.HEIGHT_RATE`) and adds the crouch
posture for that height (foot, head and hand targets, pelvis pitch, foot pitch,
gaze; `posture.table_posture`) on top of the action, and its upright helper holds
the posture's trunk lean. The postures come from `data/crouch_postures.json`
`per_body` (`build_crouch_table.py --grid 5`): each of the 5x5 lab bodies' own
solve, any other body taking the nearest one's. (An average of three bodies'
solves, used before, was nobody's posture: the lab's crouched walk survived 4 of
350 runs at 0.85 on it against 145 on each body's own.) Findings (median body unless said):
* Just drawing the feet up fails past ~0.85: with the feet under the hips the
  shins lean forward, the ankle hits its 0.5 rad dorsiflexion stop, and the
  body sits back over its heels. A crouch needs the feet ahead of the hips and
  the trunk leaning forward (56 deg of chest tilt at 0.8, 72 deg at 0.7), and
  the centre of mass over the ankle joints, not mid-sole: the PD only makes
  ankle torque by giving way, so a centre of mass held well forward of the
  ankles creeps on and topples.
* Standing crouched also needs the stance-leg weight support (the PD's gravity
  term holds the legs up as if hanging, so loaded bent legs sag), which the
  cycle switches off at a zero command. With `helpers_idle=1` (the panel's
  "helpers while standing") the median body holds 0.95 down to 0.6 standing
  still; without it, only 0.95.
* Walking crouched mostly falls: at 0.9 and below nearly every command goes
  down within 1-4 s on every body in the 3x3 grid. Each single-support phase
  sags the stance leg (hips 0.87 -> 0.73 in one step for the median at 0.85,
  the knee near its extension cap), the pelvis rolls backward and the body
  falls back over its heels. No single cycle parameter fixes it; a
  suriashi-like setting (low lift, short swing, quick cadence) stays up more
  often but barely moves. A short search (`tune_gait.py --grid 1 --height
  0.85,0.8 --fixed '{"helpers_idle": 1}'`, 8 generations of 8;
  `data/gait_params_crouch.json`) found a quicker, shorter-swing cycle (period
  0.58 s, swing 0.37, more sway, larger placement gains, upright helper nearly
  off) that keeps 4 of the 8 walking runs up, at 0.28 of the asked speed.
* The `crouch_walk` rung uses this tuning as its teacher. The crouched
  values (`*_low`, `data/gait_params.json`) blend in by the smoothed measured
  hip height, so a policy that drops its hips gets the crouched walk on its own.
  The upright helper's trunk lean comes from `data/crouch_postures.json`
  (`scripts/build_crouch_table.py`: the posture solves of three bodies,
  divided by body scale and averaged). The rung's walking starts use the same
  table to lower the hips first. Below 0.82 they only crouch and hand over
  standing still, because the scripted crouched walk falls within a second or
  two there.
* Higher than neutral is out of reach: straight legs give ~1.01, and the soles
  are rigid boxes, so going up on the toes means standing on the front edge
  of the box with no ankle authority. A toe segment would be needed.

## Curriculum (`sumo/stages.py`)

| # | stage | start | goal |
|---|---|---|---|
| 1 | `stand` | upright | Stay up for 30 s with only the soles touching. |
| 2 | `shikiri_rise` | shikiri crouch, fists down (half the episodes start part-way up) | Rise in a controlled way and hold. Fists may rest on the clay until they have been lifted for 0.25 s (at most 3 s); after that a hand touch is a fall. Upward centre-of-mass speed above 1 m/s and having both feet off the ground are penalised, so leaping up doesn't pay. |
| 3 | `stand_perturbed` | low crouch | Stand and survive random short shoves and long pushes on random bodies. |
| 4 | `walk_forward` | upright | Track a forward speed with the chest facing forward. |
| 5 | `walk_backward` | | Same, backward. |
| 6 | `strafe` | | Same, sideways (random direction). |
| 7 | `walk_perturbed` | | Forward, backward or sideways (picked per episode) while being shoved, at 60% of `stand_perturbed`'s push strength. Its *push dial* runs 40% -> 60% with the rung's adaptive difficulty. |
| 8 | `crouch_walk` | upright | The same mix (forward, backward, sideways, standing still, shoves in half the episodes) at a commanded hip height, 0.65 to 1.03 x standing (`HEIGHT_OBS`, two observation inputs). Pays for holding the height and for the head staying centred over the feet side to side; deeper is slower. Training widens the depth from 0.9 to 0.65 over the rung's first 15M steps. |
| 9 | `harder_perturbed` | upright | `crouch_walk` with stronger shoves (push dial 60% -> 80%) in 85% of the episodes, and a higher gate (0.75 kept up on every eval body, 20 episodes each). |
| 10 | `goto_facing` | | Reach a goal point with the chest facing a given direction. |
| 11 | `goto_gaze` (removed 2026-11-24) | | Reach a goal point while looking at a 3-D point. |
| 12 | `mannequin_push_over` | a mannequin in front: wrestler B holding a stiff standing pose, kept up by a capped righting force (`MannequinStage`) | Topple it onto its back. |
| 13 | `mannequin_pull_over` | | Topple it onto its face. Needs grip. |
| 14 | `mannequin_mixed` | | Commanded per episode: push over, pull over, or push out of the ring (in push-out episodes its soles are slippery and it is harder to topple). |
| 15 | `static_opponent` | facing a frozen `stand_perturbed` policy | Make it lose (non-sole touch or ring-out). Small penalty for not facing them. |
| 16 | `sumo` | both in shikiri | Self-play against a pool of past snapshots. |

The mannequin rungs (retired 2026-11-19, with the box, and removed from `stages.py`) replaced a 90 kg box (`box_*`): a box only ever lit its own observation inputs, which no bout uses, so nothing it taught reached the opponent inputs. A mannequin is a wrestler body, seen through the opponent block like a real opponent.

Losing, in every stage: any non-sole body part touches the floor. From the mannequin stages on, touching the floor outside the 4.55 m ring also loses.

## Wrestlers, tags and the league

Every rikishi has a **height** and a **weight**, drawn from a bell curve fitted to modern makuuchi (`PopulationConfig` in `config.py`: 168 / 184 / 204 cm and 97 / 160 / 285 kg as min / median / max, at ±3σ, height and weight correlated at 0.5). Body size changes the physics directly. Segment lengths follow height. Thickness follows weight: `build` runs linearly from 0 at the lightest rikishi to 1 at the heaviest, and each collider's radius is interpolated between a lean and a massive shape (`BUILD_LEAN` / `BUILD_MASSIVE` in `body.py`). Belly, hips and thighs grow most, the belly also pushes forward, the shoulders splay so the arms clear it, and forearms, shins and feet barely change. Mass shares per segment stay fixed. Strength scales with (mass × height)^0.85 relative to the 1.80 m / 130 kg default body, which keeps its old uniform shape.

**Tags** live in `data/tags/<id>.json`. Each has two effects (`roster.tag_effects`), each an `effect` (a group of Modifiers fields, `athlete.EFFECTS`) and a `value` that multiplies them by (1 + value); a positive value always helps the owner:
* **independent**: what the tag *means* (Deep Lungs: stamina recovers faster). Set by hand; nothing in the code changes it.
* **dependent**: a related secondary effect on another stat (Deep Lungs: comes to the tachiai short of breath), with a `range`. The Tag Tinkerer moves its value, either way, to keep the tag close to even. `dependent_note` says how it reads.

The pairings and their reasons are in `docs/tag_effects.md`. Some dependents only cut one way (start stamina can't go above full, and foot / touch feel only add noise below 1), so their ranges stop at 0.

* **Height buckets** (Stunted, Short, Medium, Tall, Towering, split at z = ±0.5 and ±1.5) scale every joint's strength. **Weight buckets** (Lean, Light, Medium, Heavy, Massive) scale the body-stamina pool. All start at +0%.
* **Special tags** (18): Sweaty, Buff Arms, Buff Legs, Calloused Hands, Calloused Feet, Intimidating Glare, Iron Grip, Thick Skull, Thick Hide, Deep Lungs, Barrel Core, Explosive, plus six that reshape the body or the muscles: Low Centre (mass moved into the hips and thighs), Long Reach (longer arms), Leggy (longer thighs and shins), Supple (wider spine, neck and hip range), Twitchy (faster muscle activation and a bit faster contraction; its dependent is joint endurance) and Diesel (strength builds over 4 s to above normal; its dependent is the strength at the tachiai). Their independent values are guesses. With n special tags there are n(n−1)/2 distinct pairs, so 42 unique pairs need at least 10 tags (45 pairs). The roster uses each of the first twelve 5 times and each of the newer six 4 times (84 slots don't split evenly over 18). The newer six were swapped in for a tag the wrestler's shikona doesn't come from, leaning toward bodies they suit (Long Reach and Leggy on taller wrestlers, Low Centre and Diesel on heavier ones, Supple and Twitchy on lighter ones). They enter the observation as their own block at the very end (env.TRAIT_OBS), so older policies still load. The dependents' newer fields (start stamina, pain tolerance, foot feel, touch feel, joint endurance, tachiai strength, dominant and off arm) are one more block (env.LATE_OBS). The opponent's modifiers follow, last of the actor's inputs: the public ones, what scouting would tell (env "opp_body", athlete.OPP_PUBLIC_FIELDS), and the private ones (stamina, recovery, pain, feel) for the critic only (env "opp_priv").

Tag ids don't appear in the observation (their Modifiers do), so every policy stays loadable on any body.

**Pipeline**

```bash
# 1. train the untagged median wrestler (184 cm, 160 kg) through the curriculum
.venv/bin/python scripts/train.py --stage stand --wrestler median --run-name median_stand ...
#    ... continue each stage with --wrestler median, ending at --stage sumo --self-play (say runs/median_sumo)

# 2. the Tag Tinkerer balances the tags during the sumo rung (ladder.py, after every chunk) and
#    freezes when it passes; by hand (bouts between random tagged wrestlers, all driven by that policy):
.venv/bin/python scripts/tinker.py --policy runs/median_sumo/best.zip
.venv/bin/python scripts/tinker.py --status
.venv/bin/python scripts/tinker.py --freeze "ready for honbasho"   # or --unfreeze

# 3. create the 42 makuuchi wrestlers (sizes, skin tone, unique special pairs, stables, monikers)
.venv/bin/python scripts/make_roster.py --seed 7
.venv/bin/python scripts/make_roster.py --show

# 4. run honbasho, every wrestler on the one policy (docs/strategies.md section 2); the banzuke
#    carries over from one basho to the next
.venv/bin/python scripts/honbasho.py --policy runs/median_sumo/best.zip --count 3 --replays replays/
```

**Balancing** (the Tag Tinkerer, `sumo/tinkerer.py`; the sumo rung's `tinker` key in `ladder.py`, or `scripts/tinker.py`): after each sumo chunk, a round of 600 bouts between random test wrestlers, both sides driven by the learner's latest policy. Each test wrestler gets a size (from a uniformly drawn height or weight bucket), two random special tags (none for 15% of them) and a handedness. One ridge logistic regression over this round's bouts and the last three rounds' (each older round weighted half) explains every result from the difference in tags between the two sides, so each tag's coefficient is its own effect against a wrestler without it, its partner tag held equal. The medium height and weight buckets are the baseline the other buckets are measured against.
* A tag that wins more than 53% (or under 47%) against the baseline, more than 1.5 standard errors from even, has its dependent value moved by range width × (0.5 − win chance), at most 10% of the width per round, within its range.
* Pinned against an end of its range for 3 rounds in a row, it is reported as a **WALL** in `runs/ladder.log`, with the value its history points at: widen the range, or make the independent effect less potent.
* It freezes when the sumo rung passes (`data/tinkerer.json`: `frozen`, the round count and the stored bouts), so the honbasho wrestle with fixed traits. Each tag's `balance` keeps its latest estimate and a history of moves.

**Stables** (`data/stables/`) set the belt colour and the theme words for monikers, which combine an epithet (from the wrestler's own tags, their stable, or a general pool) with a stable noun: *Fearsome Wraith*, *Salty Ocean*, *Ashen Mountain*. The roster is split evenly across however many stable files exist. Seven stables give 7 × 6; delete one for 6 × 7.

**Honbasho** (`honbasho.py`): the first banzuke is alphabetical (each wrestler file's `rank`, which is the only record of the banzuke). After that:
* **Bouts:** 15 days. Days 1–10 pair wrestlers close in rank, and days 11–15 pair similar records. Nobody fights a stablemate or meets the same opponent twice. A time-out is refought twice and then stands as a hikiwake.
* **Yusho:** most wins takes it, and ties go to a playoff.
* **Movement:** each net win moves a wrestler 1.5 banzuke slots.
* **Ozeki:** promoted from Sekiwake or Komusubi with 33 wins over three basho and 10 in the latest one. A losing record makes an Ozeki kadoban, and a second one in a row demotes them.
* **Yokozuna:** two consecutive yusho as Ozeki. A Yokozuna is never demoted.

Results go to `data/honbasho/basho_NNN.json` and each wrestler's `history`.

## Results so far

**Stage 1 (`stand`) is trained.** The run used 12 workers for about 15 minutes, 2M steps.

| steps | mean episode length (of 1500) |
|---|---|
| 250k | 114 |
| 1M | 911 |
| 2M | 1467 |

The deterministic policy stands for the full 30 s in 6/6 evaluation episodes.

**`stand_v2`** fine-tuned it for 2M more steps with the head-steadiness penalty. Median head acceleration fell from 5.0 to 0.12 m/s² (p95 from 10.4 to 0.7), still standing 5/5 × 30 s. That policy is `runs/stand_v2/best.zip`, and its replay is `replays/stand_v2.json`. The next step is `--stage shikiri_rise --init runs/stand_v2/best.zip`.

## Performance and scaling

* **Current speed.** About 1,100 env steps/s per process for one wrestler and about 580 for two. With 10 workers on the laptop that's about 2,000 steps/s including PPO updates. Python is the bottleneck, not MuJoCo.
* **Speeding up on the same CPU.** Move `Wrestler.plan`/`compute_torque` and the muscle model to numba or C. Their math is plain vector algebra.
* **The GPU path (2070).** Port the env to MJX/JAX, with the IK done as a few batched Jacobian iterations. That allows thousands of parallel envs, but it's a separate port.

## Known limitations / next steps

* Action 0 holds the neutral stance, but it's an unstable "statue": with no balance feedback it tips over after a few seconds. Balancing is the policy's job.
* The mannequin and opponent stages are implemented but have not been trained yet. Their reward weights are first guesses.
* Self-play uses a snapshot pool sampled with a bias toward recent snapshots. There's no Elo tracking yet.
* The ankle dorsiflexion limit is 0.5 rad, which is realistic. Deep crouches therefore need a forward trunk lean, or the wrestler tips backward.
