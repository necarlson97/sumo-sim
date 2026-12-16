# The pose follower's branch run (docs/ceremonies.md): trains the choreo stage in blocks, off the ladder,
# from the multi-expert student xF the first time and from its own latest.zip after.
#
#   powershell -ExecutionPolicy Bypass -File scripts\choreo.ps1 [-Steps 10e6] [-Run median_choreo] [-Procs 12]
#
# Give it the machine for a block (between A/B verdicts; the ladder stopped, ladder.log NOTE), not
# beside the ladder: both would run at half speed. Runs with the pose block in the observation
# ($SUMO_OBS_LAYOUT=v17_pose) until that layout becomes today's.
param(
    [double]$Steps = 10e6,
    [string]$Run = "median_choreo",
    [int]$Procs = 12,
    [string]$Init = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
$runDir = Join-Path $root "runs\$Run"
if (-not $Init) {
    $latest = Join-Path $runDir "latest.zip"
    $Init = if (Test-Path $latest) { $latest } else { Join-Path $root "runs\distil_v1\students\xF\latest.zip" }
}
# The ladder's body and switches (runs/ab_queue/switches.json, as runs/probe/open/ladder_switches.ps1 reads them):
# the branch must train on exactly the body the ladder does (2026-12-16: it had been left on the old one).
$lines = & $py (Join-Path $root "scripts\ab_queue.py") switches --env
if ($LASTEXITCODE -ne 0 -or -not $lines) { throw "could not read runs/ab_queue/switches.json" }
foreach ($l in $lines) { $k, $v = $l -split '=', 2; Set-Item -Path "env:$k" -Value $v }
Write-Host "switches: $($lines -join '; ')"
$env:SUMO_OBS_LAYOUT = "v17_pose"
Write-Host "choreo: $Steps steps into runs\$Run from $Init"
& $py (Join-Path $root "scripts\train.py") `
    --stage choreo --run-name $Run --steps $Steps --init $Init --n-envs $Procs `
    --rehearse "goto_facing,recover,crouch_walk" --rehearse-frac 0.25 `
    --dials "hand_hold=1:-1,amp=0.3:1,lift=0.05:1,speed=0.5:1,body=1:1" `
    --difficulty-up 0.6 --difficulty-down 0.3 `
    --imitate 1.0 --mirror 1.0 --mirror-ramp 2000000 --kl-lr 0.01 --min-log-std -2.303 `
    --obs-window 1e9 --obs-count 1e9
