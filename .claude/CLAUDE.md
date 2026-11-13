# sumo-sim notes for Claude

## Commands for the user: PowerShell on Windows

On the Windows machine the user's terminal is PowerShell. Any command you hand
the user to run there must be PowerShell syntax (`& "C:\path with spaces\x.exe"`,
`F:\` paths, `.venv\Scripts\python.exe`, `$env:X = ...`, `;` not `&&`), in a
`powershell` code block. Your own Bash tool runs Git Bash, so keep its `/f/...`
paths to your own tool calls and translate before showing a command. On Linux
(the user's Ubuntu machines), bash as usual.

## Terminology

`docs/glossary.md` defines the training words (stage, rung, ladder climb, run,
chunk, gate, episode, step, footstep, difficulty, ...). Use them as defined
there: a foot's step is a "footstep", a dial a rung turns up is a "difficulty",
one `ladder.py` invocation is a "ladder climb".

## Running the Godot viewer on Windows

The Godot builds in `F:\godot\Godot_v4.7.2_release\` are export templates and refuse
`--path`. Use the Steam editor binary instead (PowerShell):

```powershell
& "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" --path F:\godot\sumo-sim\godot_viewer -- --live
```

Viewer flags go after `--`, e.g. `-- --replay=F:\abs\path.json`, or
`-- --replay=... --shot=F:\abs\out.png [--at=S]` to save one frame and quit (handy
for checking viewer changes). Place the camera with `--yaw=RAD --pitch=RAD --dist=M`,
and `--look=X,Y,Z` fixes its target (follow off). The sagari (`sagari.gd`) can be
torn off for a shot with `--tear-sagari=S` (X in the viewer), and drawn stiff or as
ropes with `--sagari=stiff|rope|mixed` (Z cycles). From Git Bash, the same path is
`"/f/Program Files (x86)/SteamLibrary/steamapps/common/Godot Engine/godot.windows.opt.tools.64.exe"`.

The kimarite museum is a second scene in the same project: append
`res://kimarite_museum.tscn` after `--path ...`, e.g.
`-- --kimarite=yorikiri --shot=F:\abs\out.png` for one still, or
`-- --sheet=F:\abs\dir [--only=a,b]` for a front + side still of each pose.

The hit lab, `res://hit_lab.tscn`, is one wrestler seen face on taking a
scripted run of blows (`hit_lab.gd` SCRIPT), for checking hit effects
(`hit_fx.gd`, `nosebleed.gd`): `-- --shot=F:\abs\out.png --at=9 [--cam=face|front|three_quarter] [--wrestler=ID]`;
add `--tilt=ROLL,PITCH [--tilt-at=S]` (degrees, about the head) to see blood follow gravity.

The makuuchi dohyo-iri, `res://makuuchi_dohyo_iri.tscn`, shows each side (east,
then west) in kesho-mawashi (`kesho_mawashi.gd`, `kesho.gdshader`) standing round
the dohyo while the camera circles once. It emits `finished` after both sides and
loops when run on its own. For a still: `-- --shot=F:\abs\out.png [--at=S]
[--side=east|west] [--view=DEG] [--back=M]`; `-- --orbit=2` runs it fast.
Shikona kanji come from `data/kanji.json` (`shikona_kanji` in each wrestler file).

The walk lab is another scene: `res://walk_lab.tscn`. It needs the Python side
(`scripts/walk_lab.py --serve`), which the scene starts itself from `.venv` if
nothing is listening on port 8765, and stops on exit. For a still:
`-- --shot=F:\abs\out.png --at=5 --cmd=1,0 [--grid=3]`; add
`--height=0.8 --params=helpers_idle=1` for a crouch. Headless checks of the
gait don't need Godot: `.venv\Scripts\python.exe scripts\walk_lab.py --eval`
(`--height 0.9,0.8 --set helpers_idle=1` for crouched).
The forward and backward walks each have their own parameters (`GaitParams.*_fwd`
/ `*_back`); retune one alone, leaving every other walk untouched, with
`scripts\tune_gait.py --space fwd` (or `back`).
`tune_gait.py` has modes (docstring has the details): `tune` (pycma CMA-ES; ends a run on
convergence/`--patience`, `--restarts N` for BIPOP restarts, `--minutes`/`--max-evals` bound it),
`screen` (Latin-hypercube map → CSV, parameter-importance report, `*_starts.json` for
`tune --starts`), `rescore` (does the cheap ranking hold at full fidelity?) and `probe
--param NAME` (one-parameter sweep). `--fidelity cheap` (middle body, 5 s) is for quick
probes and never writes `data/gait_params.json` by default.

The hair lab, `res://hair_lab.tscn`, is one wrestler seen from behind wearing
body hair (`body_hair.gd`: two patches on the upper back and one on each upper
arm, in a style from `assets/body_hair/<style>.png`: straight, curly, ...): `-- --shot=F:\abs\out.png [--cam=back|high|three_quarter|side]
[--wrestler=ID] [--hair=STYLE|none] [--amount=A]` (amount scales the patches). Each wrestler starts in their roster style (`"body_hair"` in their
data file, absent for none; `roster.assign_body_hair` deals them out); H cycles the styles, then none.

The pose library, `res://pose_library.tscn`, shows the stat-card portrait poses
(`poses.gd`) on roster wrestlers. Dragging a hand, foot or the belt poses them by IK,
and letting go (or Save) rewrites the `POSES` block of `poses.gd`: `-- --shot=F:\abs\out.png [--mode=pose|poses|roster]
[--pose=NAME] [--wrestler=ID] [--flip]`. Card poses are picked per side (id + "a_"/"b_")
unless the wrestler's roster file sets `"pose"`, so one wrestler can show two.
