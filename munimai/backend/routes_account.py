"""Routes for owner accounts, the server-built loan file, marketplace listings and the Account Aggregator sandbox."""

from __future__ import annotations

import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

import anyio
from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from psycopg.types.json import Jsonb

from . import accounts, loanfile, owner_notes
from . import public_guard
from .agents import assurance, doc_checklist as _docs
from .intelligence import facts as _facts, nudges as _nudges, roadmap as _roadmap, whatif as _whatif

COOKIE = "scai_session"
_SESSION_PATHS = ("/sim/", "/owner/", "/ownerapi/", "/media/", "/auth/")
# x-munim-id value that only this process can produce, so a client cannot claim an account by guessing a header
ACCOUNT_PREFIX = "acct-" + secrets.token_hex(12) + "-"


def phone_login_allowed() -> bool:
    """Unverified phone login is on for local use; on a public deployment it has to be asked for."""
    return not public_guard.enabled() or os.environ.get("AUTH_PHONE_ONLY") == "1"


class SessionMiddleware:
    """Turn a live session cookie into the owner's business id for every route that reads x-munim-id."""

    def __init__(self, app, pool) -> None:
        self.app, self.pool = app, pool

    def _resolve(self, token: str):
        with self.pool.connection() as conn:
            return accounts.resolve(conn, token)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(_SESSION_PATHS):
            return await self.app(scope, receive, send)
        headers = [(k, v) for k, v in scope["headers"] if not (k == b"x-munim-id" and v.startswith(b"acct-"))]
        owner = None
        token = Request(scope).cookies.get(COOKIE)
        if token and phone_login_allowed():
            try:
                owner = await anyio.to_thread.run_sync(self._resolve, token)
            except Exception:
                owner = None
        if owner:
            headers = [(k, v) for k, v in headers if k != b"x-munim-id"]
            headers.append((b"x-munim-id", f"{ACCOUNT_PREFIX}{owner[1]}".encode()))
        scope["headers"] = headers
        scope["scai_owner"] = owner
        await self.app(scope, receive, send)


def may_manage(request: Request, fid: str) -> bool:
    """Account files can only be answered or withdrawn by their owner. Sample files stay open."""
    bid = loanfile.business_of(fid)
    owner = request.scope.get("scai_owner")
    return bid is None or bool(owner and owner[1] == bid)


def _require(request: Request) -> tuple[int, int]:
    owner = request.scope.get("scai_owner")
    if not owner:
        raise HTTPException(401, "Please set up your business first.")
    return owner


def is_listed(conn, fid: str) -> bool:
    return conn.execute("SELECT 1 FROM listings l WHERE l.file_id=%s AND l.listed"
                        " AND NOT EXISTS (SELECT 1 FROM market_revoked r WHERE r.file_id=l.file_id)", (fid,)).fetchone() is not None


def install(app: FastAPI, pool, ledger: Callable, read_upload: Callable) -> None:
    """``ledger`` returns the marketplace ledger module in use; ``read_upload`` is the gateway's size-capped reader."""

    @app.post("/auth/login")
    def login(body: dict, request: Request, response: Response) -> dict:
        if not phone_login_allowed():
            raise HTTPException(403, "Accounts are switched off on this public demo.")
        phone = accounts.normalize_phone(body.get("phone", ""))
        if not phone:
            raise HTTPException(422, "Enter a 10-digit Indian mobile number.")
        with pool.connection() as conn:
            s = accounts.login(conn, phone, body.get("name", ""))
        https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        response.set_cookie(COOKIE, s["token"], max_age=accounts.SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=https)
        return {"ok": True, "is_new": s["is_new"]}

    @app.post("/auth/start")
    def start(body: dict, request: Request, response: Response) -> dict:
        """Demo start: a company name and a GST number are all that is needed. No sign-in."""
        if not phone_login_allowed():
            raise HTTPException(403, "Accounts are switched off on this public demo.")
        with pool.connection() as conn:
            s = accounts.quick_start(conn, (body or {}).get("company", ""), (body or {}).get("gstin", ""))
        if s.get("error"):
            raise HTTPException(422, s["error"])
        https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        response.set_cookie(COOKIE, s["token"], max_age=accounts.SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=https)
        return {"ok": True, "is_new": s["is_new"]}

    @app.post("/auth/logout")
    def logout(request: Request, response: Response) -> dict:
        with pool.connection() as conn:
            accounts.logout(conn, request.cookies.get(COOKIE, ""))
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/auth/me")
    def me(request: Request) -> dict:
        owner = request.scope.get("scai_owner")
        if not owner:
            return {"logged_in": False, "allowed": phone_login_allowed()}
        with pool.connection() as conn:
            return {"logged_in": True, "allowed": True, "profile": accounts.profile(conn, owner[1])}

    @app.post("/owner/profile")
    def save_profile(body: dict, request: Request) -> dict:
        _, bid = _require(request)
        with pool.connection() as conn:
            return accounts.save_profile(conn, bid, body or {})

    @app.post("/owner/photo")
    async def photo(request: Request, file: UploadFile = File(...), kind: str = Form("photo")) -> dict:
        _, bid = _require(request)
        if kind not in accounts.IMAGE_KINDS:
            raise HTTPException(422, "kind must be photo or logo")
        data = await read_upload(file)

        def store() -> str:
            with pool.connection() as conn:
                return accounts.save_image(conn, bid, kind, data)

        try:
            return {"url": await anyio.to_thread.run_sync(store)}
        except (OSError, ValueError, SyntaxError):
            raise HTTPException(422, "I could not read that picture. Use a JPEG or PNG photo.")

    @app.get("/media/business/{bid}/{kind}")
    def media(bid: int, kind: str, request: Request) -> Response:
        owner = request.scope.get("scai_owner")
        with pool.connection() as conn:
            if not (owner and owner[1] == bid) and not is_listed(conn, loanfile.file_id(bid)):
                raise HTTPException(404, "Not found")
            row = conn.execute("SELECT jpeg FROM business_images WHERE business_id=%s AND kind=%s", (bid, kind)).fetchone()
        if not row:
            raise HTTPException(404, "Not found")
        return Response(bytes(row[0]), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})

    @app.get("/owner/intelligence")
    def intelligence(request: Request) -> dict:
        """What is known about this business, what to do next, and nudges. All computed by code from the owner's own records."""
        _, bid = _require(request)
        with pool.connection() as conn:
            plan = _roadmap.build(conn, bid)
            snap = _facts.snapshot(conn, bid)
            return {"roadmap": plan, "timeline": snap["timeline"], "nudges": _nudges.build(conn, bid)}

    @app.post("/owner/whatif")
    def whatif(body: dict, request: Request) -> dict:
        """Try another amount, period or rate. Uses the cash surplus from the owner's confirmed books."""
        _, bid = _require(request)
        try:
            amount = float(body.get("amount") or 0)
            rate = float(body.get("rate") or 11.0)
            tenures = [int(t) for t in (body.get("tenures") or [24, 36, 48, 60])][:6]
        except (TypeError, ValueError):
            raise HTTPException(422, "amount, rate and tenures must be numbers")
        if not (0 < amount <= 10_00_00_000 and 0 < rate <= 36 and all(6 <= t <= 120 for t in tenures)):
            raise HTTPException(422, "amount, rate or period is out of range")
        with pool.connection() as conn:
            plan = _roadmap.build(conn, bid)
        cash = (plan["afford"] or {}).get("cash_year")
        if cash is None:
            return {"ready": False, "reason": "Need at least 3 complete months of confirmed books before a loan size can be tested."}
        return {"ready": True, "cash_year": cash, "scenarios": _whatif.compare(cash, amount, rate, tenures), "advice": _whatif.advice(cash, amount, rate, 36)}

    @app.get("/owner/documents")
    def documents(request: Request) -> dict:
        """The documents helper: what banks usually ask for, what is already on file, and at most one question for the owner."""
        _, bid = _require(request)
        with pool.connection() as conn:
            return _docs.overview(conn, bid, request.query_params.get("lang", "en"))

    @app.post("/owner/documents/answer")
    def documents_answer(body: dict, request: Request) -> dict:
        """have | not_have | later for a paper, one of the business-type choices, or action=stop to silence the helper for a week."""
        _, bid = _require(request)
        body = body or {}
        try:
            with pool.connection() as conn:
                res = _docs.answer(conn, bid, str(body.get("doc_id") or ""), str(body.get("action") or ""), str(body.get("lang") or "en"))
                res["overview"] = _docs.overview(conn, bid, str(body.get("lang") or "en"))
        except ValueError as e:
            raise HTTPException(422, str(e))
        return res

    @app.delete("/owner/fact/{fact_id}")
    def forget_fact(fact_id: int, request: Request) -> dict:
        _, bid = _require(request)
        with pool.connection() as conn:
            if not _facts.forget(conn, bid, fact_id):
                raise HTTPException(404, "Not found")
        return {"forgotten": fact_id}

    @app.get("/owner/loanfile")
    def owner_file(request: Request) -> dict:
        _, bid = _require(request)
        fid = loanfile.file_id(bid)
        with pool.connection() as conn:
            full = loanfile.build(conn, bid)
            listed = is_listed(conn, fid)
        result = assurance.assure(full)  # unsigned: only used to show what still blocks a seal
        return {"file": full, "listed": listed, "blockers": result["blockers"],
                "thread": ledger().thread(fid), "access_log": ledger().access_log(fid)}

    @app.post("/owner/listing")
    def listing(body: dict, request: Request) -> dict:
        _, bid = _require(request)
        fid, listed = loanfile.file_id(bid), bool((body or {}).get("listed"))
        with pool.connection() as conn:
            if listed:
                full = loanfile.build(conn, bid)
                missing = [n for n, ok in (("business name", bool(full["owner"]) and full["owner"] != "My business"),
                                           ("district", full["district"] != "Other"), ("loan amount", full["need"] > 0)) if not ok]
                if missing:
                    return {"ok": False, "reason": "Add your " + ", ".join(missing) + " to your profile first."}
                conn.execute("DELETE FROM market_revoked WHERE file_id=%s", (fid,))
            conn.execute("INSERT INTO listings (business_id, file_id, listed) VALUES (%s,%s,%s)"
                         " ON CONFLICT (business_id) DO UPDATE SET listed=EXCLUDED.listed, updated_at=now()", (bid, fid, listed))
            conn.execute("INSERT INTO market_events (id, kind, file_id) VALUES (%s,%s,%s)",
                         ("ev-" + uuid.uuid4().hex[:10], "listed" if listed else "unlisted", fid))
        return {"ok": True, "listed": listed}

    @app.get("/bankapi/listings")
    def listings() -> dict:
        if not phone_login_allowed():
            return {"files": []}
        with pool.connection() as conn:
            ids = [r[0] for r in conn.execute(
                "SELECT l.business_id FROM listings l WHERE l.listed AND NOT EXISTS"
                " (SELECT 1 FROM market_revoked r WHERE r.file_id=l.file_id) ORDER BY l.updated_at DESC LIMIT 50")]
            return {"files": [loanfile.summary(loanfile.build(conn, bid)) for bid in ids]}

    @app.get("/bankapi/file/{fid}")
    def bank_file(fid: str, bank_id: str) -> dict:
        bid = loanfile.business_of(fid)
        if bid is None or not ledger().is_unlocked(bank_id, fid):
            raise HTTPException(403, "Unlock this file first.")
        with pool.connection() as conn:
            if not is_listed(conn, fid):
                raise HTTPException(403, "The owner has taken this file off the marketplace.")
            return {"file": loanfile.build(conn, bid)}

    _install_aa(app, pool)


def _install_aa(app: FastAPI, pool) -> None:
    from .rails.aa import AccountAggregatorRail

    @app.get("/owner/aa")
    def aa_list(request: Request) -> dict:
        _, bid = _require(request)
        with pool.connection() as conn:
            rows = conn.execute(
                "SELECT c.handle, c.provider, c.months, c.status, c.created_at, c.expires_at, f.summary, f.simulated"
                " FROM aa_consents c LEFT JOIN aa_fetches f ON f.consent_handle=c.handle"
                " WHERE c.business_id=%s ORDER BY c.created_at DESC LIMIT 10", (bid,)).fetchall()
        return {"provider": "sandbox", "consents": [
            {"handle": r[0], "provider": r[1], "months": r[2], "status": r[3], "created_at": r[4].isoformat(),
             "expires_at": r[5].isoformat(), "summary": r[6], "simulated": r[7]} for r in rows]}

    @app.post("/owner/aa/request")
    def aa_request(body: dict, request: Request) -> dict:
        _, bid = _require(request)
        try:
            months = min(24, max(1, int((body or {}).get("months") or 12)))
        except (ValueError, TypeError):
            months = 12
        handle = "SIM-" + secrets.token_hex(8).upper()
        with pool.connection() as conn:
            conn.execute("INSERT INTO aa_consents (handle, business_id, purpose, months, status, expires_at)"
                         " VALUES (%s,%s,'loan_eligibility_assessment',%s,'requested',%s)",
                         (handle, bid, months, datetime.now(timezone.utc) + timedelta(days=30)))
        return {"handle": handle, "months": months, "status": "requested"}

    @app.post("/owner/aa/{handle}/decide")
    def aa_decide(handle: str, body: dict, request: Request) -> dict:
        _, bid = _require(request)
        approve = bool((body or {}).get("approve"))
        with pool.connection() as conn:
            row = conn.execute("UPDATE aa_consents SET status=%s, decided_at=now() WHERE handle=%s AND business_id=%s"
                               " AND status='requested' AND expires_at > now() RETURNING months",
                               ("approved" if approve else "rejected", handle, bid)).fetchone()
            if not row:
                raise HTTPException(404, "That request is not waiting for a decision.")
            if approve:
                rail = AccountAggregatorRail()
                res = rail.fetch(rail.consent(bid), months=row[0])
                s = res.data["summary"]
                summary = {"account": res.data["account"]["masked_acc_number"], "bank": res.data["account"]["fip_name"],
                           "from": res.data["period"]["from"], "to": res.data["period"]["to"], "txn_count": s["txn_count"],
                           "avg_monthly_in": round(s["total_credit_paise"] / 100 / row[0]),
                           "avg_monthly_out": round(s["total_debit_paise"] / 100 / row[0])}
                # kept apart from the books: invented transactions must never reach a real owner's ledger or loan file
                conn.execute("INSERT INTO aa_fetches (consent_handle, simulated, summary) VALUES (%s,TRUE,%s)", (handle, Jsonb(summary)))
        return {"handle": handle, "status": "approved" if approve else "rejected"}

    @app.post("/owner/aa/{handle}/revoke")
    def aa_revoke(handle: str, request: Request) -> dict:
        _, bid = _require(request)
        with pool.connection() as conn:
            if not conn.execute("UPDATE aa_consents SET status='revoked', decided_at=now() WHERE handle=%s AND business_id=%s"
                                " AND status IN ('requested','approved') RETURNING 1", (handle, bid)).fetchone():
                raise HTTPException(404, "Nothing to withdraw.")
            conn.execute("DELETE FROM aa_fetches WHERE consent_handle=%s", (handle,))
        return {"handle": handle, "status": "revoked"}
