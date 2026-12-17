"""
Resilient public server supervisor for SaralcreditAI.

Runs the FastAPI gateway with several uvicorn workers AND a Cloudflare Tunnel in
front of it, then keeps both alive: if either process dies, or the server stops
answering its health probe, the supervisor restarts it with backoff. This is what
keeps the public link from going down or breaking mid-demo.

Why this instead of a single `uvicorn` + `tailscale funnel`:
  - multiple workers  -> concurrent users are served in parallel, not serialized
  - health self-check -> a wedged server is detected and restarted automatically
  - auto-restart      -> a crashed server or dropped tunnel comes back on its own
  - Cloudflare Tunnel -> built to expose a local service to many users at once

Usage (from the `munimai` folder):
    python scripts/serve_public.py                      # quick tunnel (random URL), Lyzr off
    python scripts/serve_public.py --lyzr               # advisors on (spends Lyzr credits)
    python scripts/serve_public.py --workers 4
    python scripts/serve_public.py --tunnel named --tunnel-name saralcredit
    python scripts/serve_public.py --tunnel none        # local only, no public link

Quick tunnel needs no account; it prints a fresh https://<random>.trycloudflare.com
URL each run (written to public_url.txt). For a STABLE hostname that survives
restarts, set up a named tunnel once (see docs/DEPLOY_PUBLIC.md) and use
--tunnel named --tunnel-name <name>.

Ctrl+C stops everything cleanly.
"""
from __future__ import annotations

import argparse
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the munimai folder
PUBLIC_URL_FILE = ROOT / "public_url.txt"
IS_WIN = os.name == "nt"
CLOUDFLARED = os.environ.get("CLOUDFLARED", "cloudflared")
TAILSCALE = os.environ.get("TAILSCALE", "tailscale")

_stop = threading.Event()
_public_url: dict = {"url": None}


def log(msg: str) -> None:
    print(f"[supervisor] {time.strftime('%H:%M:%S')} {msg}", flush=True)


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill a process and its children (uvicorn --workers spawns a tree)."""
    if proc is None or proc.poll() is not None:
        return
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True)
        else:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except Exception:
                proc.kill()
    except Exception:
        pass


def _pump(proc: subprocess.Popen, tag: str, catch_url: bool = False) -> None:
    """Stream a child's output through our own, optionally catching the tunnel URL."""
    pat = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.rstrip()
        if not line:
            continue
        print(f"  [{tag}] {line}", flush=True)
        if catch_url:
            m = pat.search(line)
            if m and _public_url["url"] != m.group(0):
                _public_url["url"] = m.group(0)
                try:
                    PUBLIC_URL_FILE.write_text(m.group(0) + "\n", encoding="utf-8")
                except Exception:
                    pass
                log(f"PUBLIC URL: {m.group(0)}  (saved to {PUBLIC_URL_FILE})")


def _popen(cmd: list[str], env: dict) -> subprocess.Popen:
    kwargs: dict = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        text=True, bufsize=1, env=env, cwd=str(ROOT))
    if IS_WIN:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen(cmd, **kwargs)


def _server_env(args) -> dict:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PUBLIC_MODE", "1")
    env["DB_POOL_MAX"] = str(args.pool)
    on = "1" if args.lyzr else "0"
    for k in ("LYZR_CHAT", "LYZR_ADVISORS", "LYZR_CHARTS", "LYZR_DOCS",
              "LYZR_ORCH", "LYZR_REFRAME", "LYZR_REVIEW"):
        env[k] = on
    if not args.lyzr:
        env.setdefault("LYZR_API_KEY", "disabled")
    if args.public_base:
        env["PUBLIC_BASE_URL"] = args.public_base
    return env


def _start_server(args) -> subprocess.Popen:
    cmd = [sys.executable, "-m", "uvicorn", "backend.gateway:app",
           "--host", "127.0.0.1", "--port", str(args.port),
           "--workers", str(args.workers), "--log-level", "warning",
           "--timeout-keep-alive", "15"]
    log(f"starting server: {args.workers} workers on 127.0.0.1:{args.port} "
        f"(Lyzr {'ON' if args.lyzr else 'off'}, pool {args.pool})")
    p = _popen(cmd, _server_env(args))
    threading.Thread(target=_pump, args=(p, "server"), daemon=True).start()
    return p


BOOT_WAIT_S = 120   # a slow database can stretch start-up from ~10 s to over a minute


def _wait_healthy(server: subprocess.Popen, port: int) -> None:
    """Give a freshly started server time to answer before it is policed."""
    deadline = time.monotonic() + BOOT_WAIT_S
    while time.monotonic() < deadline and not _stop.is_set() and server.poll() is None:
        if _healthy(port):
            log(f"server healthy on :{port}")
            return
        time.sleep(1)


def _funnel_url() -> str | None:
    """The machine's permanent Tailscale funnel URL (stable across restarts)."""
    try:
        out = subprocess.run([TAILSCALE, "status", "--json"], capture_output=True,
                             text=True, timeout=10)
        import json as _json
        name = (_json.loads(out.stdout).get("Self", {}).get("DNSName", "") or "").rstrip(".")
        return f"https://{name}" if name else None
    except Exception:
        return None


def _tunnel_cmd(args) -> list[str] | None:
    if args.tunnel == "none":
        return None
    if args.tunnel == "funnel":
        return [TAILSCALE, "funnel", str(args.port)]
    if args.tunnel == "named":
        if not args.tunnel_name:
            log("--tunnel named needs --tunnel-name; falling back to quick tunnel")
        else:
            return [CLOUDFLARED, "tunnel", "run", "--url",
                    f"http://127.0.0.1:{args.port}", args.tunnel_name]
    return [CLOUDFLARED, "tunnel", "--url", f"http://127.0.0.1:{args.port}"]


def _start_tunnel(args) -> subprocess.Popen | None:
    cmd = _tunnel_cmd(args)
    if cmd is None:
        log("tunnel disabled (--tunnel none); serving locally only")
        return None
    log(f"starting tunnel: {' '.join(cmd[1:])}")
    p = _popen(cmd, os.environ.copy())
    threading.Thread(target=_pump, args=(p, "tunnel", True), daemon=True).start()
    if args.tunnel == "funnel":
        u = _funnel_url()
        if u:
            _public_url["url"] = u
            try:
                PUBLIC_URL_FILE.write_text(u + "\n", encoding="utf-8")
            except Exception:
                pass
            log(f"PERMANENT URL: {u}  (saved to {PUBLIC_URL_FILE})")
    return p


def _start_backup_funnel(args) -> subprocess.Popen:
    """A Tailscale funnel as a second, independent public URL (backup)."""
    cmd = [TAILSCALE, "funnel", str(args.port)]
    log(f"starting backup funnel: {' '.join(cmd[1:])}")
    p = _popen(cmd, os.environ.copy())
    threading.Thread(target=_pump, args=(p, "funnel"), daemon=True).start()
    u = _funnel_url()
    if u:
        log(f"BACKUP URL: {u}")
    return p


def _healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description="Resilient public server + tunnel supervisor")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8088")))
    ap.add_argument("--workers", type=int, default=int(os.environ.get("WORKERS", "3")))
    ap.add_argument("--pool", type=int, default=int(os.environ.get("DB_POOL_MAX", "10")),
                    help="DB connections per worker (workers*pool must stay under Postgres max_connections)")
    ap.add_argument("--lyzr", action="store_true", help="enable Lyzr advisors (spends credits)")
    ap.add_argument("--tunnel", choices=["quick", "named", "funnel", "none"],
                    default=os.environ.get("TUNNEL", "quick"))
    ap.add_argument("--tunnel-name", default=os.environ.get("TUNNEL_NAME", ""))
    ap.add_argument("--public-base", default=os.environ.get("PUBLIC_BASE_URL", ""))
    ap.add_argument("--also-funnel", action="store_true",
                    help="also run a Tailscale funnel as a backup public URL, watchdogged")
    args = ap.parse_args()

    if args.workers * args.pool > 90:
        log(f"WARNING: workers*pool = {args.workers * args.pool} is close to Postgres "
            "max_connections (100). Lower --workers or --pool.")

    server = _start_server(args)
    tunnel = _start_tunnel(args)
    funnel = _start_backup_funnel(args) if (args.also_funnel and args.tunnel != "funnel") else None

    def _shutdown(*_a):
        if _stop.is_set():
            return
        _stop.set()
        log("shutting down…")
        _kill_tree(funnel)
        _kill_tree(tunnel)
        _kill_tree(server)
    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    # wait for first-boot health before we start policing it
    _wait_healthy(server, args.port)

    fails = 0
    backoff = 2
    try:
        while not _stop.is_set():
            time.sleep(5)
            if _stop.is_set():
                break
            # 1) server process died -> restart
            if server.poll() is not None:
                log(f"server exited (code {server.returncode}); restarting in {backoff}s")
                time.sleep(backoff); backoff = min(backoff * 2, 30)
                server = _start_server(args); fails = 0
                _wait_healthy(server, args.port)
                continue
            # 2) server wedged (process alive but not answering) -> restart
            if not _healthy(args.port):
                fails += 1
                log(f"health check failed ({fails}/3)")
                if fails >= 3:
                    log("server unresponsive; restarting it")
                    _kill_tree(server)
                    time.sleep(backoff); backoff = min(backoff * 2, 30)
                    server = _start_server(args); fails = 0
                    _wait_healthy(server, args.port)
                continue
            fails = 0; backoff = 2
            # 3) tunnel died -> restart (keeps the public link up)
            if tunnel is not None and tunnel.poll() is not None:
                log(f"tunnel exited (code {tunnel.returncode}); restarting")
                tunnel = _start_tunnel(args)
            # 4) backup funnel died -> restart
            if funnel is not None and funnel.poll() is not None:
                log(f"backup funnel exited (code {funnel.returncode}); restarting")
                funnel = _start_backup_funnel(args)
    finally:
        _shutdown()
        log("stopped.")


if __name__ == "__main__":
    main()
