#Requires -Version 5.1
<#
  Puts the SaralcreditAI demo on the internet for free, through a Cloudflare quick tunnel (no account, no card).

    .\start_public.ps1          start the public-mode gateway (port 8089) and the tunnel, print the https link
    .\stop_public.ps1           close the tunnel and the public gateway

  What a visitor can reach: only the new interface and its endpoints. Each visitor gets a private SAMPLE business with made-up data.
  API docs, the old test console, the WhatsApp webhook and the lab/model status are closed; requests are rate-limited.
  The link changes every time the tunnel restarts. This laptop must stay on, awake and online for the link to work.
  Your own session on http://127.0.0.1:8088/ui2/ is not affected.
#>
$ErrorActionPreference = "Stop"
$root = "D:\param shavak\project KS"
$munimai = Join-Path $root "munimai"
$cf = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
$port = 8089

function Test-Port($p) { [bool](Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue) }

if (-not (Test-Port 8088)) { Write-Host "The normal gateway (8088) is not running; the public one still needs the lab models over Tailscale." -ForegroundColor Yellow }

if (-not (Test-Port $port)) {
    $env:PUBLIC_MODE = "1"; $env:LYZR_ADVISORS = "1"; $env:PYTHONUTF8 = "1"
    $null = Start-Process python -ArgumentList '-m','uvicorn','backend.gateway:app','--host','127.0.0.1','--port',"$port" `
        -WorkingDirectory $munimai -RedirectStandardOutput (Join-Path $root "gateway_public.out.log") `
        -RedirectStandardError (Join-Path $root "gateway_public.err.log") -WindowStyle Hidden
    for ($i = 0; $i -lt 30 -and -not (Test-Port $port); $i++) { Start-Sleep 2 }
}
if (-not (Test-Port $port)) { throw "The public gateway did not start. See gateway_public.err.log" }
$facts = (Invoke-WebRequest "http://127.0.0.1:$port/sim/facts" -UseBasicParsing -TimeoutSec 15).Content | ConvertFrom-Json
if (-not $facts.public) { throw "Port $port is running WITHOUT public mode. Stop it first (.\stop_public.ps1) and run this again." }

if (Get-Process cloudflared -ErrorAction SilentlyContinue) { Write-Host "A tunnel is already running. Run .\stop_public.ps1 first for a fresh link." -ForegroundColor Yellow; exit 1 }
$log = Join-Path $root "cloudflared.err.log"
Remove-Item $log -ErrorAction SilentlyContinue
$null = Start-Process $cf -ArgumentList 'tunnel','--no-autoupdate','--url',"http://127.0.0.1:$port" `
    -RedirectStandardError $log -RedirectStandardOutput (Join-Path $root "cloudflared.out.log") -WindowStyle Hidden
$url = $null
for ($i = 0; $i -lt 40 -and -not $url; $i++) {
    Start-Sleep 2
    if (Test-Path $log) { $m = Select-String -Path $log -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' | Select-Object -First 1; if ($m) { $url = $m.Matches[0].Value } }
}
if (-not $url) { throw "The tunnel did not give a link. See cloudflared.err.log" }
$url | Set-Content (Join-Path $root "public_url.txt")
Write-Host "`nPublic link:  $url/ui2/" -ForegroundColor Green
Write-Host "Saved to public_url.txt. Stop with .\stop_public.ps1"
