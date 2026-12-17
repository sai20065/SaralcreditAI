# Watchdog for the public site. Run every minute by the "SaralcreditAI Watchdog" scheduled task.
#
# The main task ("SaralcreditAI Public") already re-fires every 5 minutes and the supervisor
# restarts a wedged server. This watchdog covers what those two cannot:
#   - the supervisor is dead: start it within a minute instead of waiting for the 5-minute trigger
#   - the server is alive but not answering, past the start-up grace period
#   - the server answers locally but the public address does not (tunnel stuck)
# Restart = kill the old tree and any worker still holding port 8088, then run the main task.
# Never `schtasks /End` (it leaves orphan workers). Log: munimai\_watchdog.log
$ErrorActionPreference = "Continue"
$root      = "D:\param shavak\project KS\munimai"
$log       = Join-Path $root "_watchdog.log"
$stateFile = Join-Path $root "_watchdog_state.json"
$taskName  = "SaralcreditAI Public"
$localUrl  = "http://127.0.0.1:8088/healthz"
$publicUrl = "https://saralcreditai.civicsortlabs.site/health"
$graceSec  = 240      # a fresh supervisor needs ~60-90 s before the server answers
$serverBootSec = 150  # longer than BOOT_WAIT_S in serve_public.py
$publicFailsToRestart = 3   # consecutive minutes of public failure while local is fine
$maxRestarts = 3      # per 30 minutes, so a real fault cannot cause a restart loop

function Write-Log($m) {
    if ((Test-Path $log) -and (Get-Item $log).Length -gt 1MB) { Move-Item $log "$log.old" -Force }
    "$(Get-Date -Format o)  $m" | Out-File -FilePath $log -Append -Encoding utf8
}
function Test-Url($u, $timeout) {
    try { return ((Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec $timeout).StatusCode -eq 200) }
    catch { return $false }
}
function Get-Supervisor {
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'autostart_public\.ps1' } |
        Select-Object -First 1
}
function Restart-Public($why) {
    Write-Log "RESTART: $why"
    $sup = Get-Supervisor
    if ($sup) { taskkill /F /T /PID $sup.ProcessId 2>&1 | Out-Null }
    Start-Sleep -Seconds 3
    # workers whose parent died can keep serving old code on :8088
    Get-NetTCPConnection -LocalPort 8088 -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { taskkill /F /T /PID $_.OwningProcess 2>&1 | Out-Null }
    Start-Sleep -Seconds 2
    schtasks /Run /TN $taskName 2>&1 | Out-Null
}

# state: consecutive public failures and recent restart times
$state = @{ publicFails = 0; restarts = @() }
if (Test-Path $stateFile) {
    try {
        $j = Get-Content $stateFile -Raw | ConvertFrom-Json
        $state.publicFails = [int]$j.publicFails
        $state.restarts = @($j.restarts | Where-Object { $_ })
    } catch {}
}
function Save-State { ($state | ConvertTo-Json) | Out-File $stateFile -Encoding utf8 }
$cut = (Get-Date).AddMinutes(-30)
$state.restarts = @($state.restarts | Where-Object { [datetime]$_ -gt $cut })
function Can-Restart { return ($state.restarts.Count -lt $maxRestarts) }
function Note-Restart { $state.restarts += (Get-Date).ToString("o"); $state.publicFails = 0 }

# Voice input (local Whisper on :8094). Optional: without it English falls back to Bhashini, so it is
# started here when missing and is never a reason to restart the site.
$voicePy = Join-Path $root "..\.venv-stt\Scripts\python.exe"
if ((Test-Path $voicePy) -and -not (Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -match 'stt_service\.py' })) {
    Write-Log "voice service not running; starting it"
    Start-Process $voicePy -ArgumentList "`"$root\stt\stt_service.py`"" -WorkingDirectory $root -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $root "_stt.log") -RedirectStandardError (Join-Path $root "_stt_err.log")
}

$sup = Get-Supervisor

# 1. supervisor is not running at all: start it right away
if (-not $sup) {
    if (Can-Restart) {
        Note-Restart
        Write-Log "supervisor not running; starting the main task"
        Get-NetTCPConnection -LocalPort 8088 -State Listen -ErrorAction SilentlyContinue |
            ForEach-Object { taskkill /F /T /PID $_.OwningProcess 2>&1 | Out-Null }
        schtasks /Run /TN $taskName 2>&1 | Out-Null
    } else { Write-Log "supervisor not running but restart limit reached; leaving it to the 5-minute trigger" }
    Save-State; exit 0
}

# a supervisor that has only just started is still booting: leave it alone
$age = ((Get-Date) - $sup.CreationDate).TotalSeconds
if ($age -lt $graceSec) { $state.publicFails = 0; Save-State; exit 0 }

# the supervisor also restarts the server on its own: leave a freshly started one time to come up
$srv = Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -match 'backend\.gateway:app.*--port 8088' } |
    Sort-Object CreationDate -Descending | Select-Object -First 1
if ($srv -and ((Get-Date) - $srv.CreationDate).TotalSeconds -lt $serverBootSec) { $state.publicFails = 0; Save-State; exit 0 }

# 2. local health, two tries
$localOk = (Test-Url $localUrl 8)
if (-not $localOk) { Start-Sleep -Seconds 10; $localOk = (Test-Url $localUrl 8) }
if (-not $localOk) {
    if (Can-Restart) { Note-Restart; Restart-Public "supervisor up for $([int]$age)s but the server does not answer on :8088" }
    else { Write-Log "server not answering and restart limit reached" }
    Save-State; exit 0
}

# 3. local is fine: check the public address (only blame the tunnel if the internet works)
if (Test-Url $publicUrl 15) { $state.publicFails = 0 }
else {
    $net = (Test-Url "https://www.cloudflare.com/cdn-cgi/trace" 10)
    if ($net) {
        $state.publicFails++
        Write-Log "public address failing ($($state.publicFails)/$publicFailsToRestart) while the server is healthy"
        if ($state.publicFails -ge $publicFailsToRestart) {
            if (Can-Restart) { Note-Restart; Restart-Public "public address down for $publicFailsToRestart checks, local fine (tunnel stuck)" }
            else { Write-Log "restart limit reached" }
        }
    } else { Write-Log "internet unreachable; not restarting" }
}
Save-State
