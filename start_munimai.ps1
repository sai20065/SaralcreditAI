#Requires -Version 5.1
<#
  Starts the two MunimAI services that run on THIS laptop:
    - the gateway (FastAPI/uvicorn on 127.0.0.1:8088) -- the chat/API/UI backend
    - the Whisper STT service (127.0.0.1:8094) -- local English voice transcription

  These do NOT auto-start on reboot or survive this laptop sleeping/restarting --
  that is a known gap (see docs/agent_governance.md "Known limits" and the plan's
  Addendum notes on demo-reliability). Run this script after every reboot, or
  whenever http://127.0.0.1:8088/ui/ stops responding.

  This script does NOT touch the supercomputer (Qwen boss, Gemma worker/math,
  embed-service) -- those are started separately over SSH and are expected to
  already be running; this script only checks that the gateway can SEE them via
  /sim/status, it does not start them.

  Usage:  powershell -ExecutionPolicy Bypass -File "D:\param shavak\project KS\start_munimai.ps1"
  Or from an existing PowerShell window:  & "D:\param shavak\project KS\start_munimai.ps1"
#>

$ErrorActionPreference = "Stop"
$root = "D:\param shavak\project KS"
$munimai = Join-Path $root "munimai"
$venvStt = Join-Path $root ".venv-stt\Scripts\python.exe"

function Test-Port($port) {
    return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function Wait-ForPort($port, $label, $maxSeconds = 30) {
    $waited = 0
    while (-not (Test-Port $port) -and $waited -lt $maxSeconds) {
        Start-Sleep -Seconds 2
        $waited += 2
    }
    if (Test-Port $port) {
        Write-Host "  [ok] $label is listening on port $port (took ${waited}s)" -ForegroundColor Green
        return $true
    } else {
        Write-Host "  [FAIL] $label did not start listening on port $port within ${maxSeconds}s" -ForegroundColor Red
        return $false
    }
}

Write-Host "=== MunimAI laptop-side startup ===" -ForegroundColor Cyan

# ---------------------------------------------------------------- gateway
Write-Host "`n[1/2] Gateway (chat + API + UI, port 8088)"
if (Test-Port 8088) {
    Write-Host "  already running, skipping" -ForegroundColor Yellow
} else {
    $null = Start-Process python `
        -ArgumentList '-m','uvicorn','backend.gateway:app','--host','127.0.0.1','--port','8088' `
        -WorkingDirectory $munimai `
        -RedirectStandardOutput (Join-Path $root "gateway.out.log") `
        -RedirectStandardError  (Join-Path $root "gateway.err.log") `
        -WindowStyle Hidden
    Wait-ForPort 8088 "Gateway" 30 | Out-Null
}

# ---------------------------------------------------------------- Whisper STT
Write-Host "`n[2/2] Whisper STT (English voice, port 8094)"
if (Test-Port 8094) {
    Write-Host "  already running, skipping" -ForegroundColor Yellow
} elseif (-not (Test-Path $venvStt)) {
    Write-Host "  [FAIL] STT venv not found at $venvStt -- see Addendum 9 setup notes" -ForegroundColor Red
} else {
    $null = Start-Process $venvStt `
        -ArgumentList ('"' + (Join-Path $munimai "stt\stt_service.py") + '"') `
        -WorkingDirectory $root `
        -RedirectStandardOutput (Join-Path $root "stt.out.log") `
        -RedirectStandardError  (Join-Path $root "stt.err.log") `
        -WindowStyle Hidden
    # first run can take longer (model load / first-time download)
    Wait-ForPort 8094 "Whisper STT" 45 | Out-Null
}

# ---------------------------------------------------------------- health check
Write-Host "`n=== Health check (/sim/status) ===" -ForegroundColor Cyan
Start-Sleep -Seconds 2
try {
    $status = (Invoke-WebRequest -Uri "http://127.0.0.1:8088/sim/status" -TimeoutSec 10 -UseBasicParsing).Content | ConvertFrom-Json
    foreach ($svc in @("boss", "worker", "stt", "math", "embed")) {
        $val = $status.$svc
        $color = if ($val) { "Green" } else { "Red" }
        $mark = if ($val) { "ok" } else { "DOWN" }
        Write-Host "  $svc : $mark" -ForegroundColor $color
    }
    if (-not $status.boss -or -not $status.worker -or -not $status.embed) {
        Write-Host "`n  NOTE: boss/worker/embed being down usually means the supercomputer side" -ForegroundColor Yellow
        Write-Host "        (Qwen/Gemma/embed-service) is not running or Tailscale is disconnected." -ForegroundColor Yellow
        Write-Host "        This script only starts the LAPTOP side; the supercomputer is separate." -ForegroundColor Yellow
    }
} catch {
    Write-Host "  [FAIL] Could not reach the gateway at all: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "  Check gateway.err.log for the startup error." -ForegroundColor Red
}

Write-Host "`n=== Done ===" -ForegroundColor Cyan
Write-Host "UI:     http://127.0.0.1:8088/ui/"
Write-Host "Status: http://127.0.0.1:8088/sim/status"
Write-Host "Logs:   $root\gateway.out.log / gateway.err.log / stt.out.log / stt.err.log"
