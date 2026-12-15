# Launched automatically at logon by the "SaralcreditAI Public" scheduled task.
# Starts the resilient public server: Cloudflare named tunnel (saralcreditai.civicsortlabs.site)
# + Tailscale funnel backup, Lyzr on, with the watchdog/auto-restart supervisor.
# Edit the flags here to change the live public setup.
$ErrorActionPreference = "Continue"
Set-Location "D:\param shavak\project KS\munimai"
$env:PYTHONUTF8 = "1"
$log = "D:\param shavak\project KS\munimai\_autostart.log"

"$(Get-Date -Format o)  autostart: launching supervisor" | Out-File -FilePath $log -Append -Encoding utf8

python "scripts\serve_public.py" `
    --port 8088 --workers 3 --pool 10 `
    --tunnel named --tunnel-name saralcredit `
    --public-base https://saralcreditai.civicsortlabs.site `
    --also-funnel --lyzr *>> $log

"$(Get-Date -Format o)  autostart: supervisor exited" | Out-File -FilePath $log -Append -Encoding utf8
