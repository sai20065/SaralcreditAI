# SaralcreditAI — persistent public URL via Cloudflare named tunnel

The app runs on your supercomputer (local GPU models), so it is exposed **from this
machine** through a tunnel rather than hosted elsewhere. A *named* tunnel gives a
**stable URL that survives restarts** (unlike the free quick tunnel, whose URL changes
and dies each time).

## What you need
- A **domain on a Cloudflare account** (free plan is fine). If you don't own one, the
  cheapest route is Cloudflare Registrar (~₹1,000/yr). Without a domain, stay on the
  quick tunnel.
- `cloudflared` — already installed (v2026.11.0).

## One-time setup (run these yourself — they open a browser)
```powershell
# 1. Authenticate cloudflared to your Cloudflare account (pick your domain in the browser)
cloudflared tunnel login

# 2. Create the tunnel (prints a UUID and writes <UUID>.json credentials)
cloudflared tunnel create saralcredit

# 3. Point a hostname at it (creates the DNS record for you)
cloudflared tunnel route dns saralcredit demo.your-domain.com

# 4. Create the config file
#    Copy deploy/cloudflared-config.yml.template to:
#      C:/Users/saivikas/.cloudflared/config.yml
#    and fill in the <UUID> and <demo.your-domain.com> blanks.
```

## Run the public demo (persistent)
```powershell
powershell -ExecutionPolicy Bypass -File deploy/start_public.ps1 -PublicHost demo.your-domain.com
```
This starts the gateway in **public mode** (hardened: synthetic per-visitor data, rate
limits, admin/webhook/trace endpoints closed) with `PUBLIC_BASE_URL` set to your
hostname so the certificate **verify links and PDF QR codes** resolve for visitors, and
runs the named tunnel. `https://demo.your-domain.com` stays the same across restarts.

## After you've logged in
Tell me your chosen hostname and I'll fill in the config, start it, and run the full
button/navigation + live-data smoke test through the public URL.
