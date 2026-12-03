"""
Share a sealed file with a bank.

The owner creates a link. It expires, can be revoked, and every visit is logged.
The page shows a report frozen when the link was made: figures come from the
sealed copy of the ledger, each labelled with where it came from. The only
model-written text is an optional summary, labelled as such (agents/lyzr_bank.py).
"""

from __future__ import annotations

import html
import json
import secrets
from datetime import datetime
from typing import Callable, Optional

import psycopg
import pymupdf

from . import docstore
from . import proof
from .agents import fit as _fit
from .agents.credit import CreditAgent
from .agents.dossier import _REQUIRED
from .agents.readiness import ReadinessAgent
from .agents.verifier import Verifier
from .pdfdoc import html_to_pdf, inr

VALID_DAYS = 7

SOURCE_LABELS = {
    "bill_photo": "Read from a bill photo",
    "tally": "Imported from an accounting file",
    "csv": "Imported from an accounting file",
    "voice": "Told by the owner",
    "text": "Told by the owner",
    "manual": "Told by the owner",
    "upi": "UPI entry, not checked with a bank",
}


def ensure(conn: psycopg.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS bank_links (
               id          BIGSERIAL PRIMARY KEY,
               token       TEXT        NOT NULL UNIQUE,
               business_id BIGINT      NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
               seal_token  TEXT        NOT NULL,
               report      JSONB       NOT NULL,
               pdf         BYTEA       NOT NULL,
               created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
               expires_at  TIMESTAMPTZ NOT NULL,
               revoked_at  TIMESTAMPTZ)""")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS bank_link_visits (
               id         BIGSERIAL PRIMARY KEY,
               link_id    BIGINT      NOT NULL REFERENCES bank_links(id) ON DELETE CASCADE,
               visited_at TIMESTAMPTZ NOT NULL DEFAULT now(),
               what       TEXT        NOT NULL,
               ip         TEXT,
               agent      TEXT)""")


# ---------------------------------------------------------------- the report
def _books(entries: list[list]) -> dict:
    """Monthly totals and where the money figures came from, from sealed entries.
    Entry layout is proof._canon: id, date, direction, paise, category, counterparty, gst, source."""
    months: dict[str, list[int]] = {}
    sources: dict[str, list[int]] = {}
    for _, day, direction, paise, *_rest, source in entries:
        col = 0 if direction == "in" else 1
        months.setdefault(day[:7], [0, 0])[col] += paise
        label = SOURCE_LABELS.get(source, "Source not recorded")
        row = sources.setdefault(label, [0, 0, 0])
        row[col] += paise
        row[2] += 1
    recent = []
    if months:  # a month with no entries must show as such, not disappear
        year, month = map(int, min(months).split("-"))
        while f"{year}-{month:02d}" <= max(months):
            recent.append(f"{year}-{month:02d}")
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return {"months": [[m, *months.get(m, [0, 0])] for m in recent[-12:]],
            "sources": [[k, *v] for k, v in sorted(sources.items(), key=lambda kv: -kv[1][0])]}


def _identity(conn: psycopg.Connection, bid: int, value: Optional[str]) -> dict:
    if not value:
        return {"value": None, "source": ""}
    found = conn.execute(
        "SELECT filename FROM documents WHERE business_id=%s AND position(upper(%s) in upper(text)) > 0 LIMIT 1",
        (bid, value)).fetchone()
    return {"value": value,
            "source": f"Matches an uploaded document ({found[0]})" if found else "Stated by the owner"}


def build_report(conn: psycopg.Connection, bid: int, seal_token: str) -> dict:
    name, gstin, udyam, attrs, synthetic = conn.execute(
        "SELECT display_name, gstin, udyam_number, attrs, is_synthetic FROM businesses WHERE id=%s", (bid,)).fetchone()
    entries = conn.execute("SELECT snapshot FROM seals WHERE token=%s", (seal_token,)).fetchone()[0]["entries"]
    verifier = Verifier(conn)

    schemes = []
    if attrs:
        for f in _fit.FitAgent(conn).evaluate(bid, attrs):
            if f.status in ("eligible", "almost"):
                schemes.append(_fit.to_dict(f))

    readiness = None
    view, claim = ReadinessAgent(conn).assess(bid)
    if verifier.check(claim).passed:
        readiness = {"score": view.score, "band": view.band, "limitation": view.limitation}

    credit = None
    if conn.execute("SELECT has_active_consent(%s,%s)", (bid, _fit.CONSENT_PURPOSE)).fetchone()[0]:
        cview, cclaim = CreditAgent(conn).assess(bid)
        if verifier.check(cclaim).passed:
            credit = {"score": cview.score, "band": cview.band, "emi_paise": cview.suggested_emi_paise,
                      "limitation": cview.limitation}

    have = {d["kind"] for d in docstore.list_docs(conn, bid)}
    return {"name": name, "synthetic": bool(synthetic),
            "gstin": _identity(conn, bid, gstin), "udyam": _identity(conn, bid, udyam),
            "entries": len(entries), **_books(entries),
            "facts_given": bool(attrs), "schemes": schemes,
            "readiness": readiness, "credit": credit,
            "documents": [[label, kind in have] for kind, label in _REQUIRED]}


def _note_html(report: dict) -> str:
    ai, names = report["ai"], {s["code"]: s["name"] for s in report["schemes"]}
    out = ["<h2>AI-written summary</h2><p class='mut'>Worded by an AI model and checked against the sealed figures "
           "and official clauses by fixed rules. The checks are not complete; verify before relying on it.</p>"]
    if ai["note"]:
        out.append(f"<p>{_e(ai['note'])}</p>")
    out.append(f"<p><b>About the data:</b> {_e(ai['caveats'])}</p>")
    for code, item in ai["schemes"].items():
        refs = ", ".join(f"<a href='{_e(url)}' rel='noreferrer noopener' target='_blank'>{_e(ref)}</a>"
                         if str(url).startswith("http") else _e(ref) for ref, url in item["refs"])
        out.append(f"<p><b>{_e(names.get(code, code))}.</b> {_e(item['text'])}<br><span class='mut'>{refs}</span></p>")
    return "".join(out)


def _append_note(pdf: bytes, report: dict) -> bytes:
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    with pymupdf.open(stream=html_to_pdf(_note_html(report)), filetype="pdf") as page:
        doc.insert_pdf(page)
    out = doc.tobytes()
    doc.close()
    return out


# ---------------------------------------------------------------- the links
def create_link(conn: psycopg.Connection, bid: int, build_pdf: Callable[[], bytes],
                summarise: Optional[Callable[[dict], Optional[dict]]] = None) -> dict:
    if not proof._ledger_rows(conn, bid):
        raise ValueError("Add some entries to your books before sharing a file with a bank.")
    pdf = build_pdf()
    seal = proof.create_seal(conn, bid, "bank_file")
    report = build_report(conn, bid, seal.token)
    report["ai"] = summarise(report) if summarise else None
    if report["ai"]:
        pdf = _append_note(pdf, report)  # inside the seal, so it cannot be swapped later
    pdf = proof.stamp_seal(pdf, seal)
    proof.record_pdf_hash(conn, seal.token, pdf)
    token = secrets.token_urlsafe(24)
    link_id, expires = conn.execute(
        """INSERT INTO bank_links (token, business_id, seal_token, report, pdf, expires_at)
           VALUES (%s,%s,%s,%s,%s, now() + make_interval(days => %s)) RETURNING id, expires_at""",
        (token, bid, seal.token, json.dumps(report, ensure_ascii=False), pdf, VALID_DAYS)).fetchone()
    conn.commit()
    return {"id": link_id, "url": f"{proof.public_base()}/bank/{token}", "expires": expires.isoformat(),
            "note": bool(report["ai"])}


def list_links(conn: psycopg.Connection, bid: int) -> list[dict]:
    rows = conn.execute(
        """SELECT l.id, l.token, l.created_at, l.expires_at, l.revoked_at IS NOT NULL, l.expires_at <= now(),
                  count(v.id), max(v.visited_at)
           FROM bank_links l LEFT JOIN bank_link_visits v ON v.link_id = l.id
           WHERE l.business_id=%s GROUP BY l.id ORDER BY l.id DESC LIMIT 10""", (bid,)).fetchall()
    return [{"id": i, "url": f"{proof.public_base()}/bank/{tok}", "created": c.isoformat(), "expires": e.isoformat(),
             "status": "revoked" if revoked else "expired" if expired else "active",
             "visits": n, "last_visit": last.isoformat() if last else None}
            for i, tok, c, e, revoked, expired, n, last in rows]


def revoke(conn: psycopg.Connection, bid: int, link_id: int) -> bool:
    done = conn.execute(
        "UPDATE bank_links SET revoked_at=now() WHERE id=%s AND business_id=%s AND revoked_at IS NULL RETURNING id",
        (link_id, bid)).fetchone()
    conn.commit()
    return bool(done)


def open_link(conn: psycopg.Connection, token: str, what: str, ip: str, agent: str) -> Optional[dict]:
    """The link's content if it is still valid, logging the visit. None otherwise."""
    row = conn.execute(
        """SELECT id, seal_token, report, pdf, created_at, expires_at FROM bank_links
           WHERE token=%s AND revoked_at IS NULL AND expires_at > now()""", (token,)).fetchone()
    if not row:
        return None
    conn.execute("INSERT INTO bank_link_visits (link_id, what, ip, agent) VALUES (%s,%s,%s,%s)",
                 (row[0], what, ip[:64], agent[:200]))
    conn.commit()
    return {"seal_token": row[1], "report": row[2], "pdf": bytes(row[3]), "created": row[4], "expires": row[5]}


# ---------------------------------------------------------------- the page
_CSS = """
:root{--teal:#0B7A75;--deep:#075A57;--paper:#F2F7F6;--ink:#0E2A33;--mut:#4A6068;--ok:#1F8F4E;--bad:#B8400D}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:760px;margin:0 auto;padding:28px 16px 48px}h1{margin:0 0 4px;color:var(--deep);font-size:1.5rem}
h2{font-size:1.05rem;color:var(--deep);margin:0 0 8px}.mut{color:var(--mut);font-size:.85rem}
.card{background:#fff;border:1px solid #D3E1DE;border-radius:14px;padding:16px 18px;margin:0 0 14px;overflow-x:auto}
table{width:100%;border-collapse:collapse}th,td{padding:6px 8px 6px 0;border-bottom:1px solid #E6EFED;text-align:left;vertical-align:top}
.r{text-align:right}.ok{color:var(--ok);font-weight:600}.bad{color:var(--bad);font-weight:600}
.warn{background:#FFF1D6;color:#6B4600;border-radius:10px;padding:10px 14px;margin:0 0 14px}
.btn{display:inline-block;background:var(--teal);color:#fff;border-radius:10px;padding:10px 16px;text-decoration:none}
a{color:var(--deep)}
"""


def _e(value) -> str:
    return html.escape(str(value))


def _page(body: str) -> str:
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
            '<link rel="icon" href="data:,">'
            f'<title>SaralcreditAI file for a bank</title><style>{_CSS}</style></head><body><main>{body}</main></body></html>')


def render_gone() -> str:
    return _page('<h1>This link is not available</h1><p>It may have expired or the owner may have withdrawn it. '
                 'Ask the owner for a new link.</p>')


def _identity_row(label: str, item: dict) -> str:
    if not item["value"]:
        return f"<tr><td>{label}</td><td>Not provided</td><td></td></tr>"
    return f"<tr><td>{label}</td><td>{_e(item['value'])}</td><td class='mut'>{_e(item['source'])}</td></tr>"


def render(link: dict, token: str, seal: dict) -> str:
    r = link["report"]
    live = seal["live"]
    drift = live["added"] + live["changed"] + live["removed"]
    out = [f"<h1>{_e(r['name'])}</h1><p class='mut'>Shared by the owner on {link['created']:%d %B %Y}. "
           f"Link valid until {link['expires']:%d %B %Y}. Visits are logged and shown to the owner.</p>"]
    if r["synthetic"]:
        out.append("<div class='warn'><b>Demo data.</b> This business and its books are made up.</div>")
    out.append("<div class='warn'>Draft for the bank's consideration, not a credit decision. The seal shows the "
               "data has not changed since sealing. It does not show the data is true.</div>")

    out.append("<div class='card'><h2>Seal</h2><p>"
               + ("<span class='ok'>Seal intact</span>" if seal["intact"] else "<span class='bad'>Seal does not recompute</span>")
               + " &middot; "
               + ("books unchanged since sealing" if not drift else
                  f"<span class='bad'>the owner's books have changed since sealing ({drift} entries)</span>")
               + f"</p><p><a class='btn' href='/bank/{_e(token)}/file'>Download the sealed PDF</a> "
                 f"<a href='/verify/{_e(link['seal_token'])}'>Check a PDF against the seal</a></p></div>")

    if r.get("ai"):
        out.append(f"<div class='card'>{_note_html(r)}</div>")

    out.append("<div class='card'><h2>Business</h2><table><tr><th>Item</th><th>Value</th><th>Source</th></tr>"
               + _identity_row("GSTIN", r["gstin"]) + _identity_row("Udyam number", r["udyam"]) + "</table>"
               "<p class='mut'>Neither number has been checked with the government registry.</p></div>")

    rows = "".join(f"<tr><td>{datetime.strptime(m, '%Y-%m'):%b %Y}{'' if i or o else ' (no entries)'}</td>"
                   f"<td class='r'>{inr(i)}</td><td class='r'>{inr(o)}</td><td class='r'>{inr(i - o)}</td></tr>"
                   for m, i, o in r["months"])
    srcs = "".join(f"<tr><td>{_e(s)}</td><td class='r'>{n}</td><td class='r'>{inr(i)}</td><td class='r'>{inr(o)}</td></tr>"
                   for s, i, o, n in r["sources"])
    out.append(f"<div class='card'><h2>Money in and out</h2><p class='mut'>Calculated from {r['entries']} sealed entries.</p>"
               "<table><tr><th>Month</th><th class='r'>In</th><th class='r'>Out</th><th class='r'>Net</th></tr>"
               f"{rows}</table></div>")
    out.append("<div class='card'><h2>Where these figures come from</h2><table><tr><th>Source</th><th class='r'>Entries</th>"
               f"<th class='r'>Money in</th><th class='r'>Money out</th></tr>{srcs}</table>"
               "<p class='mut'>No figure here comes directly from a bank or government system.</p></div>")

    out.append("<div class='card'><h2>Government schemes</h2>")
    if not r["facts_given"]:
        out.append("<p>The owner has not answered the eligibility questions.</p>")
    elif not r["schemes"]:
        out.append("<p>No checked scheme matched the facts given.</p>")
    for s in r["schemes"]:
        crit = "".join(
            f"<tr><td>{_e(c['label'])}</td><td>{_e(c['state'])}</td><td>"
            + (f"<a href='{_e(c['source_url'])}' rel='noreferrer noopener' target='_blank'>official source</a>"
               if str(c["source_url"]).startswith("http") else "")
            + "</td></tr>" for c in s["criteria"])
        out.append(f"<h2>{_e(s['name'])}</h2><p>{_e(s['summary'])}</p><table>{crit}</table>")
    out.append("<p class='mut'>Checked from facts the owner stated, against published conditions. "
               "The bank or portal decides.</p></div>")

    docs = "".join(f"<tr><td>{_e(label)}</td><td class='{'ok' if have else 'bad'}'>{'On file' if have else 'Missing'}</td></tr>"
                   for label, have in r["documents"])
    out.append(f"<div class='card'><h2>Documents</h2><table>{docs}</table></div>")

    if r["readiness"]:
        x = r["readiness"]
        out.append(f"<div class='card'><h2>Books discipline</h2><p>{x['score']} out of 100.</p>"
                   f"<p class='mut'>{_e(x['limitation'])}</p></div>")
    if r["credit"]:
        x = r["credit"]
        out.append(f"<div class='card'><h2>Affordability</h2><p>{_e(x['band'].capitalize())} ({x['score']} out of 100). "
                   f"Cautious monthly instalment {inr(x['emi_paise'])}.</p><p class='mut'>{_e(x['limitation'])} "
                   "It uses only entry dates and amounts; no gender, caste, religion or region is read.</p></div>")
    else:
        out.append("<div class='card'><h2>Affordability</h2><p>Not included: no consent for a credit assessment.</p></div>")
    return _page("".join(out))
