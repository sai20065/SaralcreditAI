<#
  SaralcreditAI — start the public demo on a PERSISTENT Cloudflare named tunnel.

  Prerequisites (one-time, run in your own terminal — they need a browser):
    1. cloudflared tunnel login
    2. cloudflared tunnel create saralcredit
    3. cloudflared tunnel route dns saralcredit demo.your-domain.com
    4. Copy deploy/cloudflared-config.yml.template to
       C:/Users/saivikas/.cloudflared/config.yml  and fill in the UUID + hostname.

  Then run this script. It starts the gateway in public mode (bound to your public
  hostname so certificate verify/QR links resolve) and the named tunnel together.

  Usage:
    powershell -ExecutionPolicy Bypass -File deploy/start_public.ps1 -PublicHost demo.your-domain.com
#>
param(
  [Parameter(Mandatory = $true)] [string] $PublicHost,
  [int] $Port = 8088
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot   # project root (munimai)
Set-Location $root

$publicUrl = "https://$PublicHost"
Write-Host "Public URL : $publicUrl"
Write-Host "Gateway    : 127.0.0.1:$Port  (PUBLIC_MODE=1)"

$env:PUBLIC_MODE = "1"
$env:PUBLIC_BASE_URL = $publicUrl
$env:PYTHONIOENCODING = "utf-8"

# Gateway (background job)
$gw = Start-Process -PassThru -NoNewWindow -FilePath "python" `
  -ArgumentList "-m", "uvicorn", "backend.gateway:app", "--host", "127.0.0.1", "--port", "$Port", "--log-level", "warning"
Write-Host "Gateway PID: $($gw.Id)"

Start-Sleep -Seconds 3

# Named tunnel (foreground — Ctrl+C stops everything)
Write-Host "Starting named tunnel 'saralcredit' ... (Ctrl+C to stop)"
try {
  cloudflared tunnel run saralcredit
}
finally {
  Write-Host "Stopping gateway PID $($gw.Id) ..."
  Stop-Process -Id $gw.Id -Force -ErrorAction SilentlyContinue
}
