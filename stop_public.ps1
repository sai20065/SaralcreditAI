# Closes the public link: stops the Cloudflare tunnel and the public-mode gateway (port 8089). The normal gateway (8088) keeps running.
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
$c = Get-NetTCPConnection -LocalPort 8089 -State Listen -ErrorAction SilentlyContinue
if ($c) { Stop-Process -Id $c.OwningProcess -Force }
Remove-Item "D:\param shavak\project KS\public_url.txt" -ErrorAction SilentlyContinue
Write-Host "Public link closed." -ForegroundColor Green
