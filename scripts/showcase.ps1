<#
.SYNOPSIS
  The policy showcase: scripts\showcase.py --serve in this terminal, plus the Godot scene
  (res://policy_showcase.tscn) driving it.

.DESCRIPTION
  The scene can start the server itself, but then its output is only in
  runs\showcase_server.log. Here the server runs in this terminal, so a traceback shows
  where you can see it. The viewer opens once the server is listening (it would
  otherwise start a second server of its own). If the server dies while the viewer is
  open it is restarted (up to -MaxTries in a row; the viewer reconnects by itself).
  Closing the viewer stops the server too (it sends "quit").

  Keys while running:
    v  open the viewer again (restarting the server if needed)
    r  restart the server now
    q  quit (stops both)

  Examples:
    powershell -ExecutionPolicy Bypass -File scripts\showcase.ps1
    powershell -ExecutionPolicy Bypass -File scripts\showcase.ps1 -Mode rung -Run median_crouch_walk -Which latest
    powershell -ExecutionPolicy Bypass -File scripts\showcase.ps1 -Check     # headless drive, no viewer
    powershell -ExecutionPolicy Bypass -File scripts\showcase.ps1 -List      # the policies it can load
#>
param(
    [string]$Run = "",
    [ValidateSet("", "best", "latest")][string]$Which = "",
    [string]$Stage = "",
    [ValidateSet("play", "rung")][string]$Mode = "play",   # play: like a game character; rung: its stage's command
    [int]$Port = 8766,
    [int]$Screen = 0,              # Godot's display number (.claude/CLAUDE.md): 0 right, 2 middle, 3 left
    [int]$MaxTries = 3,
    [int]$StartTimeout = 180,      # s to wait for the server to listen
    [switch]$Check,
    [switch]$List,
    [switch]$NoViewer,
    [string]$Godot = "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe"
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Script = Join-Path $Root "scripts\showcase.py"
$ViewerDir = Join-Path $Root "godot_viewer"

function Say([string]$msg, [string]$color = "Cyan") {
    Write-Host ("[{0:HH:mm:ss}] {1}" -f (Get-Date), $msg) -ForegroundColor $color
}

if (-not (Test-Path $Python)) { throw "No venv python at $Python" }

# policy picks, shared by the server and the viewer (the viewer passes them on only when it
# starts a server itself, so here they matter for the server)
$pick = @()
if ($Run) { $pick += @("--run", $Run) }
if ($Which) { $pick += @("--which", $Which) }
if ($Stage) { $pick += @("--stage", $Stage) }
$pick += @("--mode", $Mode)

if ($List -or $Check) {
    $mode = if ($List) { "--list" } else { "--check" }
    & $Python -u $Script $mode @pick
    exit $LASTEXITCODE
}
if (-not $NoViewer -and -not (Test-Path $Godot)) { throw "Godot not found at $Godot (pass -Godot <path>)" }

function Get-Listener {
    Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
}

function Stop-Proc($p) {
    if ($p -and -not $p.HasExited) {
        try { Stop-Process -Id $p.Id -Force -ErrorAction Stop } catch { }
    }
}

function Clear-Port {
    # a showcase server left over from an earlier session holds the port: stop it
    $l = Get-Listener
    if (-not $l) { return }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $($l.OwningProcess)" -ErrorAction SilentlyContinue
    if ($proc -and $proc.CommandLine -like "*showcase.py*") {
        Say "stopping a leftover showcase server (pid $($l.OwningProcess))" "Yellow"
        Stop-Process -Id $l.OwningProcess -Force
        Start-Sleep -Milliseconds 500
    } else {
        $who = if ($proc) { $proc.CommandLine } else { "pid $($l.OwningProcess)" }
        throw "port $Port is taken by something else: $who (pass -Port N)"
    }
}

function Start-Server {
    Clear-Port
    $argList = @("-u", "`"$Script`"", "--serve", "--port", "$Port") + $pick
    $p = Start-Process -FilePath $Python -ArgumentList $argList -WorkingDirectory $Root -NoNewWindow -PassThru
    $null = $p.Handle   # keep a handle so ExitCode is readable after exit
    Say "showcase.py --serve started (pid $($p.Id)); loading the policy ..."
    $t0 = Get-Date
    while (-not (Get-Listener)) {
        if ($p.HasExited) {
            Say "showcase.py exited with code $($p.ExitCode) before listening (its output is above)" "Red"
            return $null
        }
        if (((Get-Date) - $t0).TotalSeconds -gt $StartTimeout) {
            Say "showcase.py isn't listening after $StartTimeout s; stopping it" "Red"
            Stop-Proc $p
            return $null
        }
        Start-Sleep -Milliseconds 250
    }
    Say ("listening on port {0} after {1:N1} s" -f $Port, ((Get-Date) - $t0).TotalSeconds) "Green"
    return $p
}

function Start-Viewer {
    $a = @("--screen", "$Screen", "--path", "`"$ViewerDir`"", "res://policy_showcase.tscn", "--", "--port=$Port")
    $p = Start-Process -FilePath $Godot -ArgumentList $a -WorkingDirectory $ViewerDir -PassThru
    Say "viewer started (pid $($p.Id))" "Green"
    return $p
}

function Read-Key {
    try {
        if ([Console]::KeyAvailable) { return ([string][Console]::ReadKey($true).KeyChar).ToLower() }
    } catch { }     # no console input (run from a script): no keys, the viewer's close ends it
    return $null
}

$server = Start-Server
if (-not $server) { exit 1 }
$viewer = if ($NoViewer) { $null } else { Start-Viewer }
$tries = 0
$started = Get-Date
Say "keys: [v] viewer  [r] restart server  [q] quit" "DarkGray"

try {
    while ($true) {
        $viewerUp = $viewer -and -not $viewer.HasExited
        if ($viewer -and $viewer.HasExited) {
            Say "viewer closed; press v to open it again, q to quit" "DarkGray"
            $viewer = $null
            Stop-Proc $server         # it quits on the viewer's "quit"; make sure
            $server = $null
        }
        if ($server -and $server.HasExited) {
            $code = $server.ExitCode
            $server = $null
            if ($viewerUp -or $NoViewer) {
                if (((Get-Date) - $started).TotalSeconds -gt 60) { $tries = 0 }
                $tries++
                if ($tries -gt $MaxTries) {
                    Say "showcase.py died $MaxTries times in a row; press r to try again" "Red"
                } else {
                    Say "showcase.py exited with code $code; restarting ($tries/$MaxTries)" "Yellow"
                    $server = Start-Server
                    $started = Get-Date
                }
            }
        }

        $k = Read-Key
        if ($k -eq "q") { break }
        if ($k -eq "r") {
            Say "restarting showcase.py" "Yellow"
            Stop-Proc $server
            $tries = 0
            $server = Start-Server
            $started = Get-Date
        }
        if ($k -eq "v") {
            if (-not $server) { $server = Start-Server; $started = Get-Date }
            if ($server -and -not ($viewer -and -not $viewer.HasExited)) { $viewer = Start-Viewer }
        }
        Start-Sleep -Milliseconds 250
    }
} finally {
    Say "shutting down" "DarkGray"
    Stop-Proc $viewer
    Stop-Proc $server
}
