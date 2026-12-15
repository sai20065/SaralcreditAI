# Serving SaralcreditAI publicly without the link going down

This explains how to expose the app to many simultaneous users so it stays up and
responsive. It replaces the old "one `uvicorn` + `tailscale funnel`" setup, which
served requests one event-loop at a time and had no auto-recovery.

## What changed in the app (so it survives load)

1. **No more event-loop blocking.** The interactive routes used to run blocking
   database and model calls directly on the async event loop, so one slow reply
   froze *every* user. They now run in a worker thread (`sim_text`, `sim_image`,
   `sim_voice`, `sim_stt`, `/verify/*`, the WhatsApp webhook). The streaming chat
   (`/sim/chat`) already ran off-loop.
2. **A bounded, self-healing database pool.** One `psycopg_pool.ConnectionPool`
   (default 10 connections per worker) replaces open-a-new-connection-per-request.
   Each connection sets `lock_timeout`, `statement_timeout` and
   `idle_in_transaction_session_timeout`, so a stuck or forgotten transaction
   auto-releases instead of wedging the whole app (the failure we hit before).
3. **Multiple workers.** Several uvicorn worker processes serve users in parallel.
4. **Fast liveness probe.** `GET /healthz` checks the process + DB pool with no
   external network calls; `GET /health` (LLM + WhatsApp) is cached for 15s.

Keep `workers × pool` under Postgres `max_connections` (100). Default 3 × 10 = 30.

## Run it

From the `munimai` folder:

```powershell
# quick public link (random https URL), no Lyzr credits spent
.\serve_public.ps1

# with the four Lyzr advisors on (spends credits)
.\serve_public.ps1 -Lyzr

# more workers / a stable named tunnel / local only
.\serve_public.ps1 -Workers 4
.\serve_public.ps1 -Tunnel named -TunnelName saralcredit
.\serve_public.ps1 -Tunnel none
```

The supervisor keeps the server and the tunnel alive: if either exits, or the
server stops answering `/healthz` three times in a row, it is restarted with
backoff. The public URL is printed and saved to `public_url.txt`.

(Under the hood this runs `python scripts/serve_public.py`; the same flags work
there if you prefer the Python entry point.)

## Permanent URL for submission (Tailscale funnel)

For a link that never changes (competition submission, judges), use the Tailscale
funnel mode — it serves this machine at its stable tailnet hostname
`https://laptop-re76qh5f.tail479ef7.ts.net`, free, HTTPS, no warning page:

```powershell
.\serve_public.ps1 -Lyzr -Tunnel funnel
```

The supervisor runs the multi-worker server behind the funnel and auto-restarts
either on failure, so the permanent URL stays up. `PUBLIC_BASE_URL` is pinned to
that hostname by the live launch so verify/QR absolute links are correct. The URL
is stable as long as this machine's name and tailnet don't change.

## Quick tunnel vs. stable hostname (Cloudflare)

- **Quick tunnel** (`-Tunnel quick`, the default) needs no account and prints a
  fresh `https://<random>.trycloudflare.com` URL each run. Good for a demo you
  start and share on the spot. The URL changes every restart.
- **Named tunnel** (`-Tunnel named -TunnelName <name>`) gives a **stable**
  hostname that survives restarts — the right choice for a link you hand out
  ahead of time. One-time setup (free Cloudflare account + a domain added to
  Cloudflare):

  ```powershell
  cloudflared tunnel login                       # opens a browser; authorise once
  cloudflared tunnel create saralcredit          # creates the tunnel + credentials
  cloudflared tunnel route dns saralcredit demo.yourdomain.com
  # then:
  .\serve_public.ps1 -Tunnel named -TunnelName saralcredit
  ```

## Tuning knobs (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `WORKERS` | 3 | uvicorn worker processes |
| `DB_POOL_MAX` | 10 | DB connections per worker |
| `DB_POOL_WAIT_S` | 20 | how long a request waits for a free connection before failing (never hangs forever) |
| `HEALTH_TTL_S` | 15 | cache window for `/health` |
| `TUNNEL` / `TUNNEL_NAME` | quick | tunnel mode / named-tunnel name |

If `/healthz` reports `requests_waiting` climbing or `pool_available` stuck at 0,
raise `DB_POOL_MAX` (watch the 100-connection ceiling) or add a worker.
