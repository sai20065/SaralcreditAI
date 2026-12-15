"""
Public mode (PUBLIC_MODE=1): what changes when the gateway is reachable from the internet through a tunnel.

Without it the gateway trusts its caller (a laptop on a desk). With it:
  - only the new interface (/ui2) and the endpoints it needs are served; API docs, the old test console, the WhatsApp webhook, the model
    and lab status page, the raw trace files and the shared-demo fallback are all closed;
  - every visitor gets a private SAMPLE business: the browser's random id is hashed into "synthetic-msme-<hash>", the app clones the
    made-up demo ledger into it, and it is flagged synthetic, so the hosted Lyzr advisors may be used on it and no real person's data
    is ever involved. Nothing a visitor types is sent to Lyzr by the advisors (they receive computed figures only);
  - a per-IP rate limit (stricter for endpoints that run models), a request-size limit and the browser security headers apply.
Rate-limit state is in memory: it resets when the gateway restarts. Behind the Cloudflare tunnel the visitor's address is the
Cf-Connecting-Ip header, which is trusted only in this mode.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import defaultdict, deque
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

SAMPLE_PREFIX = "synthetic-msme-"
MAX_BODY_BYTES = int(float(os.environ.get("PUBLIC_MAX_UPLOAD_MB", "5")) * 1024 * 1024)
GENERAL_PER_MIN = int(os.environ.get("PUBLIC_RATE_PER_MIN", "120"))
HEAVY_PER_MIN = int(os.environ.get("PUBLIC_HEAVY_PER_MIN", "12"))
HEAVY_PER_DAY = int(os.environ.get("PUBLIC_HEAVY_PER_DAY", "150"))

CLOSED_PREFIXES = ("/docs", "/redoc", "/openapi.json", "/webhook", "/ui/", "/sim/code")
NO_ID_NEEDED = ("/sim/facts", "/sim/status", "/sim/trace/")
TRACE_ID = re.compile(r"^/sim/trace/[A-Za-z0-9-]{8,64}$")
HEAVY = re.compile(r"^/(auth/login|auth/start|owner/photo|sim/(chat|text|image|voice|stt|dossier|dpr|close|import|application|export|docgen|guide/(explain|read)))")

CSP = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")

_minute: dict[str, deque] = defaultdict(deque)
_heavy_minute: dict[str, deque] = defaultdict(deque)
_heavy_day: dict[str, list] = defaultdict(lambda: [0.0, 0])  # ip -> [day start, count]


def enabled() -> bool:
    return os.environ.get("PUBLIC_MODE", "") == "1"


def visitor_ip(request: Request) -> str:
    """Best-effort per-visitor key for rate limiting.

    Cloudflare sets Cf-Connecting-Ip; Tailscale Funnel (and most reverse proxies) set
    X-Forwarded-For to "client, proxy1, ..." with the original client first. Without one of
    these the socket address is the local proxy (e.g. 127.0.0.1 behind Funnel), which would
    collapse every public visitor into a single shared bucket, so we read the forwarded IP.
    """
    cf = request.headers.get("cf-connecting-ip")
    if cf and cf.strip():
        return cf.strip()
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    return ((request.client.host if request.client else "") or "unknown").strip()


def sample_id(raw: str) -> str:
    """The private sample-business id for a browser id. Hashed, so a visitor cannot pick another visitor's id by guessing a string."""
    return SAMPLE_PREFIX + hashlib.sha256(("saralcredit-sample:" + raw).encode()).hexdigest()[:32]


def _hit(bucket: deque, limit: int, window: float, now: float) -> bool:
    while bucket and now - bucket[0] > window:
        bucket.popleft()
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True


def check_rate(ip: str, path: str, method: str, now: float | None = None) -> tuple[bool, int]:
    """(allowed, seconds to wait)."""
    now = time.time() if now is None else now
    if not _hit(_minute[ip], GENERAL_PER_MIN, 60.0, now):
        return False, 30
    if method == "POST" and HEAVY.match(path):
        if not _hit(_heavy_minute[ip], HEAVY_PER_MIN, 60.0, now):
            return False, 30
        day = _heavy_day[ip]
        if now - day[0] > 86400:
            day[0], day[1] = now, 0
        if day[1] >= HEAVY_PER_DAY:
            return False, 3600
        day[1] += 1
    return True, 0


def _json(status: int, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status, headers=headers or {})


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def public_guard(request: Request, call_next: Callable):
        path = request.url.path
        if path == "/":
            return RedirectResponse("/start/")   # the role gate (owner vs bank) is the front door
        if path in ("/sim", "/sim/"):
            return RedirectResponse("/ui2/")
        if any(path == p.rstrip("/") or path.startswith(p) for p in CLOSED_PREFIXES):
            return _json(404, "Not found")
        ok, wait = check_rate(visitor_ip(request), path, request.method)
        if not ok:
            return _json(429, "You are going a little fast for this free demo. Please wait a moment and try again.",
                         {"Retry-After": str(wait)})
        try:
            size = int(request.headers.get("content-length") or 0)
        except ValueError:
            size = 0
        if size > MAX_BODY_BYTES + 64 * 1024:
            return _json(413, f"That file is too large for the public demo. The limit is {MAX_BODY_BYTES // (1024 * 1024)} MB.")
        if path.startswith("/sim/trace") and not TRACE_ID.match(path):
            return _json(404, "Not found")
        if path.startswith("/sim/") and not path.startswith(NO_ID_NEEDED):
            raw = request.headers.get("x-munim-id", "").strip()
            if not re.fullmatch(r"[A-Za-z0-9-]{16,64}", raw):
                return _json(400, "Please reload the page.")
            headers = [(k, v) for k, v in request.scope["headers"] if k != b"x-munim-id"]
            headers.append((b"x-munim-id", sample_id(raw).encode()))
            request.scope["headers"] = headers
        response = await call_next(request)
        if path == "/sim/status":  # a visitor may see that the services are up, never where they run or how loaded they are
            raw_body = b"".join([chunk async for chunk in response.body_iterator])
            try:
                data = json.loads(raw_body)
                response = JSONResponse({k: bool(data.get(k)) for k in ("boss", "worker", "stt", "math", "embed")})
            except ValueError:
                response = _json(502, "Status is unavailable.")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(self), geolocation=(), microphone=(self)"
        if path.startswith("/ui2"):
            response.headers["Content-Security-Policy"] = CSP
            response.headers.setdefault("Cache-Control", "no-cache")
        return response
