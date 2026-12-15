# Serve SaralcreditAI to the public, resiliently: multi-worker gateway + Cloudflare
# Tunnel, kept alive with health checks and auto-restart so the link does not go
# down or break mid-demo.
#
#   .\serve_public.ps1                 # quick tunnel (random URL), Lyzr off (no credits)
#   .\serve_public.ps1 -Lyzr          # advisors on (spends Lyzr credits)
#   .\serve_public.ps1 -Workers 4
#   .\serve_public.ps1 -Tunnel named -TunnelName saralcredit   # stable hostname
#   .\serve_public.ps1 -Tunnel none   # local only, no public link
#
# The public URL is printed and written to public_url.txt. Press Ctrl+C to stop
# everything.
param(
    [switch]$Lyzr,
    [int]$Port = 8088,
    [int]$Workers = 3,
    [int]$Pool = 10,
    [ValidateSet("quick", "named", "funnel", "none")][string]$Tunnel = "quick",
    [string]$TunnelName = "",
    [switch]$AlsoFunnel,
    [string]$PublicBase = ""
)
Set-Location $PSScriptRoot
$env:PYTHONUTF8 = "1"

$argsList = @("scripts/serve_public.py", "--port", $Port, "--workers", $Workers, "--pool", $Pool, "--tunnel", $Tunnel)
if ($Lyzr) { $argsList += "--lyzr" }
if ($TunnelName) { $argsList += @("--tunnel-name", $TunnelName) }
if ($AlsoFunnel) { $argsList += "--also-funnel" }
if ($PublicBase) { $argsList += @("--public-base", $PublicBase) }

Write-Host "Starting resilient public server (Lyzr $(if ($Lyzr) {'ON — spends credits'} else {'off'}), $Workers workers, tunnel: $Tunnel). Ctrl+C to stop." -ForegroundColor Green
python @argsList
