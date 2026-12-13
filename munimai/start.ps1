# Starts everything the app needs on this laptop: the voice service (its own window) and the app.
#   .\start.ps1          Lyzr off, spends no credits
#   .\start.ps1 -Lyzr    Lyzr on, every Lyzr answer spends credits
param([switch]$Lyzr, [int]$Port = 8088)

Set-Location $PSScriptRoot
$env:PYTHONUTF8 = "1"
$env:LYZR_CHAT = if ($Lyzr) { "1" } else { "0" }
$env:LYZR_ADVISORS = if ($Lyzr) { "1" } else { "0" }   # scheme matcher, document coach, bank-question reviewer, repayment planner

function Test-Listening($p) { [bool](Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue) }

if (Test-Listening $Port) {
    Write-Host "Something is already running on port $Port. Close that window first, then run this again." -ForegroundColor Yellow
    exit 1
}
$voice = Join-Path $PSScriptRoot "..\.venv-stt\Scripts\python.exe"
if (-not (Test-Listening 8094) -and (Test-Path $voice)) {
    Start-Process $voice -ArgumentList "`"$(Join-Path $PSScriptRoot 'stt\stt_service.py')`""
}
Write-Host "Open http://127.0.0.1:$Port/sim/  (Lyzr $(if ($Lyzr) {'ON'} else {'off'}))  Press Ctrl+C to stop." -ForegroundColor Green
python -m uvicorn backend.gateway:app --port $Port
