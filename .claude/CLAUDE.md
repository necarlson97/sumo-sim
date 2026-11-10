# sumo-sim notes for Claude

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
