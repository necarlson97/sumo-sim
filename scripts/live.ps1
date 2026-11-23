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
    if ($p -and -not $p.HasExited) {
        try { Stop-Process -Id $p.Id -Force -ErrorAction Stop } catch { }
    }
}

function Read-Key {
    # Non-blocking: returns a lowercase char, or $null if nothing was pressed.
    if ([Console]::KeyAvailable) { return ([string][Console]::ReadKey($true).KeyChar).ToLower() }
    return $null
}

if (-not (Test-Path $Python)) { throw "No venv python at $Python" }
if (-not $NoViewer -and -not (Test-Path $Godot)) { throw "Godot not found at $Godot (pass -Godot <path>)" }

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
