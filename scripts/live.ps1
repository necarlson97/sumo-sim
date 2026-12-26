<#
.SYNOPSIS
  Run scripts\live.py (restarting it if it dies) plus the Godot viewer in --live mode.

.DESCRIPTION
  live.py sometimes dies on a load error while the ladder rewrites run files.
  This keeps it alive: on exit it waits and restarts, up to -MaxTries times in a
  row. A run that lasts -HealthySeconds counts as a success and resets the count.

  The viewer is launched alongside. Close it whenever you like; you'll be asked
  whether to bring it back. Keys while running:
    v  open another viewer        r  restart live.py now
    q  quit (stops live.py and any viewers)

  The same restarts can be asked from outside (scripts\live_restart.py, for Claude's tools,
  which can't type into this window): a request file replays\live_restart.txt holding
  "live", "viewer" or "both", which this loop acts on within a quarter second and then
  answers in replays\live_restart.done ("<request> <time>: <what it did>").

  Any extra arguments go straight to live.py, e.g.
    powershell -ExecutionPolicy Bypass -File scripts\live.ps1 --which latest --interval 20
  Without --run, live.py follows a running ladder, else whichever run saved a policy last,
  ladder or not (a one-off like scripts\step_apart.py's); --run NAME pins one.
#>
param(
    [int]$MaxTries = 5,
    [int]$HealthySeconds = 60,
    [int]$RetryDelay = 5,
    [string]$Godot = "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe",
    [switch]$NoViewer,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$LiveArgs
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$ViewerDir = Join-Path $Root "godot_viewer"
$RestartReq = Join-Path $Root "replays\live_restart.txt"    # scripts\live_restart.py's request
$RestartDone = Join-Path $Root "replays\live_restart.done"  # ... and this loop's answer

function Say([string]$msg, [string]$color = "Cyan") {
    Write-Host ("[{0:HH:mm:ss}] {1}" -f (Get-Date), $msg) -ForegroundColor $color
}

function Start-Live {
    $argList = @("-u", "`"$Root\scripts\live.py`"") + @($LiveArgs | Where-Object { $_ })
    $p = Start-Process -FilePath $Python -ArgumentList $argList -WorkingDirectory $Root `
        -NoNewWindow -PassThru
    $null = $p.Handle   # keep a handle so ExitCode is readable after exit
    Say "live.py started (pid $($p.Id))"
    return $p
}

function Start-Viewer {
    # --screen 3: the left display (Godot's numbering). The live viewer is supposed to sit on
    # the left; most other Godot launches go on the right (--screen 0). See .claude/CLAUDE.md.
    $p = Start-Process -FilePath $Godot -ArgumentList @("--screen", "3", "--path", "`"$ViewerDir`"", "--", "--live") `
        -WorkingDirectory $ViewerDir -PassThru
    Say "viewer started (pid $($p.Id))" "Green"
    return $p
}

function Stop-Proc($p) {
    # The whole tree: .venv's python.exe is a launcher whose child is the real live.py (and its workers),
    # which Stop-Process on the launcher alone left running.
    if ($p -and -not $p.HasExited) {
        try { $null = & taskkill.exe /PID $p.Id /T /F 2>&1 } catch { }
        if (-not $p.HasExited) { try { Stop-Process -Id $p.Id -Force -ErrorAction Stop } catch { } }
    }
}

function Read-Key {
    # Non-blocking: returns a lowercase char, or $null if nothing was pressed.
    # (No console, or input redirected: no keys; scripts\live_restart.py's requests still work.)
    try {
        if ([Console]::KeyAvailable) { return ([string][Console]::ReadKey($true).KeyChar).ToLower() }
    } catch { }
    return $null
}

if (-not (Test-Path $Python)) { throw "No venv python at $Python" }
if (-not $NoViewer -and -not (Test-Path $Godot)) { throw "Godot not found at $Godot (pass -Godot <path>)" }
if (Test-Path $RestartReq) { Remove-Item $RestartReq -Force }   # (a stale request from before this start)

$live = Start-Live
$liveStarted = Get-Date
$tries = 0
$retryAt = $null                   # when set, live.py is down and will restart at this time
$viewers = New-Object System.Collections.ArrayList
$askViewer = $false                # waiting on the "restart viewer?" answer
if (-not $NoViewer) { [void]$viewers.Add((Start-Viewer)) }

Say "keys: [v] new viewer  [r] restart live.py  [q] quit" "DarkGray"

try {
    while ($true) {
        # --- live.py supervision ---------------------------------------------------
        if ($live -and $live.HasExited) {
            $ran = ((Get-Date) - $liveStarted).TotalSeconds
            if ($ran -ge $HealthySeconds) { $tries = 0 }
            $tries++
            if ($tries -gt $MaxTries) {
                Say "live.py died $MaxTries times in a row; giving up on it (press r to try again)" "Red"
                $live = $null
            } else {
                $wait = $RetryDelay * $tries
                Say ("live.py exited with code {0} after {1:N0}s; restart {2}/{3} in {4}s" -f `
                    $live.ExitCode, $ran, $tries, $MaxTries, $wait) "Yellow"
                $retryAt = (Get-Date).AddSeconds($wait)
                $live = $null
            }
        }
        if ($retryAt -and (Get-Date) -ge $retryAt) {
            $retryAt = $null
            $live = Start-Live
            $liveStarted = Get-Date
        }

        # --- viewer supervision ----------------------------------------------------
        foreach ($v in @($viewers)) {
            if ($v.HasExited) { $viewers.Remove($v) }
        }
        if (-not $NoViewer -and $viewers.Count -eq 0 -and -not $askViewer) {
            $askViewer = $true
            Say "viewer closed. Restart viewer? (y/n)" "Green"
        }

        # --- restart requests (scripts\live_restart.py) ------------------------------
        if (Test-Path $RestartReq) {
            $req = ""
            try { $req = ([string](Get-Content $RestartReq -Raw -ErrorAction Stop)).Trim().ToLower() } catch { }
            try { Remove-Item $RestartReq -Force -ErrorAction Stop } catch { }
            $did = @()
            if ($req -eq "live" -or $req -eq "both") {
                Say "restarting live.py (asked from outside)" "Yellow"
                Stop-Proc $live
                $retryAt = $null
                $tries = 0
                $live = Start-Live
                $liveStarted = Get-Date
                $did += "live.py pid $($live.Id)"
            }
            if ($req -eq "viewer" -or $req -eq "both") {
                Say "restarting the viewer (asked from outside)" "Green"
                foreach ($v in @($viewers)) { Stop-Proc $v }
                $viewers.Clear()
                $askViewer = $false
                $NoViewer = $false
                $nv = Start-Viewer
                [void]$viewers.Add($nv)
                $did += "viewer pid $($nv.Id)"
            }
            if ($did.Count -eq 0) { $did = @("unknown request '$req': nothing done") }
            Set-Content -Path $RestartDone -Value ("{0} {1:yyyy-MM-dd HH:mm:ss}: {2}" -f $req, (Get-Date), ($did -join ", ")) -Encoding ascii
        }

        # --- keys -------------------------------------------------------------------
        $k = Read-Key
        if ($k) {
            if ($askViewer -and ($k -eq "y" -or $k -eq "v")) {
                $askViewer = $false
                [void]$viewers.Add((Start-Viewer))
            } elseif ($askViewer -and $k -eq "n") {
                $askViewer = $false
                $NoViewer = $true    # stop asking; 'v' still opens one
                Say "ok, no viewer (press v to open one)" "DarkGray"
            } elseif ($k -eq "v") {
                $NoViewer = $false
                [void]$viewers.Add((Start-Viewer))
            } elseif ($k -eq "r") {
                Say "restarting live.py" "Yellow"
                Stop-Proc $live
                $retryAt = $null
                $tries = 0
                $live = Start-Live
                $liveStarted = Get-Date
            } elseif ($k -eq "q") {
                break
            }
        }

        Start-Sleep -Milliseconds 250
    }
} finally {
    Say "shutting down" "DarkGray"
    Stop-Proc $live
    foreach ($v in @($viewers)) { Stop-Proc $v }
}
