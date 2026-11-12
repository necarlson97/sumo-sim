# sumo-sim notes for Claude

## Commands for the user: PowerShell on Windows

On the Windows machine the user's terminal is PowerShell. Any command you hand
the user to run there must be PowerShell syntax (`& "C:\path with spaces\x.exe"`,
`F:\` paths, `.venv\Scripts\python.exe`, `$env:X = ...`, `;` not `&&`), in a
`powershell` code block. Your own Bash tool runs Git Bash, so keep its `/f/...`
paths to your own tool calls and translate before showing a command. On Linux
(the user's Ubuntu machines), bash as usual.

## Running the Godot viewer on Windows

The Godot builds in `F:\godot\Godot_v4.7.2_release\` are export templates and refuse
`--path`. Use the Steam editor binary instead (PowerShell):

```powershell
& "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" --path F:\godot\sumo-sim\godot_viewer -- --live
```

Viewer flags go after `--`, e.g. `-- --replay=F:\abs\path.json`, or
`-- --replay=... --shot=F:\abs\out.png [--at=S]` to save one frame and quit (handy
for checking viewer changes). From Git Bash, the same path is
`"/f/Program Files (x86)/SteamLibrary/steamapps/common/Godot Engine/godot.windows.opt.tools.64.exe"`.

The kimarite museum is a second scene in the same project: append
`res://kimarite_museum.tscn` after `--path ...`, e.g.
`-- --kimarite=yorikiri --shot=F:\abs\out.png` for one still, or
`-- --sheet=F:\abs\dir [--only=a,b]` for a front + side still of each pose.

The hit lab, `res://hit_lab.tscn`, is one wrestler seen face on taking a
scripted run of blows (`hit_lab.gd` SCRIPT), for checking hit effects
(`hit_fx.gd`, `nosebleed.gd`): `-- --shot=F:\abs\out.png --at=9 [--cam=face|front|three_quarter] [--wrestler=ID]`;
add `--tilt=ROLL,PITCH [--tilt-at=S]` (degrees, about the head) to see blood follow gravity.

The walk lab is a fourth scene: `res://walk_lab.tscn`. It needs the Python side
(`scripts/walk_lab.py --serve`), which the scene starts itself from `.venv` if
nothing is listening on port 8765, and stops on exit. For a still:
`-- --shot=F:\abs\out.png --at=5 --cmd=1,0 [--grid=3]`; add
`--height=0.8 --params=helpers_idle=1` for a crouch. Headless checks of the
gait don't need Godot: `.venv\Scripts\python.exe scripts\walk_lab.py --eval`
(`--height 0.9,0.8 --set helpers_idle=1` for crouched).
The forward and backward walks each have their own parameters (`GaitParams.*_fwd`
/ `*_back`); retune one alone, leaving every other walk untouched, with
`scripts\tune_gait.py --space fwd` (or `back`).
