"""
Public mode: closed routes, private sample business per visitor, rate limits, size limit, security headers.
The guard is installed on a small stand-in app so no real service is touched; the sample-business test uses the real database and rolls back.
Run (from munimai/):  python -m pytest eval/test_public_guard.py -v
"""

from __future__ import annotations

import os

import psycopg
import pytest
from dotenv import load_dotenv
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

load_dotenv()

from backend import public_guard as pg  # noqa: E402

VISITOR = "0123456789abcdef0123456789abcdef"


@pytest.fixture()
def client(monkeypatch):
    pg._minute.clear(); pg._heavy_minute.clear(); pg._heavy_day.clear()
    app = FastAPI()

    @app.get("/sim/whoami")
    def whoami(x_munim_id: str = Header(None)):
        return {"id": x_munim_id}

    @app.get("/sim/status")
    def status():
        return {"boss": True, "worker": False, "stt": True, "math": True, "embed": True,
                "resources": {"lab_ip": "100.86.188.31", "ram": 1}}

    @app.get("/sim/facts")
    def facts():
        return {"clauses": 1}

    @app.get("/sim/trace/{tid}")
    def trace(tid: str):
        return {"events": []}

    @app.post("/sim/chat")
    def chat():
        return {"ok": True}

    @app.get("/docs-secret")
    def other():
        return {"ok": True}

    @app.get("/ui2/index.html")
    def page():
        return {"ok": True}

    pg.install(app)
    return TestClient(app)


H = {"X-Munim-Id": VISITOR}


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/webhook", "/ui/", "/ui", "/sim/code"])
def test_internal_routes_are_closed(client, path):
    assert client.get(path, headers=H).status_code == 404


def test_the_new_interface_is_not_caught_by_the_old_interface_rule(client):
    assert client.get("/ui2/index.html").status_code == 200


def test_root_goes_to_the_role_gate(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/start/"


def test_sim_calls_need_a_browser_id(client):
    assert client.get("/sim/whoami").status_code == 400
    assert client.get("/sim/whoami", headers={"X-Munim-Id": "short"}).status_code == 400


def test_browser_id_becomes_a_private_hashed_sample_id(client):
    got = client.get("/sim/whoami", headers=H).json()["id"]
    assert got.startswith(pg.SAMPLE_PREFIX) and VISITOR not in got
    assert got == pg.sample_id(VISITOR)
    assert pg.sample_id(VISITOR) != pg.sample_id(VISITOR[::-1])


def test_a_visitor_cannot_ask_for_the_shared_demo_business(client):
    sent = "lyzr-demo-lyzr-demo"  # 19 chars: passes the shape check but is still rewritten
    assert client.get("/sim/whoami", headers={"X-Munim-Id": sent}).json()["id"].startswith(pg.SAMPLE_PREFIX)


def test_facts_and_status_need_no_id(client):
    assert client.get("/sim/facts").status_code == 200
    assert client.get("/sim/status").status_code == 200


def test_status_hides_where_services_run(client):
    body = client.get("/sim/status").json()
    assert body == {"boss": True, "worker": False, "stt": True, "math": True, "embed": True}


def test_trace_ids_are_validated(client):
    assert client.get("/sim/trace/ab12cd34ef56", headers=H).status_code == 200
    assert client.get("/sim/trace/..%2F..%2Fsecret", headers=H).status_code == 404
    assert client.get("/sim/trace/a", headers=H).status_code == 404


def test_security_headers_are_present(client):
    r = client.get("/ui2/index.html")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'self'" in r.headers["content-security-policy"]


def test_model_endpoints_are_rate_limited_per_visitor(client):
    codes = [client.post("/sim/chat", headers={**H, "Cf-Connecting-Ip": "1.1.1.1"}).status_code for _ in range(pg.HEAVY_PER_MIN + 3)]
    assert codes[:pg.HEAVY_PER_MIN] == [200] * pg.HEAVY_PER_MIN and set(codes[pg.HEAVY_PER_MIN:]) == {429}
    # a different visitor is unaffected
    assert client.post("/sim/chat", headers={**H, "Cf-Connecting-Ip": "2.2.2.2"}).status_code == 200


def test_visitor_ip_prefers_forwarded_headers(client):
    # Behind Tailscale Funnel there is no Cf-Connecting-Ip and the socket IP is the local
    # proxy; X-Forwarded-For carries the real client so each visitor gets its own bucket.
    codes = [client.post("/sim/chat", headers={**H, "X-Forwarded-For": "9.9.9.9, 127.0.0.1"}).status_code
             for _ in range(pg.HEAVY_PER_MIN + 2)]
    assert codes[:pg.HEAVY_PER_MIN] == [200] * pg.HEAVY_PER_MIN and set(codes[pg.HEAVY_PER_MIN:]) == {429}
    # a different forwarded client is a different bucket, so it still gets through
    assert client.post("/sim/chat", headers={**H, "X-Forwarded-For": "8.8.8.8"}).status_code == 200
    # Cf-Connecting-Ip wins over X-Forwarded-For when both are present
    from starlette.requests import Request as _Req
    scope = {"type": "http", "headers": [(b"cf-connecting-ip", b"1.2.3.4"), (b"x-forwarded-for", b"5.6.7.8")], "client": ("127.0.0.1", 1)}
    assert pg.visitor_ip(_Req(scope)) == "1.2.3.4"


def test_a_429_says_when_to_retry(client):
    for _ in range(pg.HEAVY_PER_MIN):
        client.post("/sim/chat", headers=H)
    r = client.post("/sim/chat", headers=H)
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_oversize_bodies_are_refused_before_reading(client):
    big = b"0" * (pg.MAX_BODY_BYTES + 200 * 1024)
    assert client.post("/sim/chat", headers=H, content=big).status_code == 413


def test_daily_heavy_quota(monkeypatch):
    pg._minute.clear(); pg._heavy_minute.clear(); pg._heavy_day.clear()
    monkeypatch.setattr(pg, "HEAVY_PER_MIN", 10_000)
    monkeypatch.setattr(pg, "HEAVY_PER_DAY", 3)
    res = [pg.check_rate("9.9.9.9", "/sim/chat", "POST", now=1000.0 + i) for i in range(5)]
    assert [r[0] for r in res] == [True, True, True, False, False]


# ---- the sample business (real database, rolled back) -------------------------------------------------------------------
def test_a_sample_business_is_synthetic_private_and_has_the_demo_ledger():
    from backend import gateway as gw
    from backend.agents.lyzr_docwriter import may_send

    conn = psycopg.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], dbname=os.environ["PGDATABASE"],
                           user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], connect_timeout=20)
    try:
        a = gw._sim_business(conn, pg.sample_id("visitor-a-" + "x" * 20))
        b = gw._sim_business(conn, pg.sample_id("visitor-b-" + "x" * 20))
        assert a != b
        assert gw._sim_business(conn, pg.sample_id("visitor-a-" + "x" * 20)) == a          # same visitor, same business
        row = conn.execute("SELECT is_synthetic, display_name FROM businesses WHERE id=%s", (a,)).fetchone()
        assert row[0] is True and "made-up" in row[1]
        assert may_send(conn, a)                                                            # hosted advisors may use it
        n = conn.execute("SELECT count(*) FROM ledger_entries WHERE business_id=%s", (a,)).fetchone()[0]
        assert n > 0
        assert conn.execute("SELECT count(*) FROM ledger_entries WHERE business_id=%s", (b,)).fetchone()[0] == n
    finally:
        conn.rollback()
        conn.close()
