# Launched automatically at logon by the "SaralcreditAI Public" scheduled task.
# Starts the resilient public server: Cloudflare named tunnel (saralcreditai.civicsortlabs.site)
# + Tailscale funnel backup, Lyzr on, with the watchdog/auto-restart supervisor.
# Edit the flags here to change the live public setup.
$ErrorActionPreference = "Continue"
Set-Location "D:\param shavak\project KS\munimai"
$env:PYTHONUTF8 = "1"
# Owners can sign in with just a phone number (no OTP yet) so the public site works with real
# accounts, not only the sample business. Remove this line to go back to sample-only.
$env:AUTH_PHONE_ONLY = "1"
$log = "D:\param shavak\project KS\munimai\_autostart.log"

"$(Get-Date -Format o)  autostart: launching supervisor" | Out-File -FilePath $log -Append -Encoding utf8

# The task is set to IgnoreNew and re-fires every 5 minutes, so this line only runs when no
# supervisor is alive. A crashed run can leave server workers holding port 8088; clear them
# so the fresh start can bind instead of failing silently.
Get-NetTCPConnection -LocalPort 8088 -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object { taskkill /F /T /PID $_.OwningProcess 2>&1 | Out-Null }
Start-Sleep -Seconds 2

python "scripts\serve_public.py" `
    --port 8088 --workers 1 --pool 10 `
    --tunnel named --tunnel-name saralcredit `
    --public-base https://saralcreditai.civicsortlabs.site `
    --also-funnel --lyzr *>> $log

"$(Get-Date -Format o)  autostart: supervisor exited" | Out-File -FilePath $log -Append -Encoding utf8
