"""
The document passport: a security check and a QR code on every document the app generates.

`issue()` is the one door a generated file goes through before it is handed to anyone:

  1. run the security check (backend/docgen/security.py); a hard failure raises SecurityError and nothing is delivered;
  2. stamp the file with a QR code and a short document code, in whatever format it is (PDF, Word, Excel, JSON, PNG);
  3. record the finished file's SHA-256 and the check results in `document_seals`.

Anyone who scans the QR lands on /verify/d/<token>. That page says, without showing any of the document's content, whether SaralcreditAI
issued this file, when, for which business, whether the owner has marked it reviewed or withdrawn it, what the security check found, and
it lets them upload their copy to see if it is byte-identical to the one issued.

Honest limits, repeated on the page: the notary is this server (no outside timestamp authority); a matching file proves it is the file
that was issued, not that the figures in it are true; the QR resolves only where PUBLIC_BASE_URL is reachable, which on a laptop is the
laptop. A different file with the same QR printed on it will not match.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import psycopg
import pymupdf

from ..config import ROOT
from . import security, store
from .security import Security

DDL = """
CREATE TABLE IF NOT EXISTS document_seals (
    token          TEXT PRIMARY KEY,
    business_id    BIGINT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    doc_id         BIGINT,
    kind           TEXT   NOT NULL,
    title          TEXT   NOT NULL DEFAULT '',
    fmt            TEXT   NOT NULL,
    content_sha256 TEXT   NOT NULL,
    file_sha256    TEXT   NOT NULL,
    checks         JSONB  NOT NULL DEFAULT '{}'::jsonb,
    issued_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at     TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS document_seals_doc_idx ON document_seals (business_id, doc_id);
"""

FONT = ROOT / "assets" / "fonts" / "NotoSans-Regular.ttf"
GREY, TEAL = (0.29, 0.38, 0.41), (0.03, 0.35, 0.34)
HOW = ("This confirms that SaralcreditAI issued this exact file and that it has not been changed since. It does not confirm that the "
       "figures are true: they come from what the owner recorded and uploaded, and the owner reviews every document. The record is kept "
       "by this server; it is not signed by an outside authority.")


class SecurityError(ValueError):
    """A document failed a hard security check. The message names the checks, never the content that failed them."""


@dataclass
class Passport:
    data: bytes
    token: str
    code: str
    url: str
    security: Security
    content_sha256: str
    file_sha256: str

    def info(self) -> dict:
        return {"token": self.token, "code": self.code, "url": self.url, "path": f"/verify/d/{self.token}",
                "security": self.security.to_dict(), "summary": self.security.summary()}


_ready = False


def ensure(conn: psycopg.Connection) -> None:
    global _ready
    conn.execute(DDL)
    conn.commit()
    _ready = True


def public_base() -> str:
    from ..proof import public_base as pb
    return pb()


def _qr(url: str) -> bytes:
    from ..proof import qr_png
    return qr_png(url)


# ------------------------------------------------------------------------------------------------ stamping
def _check_lines(sec: Security) -> list[str]:
    return [("PASS  " if c.passed else ("FAIL  " if c.hard else "NOTE  ")) + c.label for c in sec.checks]


def _stamp_pdf(data: bytes, code: str, url: str, sec: Security, title: str, issued: datetime) -> bytes:
    doc = pymupdf.open(stream=data, filetype="pdf")
    png = _qr(url)
    for page in doc:                                                        # the code on every page, bottom right
        page.insert_text((page.rect.width - 116, page.rect.height - 17), f"Doc {code}", fontsize=7.5, color=GREY)
    first = doc[0]
    w, h = first.rect.width, first.rect.height
    box = pymupdf.Rect(w - 88, h - 96, w - 36, h - 44)                      # a small QR on page 1, only where nothing else is
    busy = any(pymupdf.Rect(b[:4]).intersects(box + (-6, -6, 6, 6)) for b in first.get_text("blocks")) or \
        any(first.get_image_rects(i[0]) and any(r.intersects(box) for r in first.get_image_rects(i[0])) for i in first.get_images())
    if not busy:
        first.insert_image(box, stream=png)
        first.insert_text((box.x0 - 4, box.y0 - 4), "Scan to verify", fontsize=6.5, color=TEAL)
    last = doc.new_page(width=w, height=h)                                  # a final page that always has room
    last.insert_text((46, 70), "Document verification", fontsize=18, color=TEAL)
    last.insert_text((46, 92), title[:70], fontsize=10, color=GREY)
    last.insert_image(pymupdf.Rect(46, 112, 186, 252), stream=png)
    last.insert_textbox(pymupdf.Rect(204, 112, w - 46, 252),
                        f"Document code: {code}\nIssued: {issued:%d %b %Y, %H:%M} UTC\n\nScan the QR code, or open:\n{url}\n\n"
                        f"{sec.summary()}.", fontsize=10, color=(0.05, 0.16, 0.2))
    last.insert_textbox(pymupdf.Rect(46, 280, w - 46, 420), "Security check\n\n" + "\n".join(_check_lines(sec)), fontsize=10, color=(0.05, 0.16, 0.2))
    last.insert_textbox(pymupdf.Rect(46, 440, w - 46, 560), "What this means\n\n" + HOW, fontsize=9.5, color=GREY)
    out = doc.tobytes(deflate=True)
    doc.close()
    return out


def _stamp_docx(data: bytes, code: str, url: str, sec: Security, title: str, issued: datetime) -> bytes:
    from docx import Document
    from docx.shared import Cm, Pt
    d = Document(io.BytesIO(data))
    head = d.sections[0].header
    p = head.paragraphs[0] if head.paragraphs else head.add_paragraph()
    p.add_run(f"Doc {code}").font.size = Pt(7)
    d.add_page_break()
    d.add_paragraph().add_run("Document verification").bold = True
    d.add_paragraph(title[:90])
    d.add_picture(io.BytesIO(_qr(url)), width=Cm(3.4))
    d.add_paragraph(f"Document code: {code}\nIssued: {issued:%d %b %Y, %H:%M} UTC\nScan the QR code, or open: {url}\n{sec.summary()}.")
    d.add_paragraph().add_run("Security check").bold = True
    for line in _check_lines(sec):
        d.add_paragraph(line)
    d.add_paragraph().add_run("What this means").bold = True
    d.add_paragraph(HOW)
    d.core_properties.keywords = f"saralcredit-doc:{code}"
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _stamp_xlsx(data: bytes, code: str, url: str, sec: Security, title: str, issued: datetime) -> bytes:
    from openpyxl import load_workbook
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment, Font
    wb = load_workbook(io.BytesIO(data))
    ws = wb.create_sheet("Verification")
    rows = ["Document verification", title[:90], f"Document code: {code}", f"Issued: {issued:%d %b %Y, %H:%M} UTC",
            f"Scan the QR code, or open: {url}", sec.summary() + ".", "", "Security check", *_check_lines(sec), "", "What this means", HOW]
    for i, text in enumerate(rows, 1):
        cell = ws.cell(row=i, column=1, value=text)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if text in ("Security check", "What this means"):
            cell.font = Font(bold=True)
    ws["A1"].font = Font(bold=True, size=14)
    ws.column_dimensions["A"].width = 95
    img = XLImage(io.BytesIO(_qr(url)))
    img.width = img.height = 130
    ws.add_image(img, "C2")
    wb.properties.keywords = f"saralcredit-doc:{code}"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _stamp_json(data: bytes, code: str, url: str, sec: Security, title: str, issued: datetime) -> bytes:
    payload = json.loads(data.decode("utf-8"))
    payload["verification"] = {"document_code": code, "verify_url": url, "issued_utc": issued.isoformat(), "security": sec.to_dict(),
                               "note": HOW}
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def _stamp_png(data: bytes, code: str, url: str, sec: Security, title: str, issued: datetime) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    base = Image.open(io.BytesIO(data)).convert("RGB")
    strip = 170
    out = Image.new("RGB", (base.width, base.height + strip), "white")
    out.paste(base, (0, 0))
    qr = Image.open(io.BytesIO(_qr(url))).convert("RGB").resize((130, 130))
    out.paste(qr, (base.width - 150, base.height + 20))
    d = ImageDraw.Draw(out)
    f, small = ImageFont.truetype(str(FONT), 22), ImageFont.truetype(str(FONT), 16)
    d.text((24, base.height + 22), f"Document {code}", font=f, fill=(7, 90, 87))
    d.text((24, base.height + 58), sec.summary() + ".", font=small, fill=(74, 96, 104))
    d.text((24, base.height + 86), f"Issued {issued:%d %b %Y, %H:%M} UTC. Scan the QR code to verify.", font=small, fill=(74, 96, 104))
    d.text((24, base.height + 114), "A draft prepared for the owner's review.", font=small, fill=(74, 96, 104))
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()


_STAMPERS = {"pdf": _stamp_pdf, "docx": _stamp_docx, "xlsx": _stamp_xlsx, "json": _stamp_json, "png": _stamp_png}


# ------------------------------------------------------------------------------------------------ issuing
def issue(conn: psycopg.Connection, business_id: int, data: bytes, fmt: str, kind: str, *, title: str = "",
          flags: Optional[list[dict]] = None, applicable: bool = True, content_sha256: Optional[str] = None,
          extra_text: str = "", doc_id: Optional[int] = None) -> Passport:
    """Check, stamp and record one finished file. Raises SecurityError (nothing recorded, nothing to deliver) on a hard failure."""
    fmt = fmt.lower()
    if not _ready:
        ensure(conn)
    if fmt not in _STAMPERS:
        raise ValueError(f"cannot stamp a {fmt!r} file")
    sec = security.run(conn, business_id, data, fmt, flags=flags, applicable=applicable, extra_text=extra_text)
    if not sec.passed:
        store.audit_log({"event": "security_blocked", "business_id": business_id, "kind": kind, "fmt": fmt,
                         "flag_codes": [c.code for c in sec.failed]})
        raise SecurityError("This document was not released because it failed a security check: "
                            + "; ".join(c.label for c in sec.failed) + ".")
    token = secrets.token_hex(10)                                   # 80 bits, URL-safe, no look-alike characters
    code = token[:8].upper()
    url = f"{public_base()}/verify/d/{token}"
    issued = datetime.now(timezone.utc).replace(microsecond=0)
    stamped = _STAMPERS[fmt](data, code, url, sec, title or kind, issued)
    content = content_sha256 or hashlib.sha256(data).hexdigest()
    file_sha = hashlib.sha256(stamped).hexdigest()
    conn.execute("INSERT INTO document_seals (token, business_id, doc_id, kind, title, fmt, content_sha256, file_sha256, checks, issued_at) "
                 "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                 (token, business_id, doc_id, kind, (title or kind)[:120], fmt, content, file_sha, json.dumps(sec.to_dict()), issued))
    conn.commit()
    store.audit_log({"event": "security_passed", "doc_id": doc_id, "business_id": business_id, "kind": kind, "fmt": fmt,
                     "sha256": file_sha, "metrics": {"checks": len(sec.checks)}})
    return Passport(stamped, token, code, url, sec, content, file_sha)


def link(conn: psycopg.Connection, token: str, doc_id: int) -> None:
    """Attach the stored document row once it exists, so the verify page can show its live review status."""
    conn.execute("UPDATE document_seals SET doc_id=%s WHERE token=%s", (doc_id, token))
    conn.commit()


def revoke(conn: psycopg.Connection, business_id: int, doc_id: int) -> int:
    """The owner withdraws a document: every file issued for it now verifies as withdrawn. Returns how many files."""
    n = conn.execute("UPDATE document_seals SET revoked_at=now() WHERE business_id=%s AND doc_id=%s AND revoked_at IS NULL",
                     (business_id, doc_id)).rowcount
    conn.commit()
    if n:
        store.audit_log({"event": "revoke", "doc_id": doc_id, "business_id": business_id})
    return n


def verify(conn: psycopg.Connection, token: str) -> Optional[dict]:
    r = conn.execute(
        "SELECT s.business_id, s.doc_id, s.kind, s.title, s.fmt, s.file_sha256, s.checks, s.issued_at, s.revoked_at, b.display_name "
        "FROM document_seals s JOIN businesses b ON b.id = s.business_id WHERE s.token=%s", (token,)).fetchone()
    if not r:
        return None
    bid, doc_id, kind, title, fmt, sha, checks, issued, revoked, name = r
    status = None
    if doc_id is not None:
        row = conn.execute("SELECT status FROM generated_documents WHERE id=%s AND business_id=%s", (doc_id, bid)).fetchone()
        status = row[0] if row else None
    return {"token": token, "kind": kind, "title": title, "fmt": fmt, "business": name, "issued_at": issued, "revoked": revoked is not None,
            "revoked_at": revoked, "review_status": status, "file_sha256": sha, "security": checks}


def file_matches(conn: psycopg.Connection, token: str, data: bytes) -> bool:
    row = conn.execute("SELECT file_sha256 FROM document_seals WHERE token=%s", (token,)).fetchone()
    return bool(row and hashlib.sha256(data).hexdigest() == row[0])


# ------------------------------------------------------------------------------------------------ the verify page
_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Verify a SaralcreditAI document</title><style>
:root{{--teal:#0B7A75;--deep:#075A57;--paper:#F2F7F6;--ink:#0E2A33;--mut:#4A6068;--ok:#1F8F4E;--bad:#B8400D}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 "Segoe UI",system-ui,sans-serif}}
main{{max-width:640px;margin:0 auto;padding:28px 16px 48px}}h1{{font-size:1.5rem;margin:0 0 4px;color:var(--deep)}}
.sub{{color:var(--mut);margin:0 0 20px}}.card{{background:#fff;border:1px solid #D3E1DE;border-radius:14px;padding:16px 18px;margin:0 0 14px}}
.badge{{display:inline-block;padding:3px 10px;border-radius:99px;font-weight:600;font-size:.85rem}}
.ok{{background:#DFF3E7;color:var(--ok)}}.bad{{background:#FBE3D6;color:var(--bad)}}.warn{{background:#FFF1D6;color:#8A5A00}}
table{{width:100%;border-collapse:collapse}}td{{padding:6px 0;border-bottom:1px solid #E6EFED;vertical-align:top}}
td:first-child{{color:var(--mut);width:42%}}code{{font-size:.8rem;word-break:break-all}}ul{{padding-left:1.1rem;margin:.4rem 0}}
button{{background:var(--teal);color:#fff;border:0;border-radius:10px;padding:10px 16px;font-size:1rem;cursor:pointer}}
.note{{color:var(--mut);font-size:.85rem}}</style></head><body><main>
<h1>Verify a SaralcreditAI document</h1><p class="sub">Check that the document you were given is the one SaralcreditAI issued.</p>
{body}<p class="note">{how}</p></main></body></html>"""


def render_page(info: Optional[dict], token: str, matched: Optional[bool] = None) -> str:
    e = html.escape
    if info is None:
        body = '<div class="card"><span class="badge bad">Not recognised</span><p>No document was issued with this code. Do not rely on the file.</p></div>'
        return _PAGE.format(body=body, how=e(HOW))
    sec = info["security"] or {}
    passed = bool(sec.get("passed"))
    if info["revoked"]:
        top = '<span class="badge bad">Withdrawn by the owner</span><p>The owner has withdrawn this document. Do not rely on it.</p>'
    else:
        top = '<span class="badge ok">Issued by SaralcreditAI</span>'
    review = {"reviewed": '<span class="badge ok">Reviewed by the owner</span>', "draft": '<span class="badge warn">Draft: not yet reviewed by the owner</span>'}.get(
        info["review_status"] or "", '<span class="badge warn">Prepared for the owner\'s review</span>')
    checks = "".join(f"<li>{'Passed' if c['passed'] else ('Failed' if c['hard'] else 'Note')}: {e(c['label'])}"
                     + (f" ({e(c['detail'])})" if c.get("detail") and not c["passed"] else "") + "</li>" for c in sec.get("checks", []))
    check_badge = f'<span class="badge {"ok" if passed else "bad"}">Security check {"passed" if passed else "failed"}</span>'
    match = ""
    if matched is not None:
        match = ('<div class="card"><span class="badge ok">This file is identical to the one issued</span></div>' if matched else
                 '<div class="card"><span class="badge bad">This file is NOT the one issued</span><p>It differs from the file SaralcreditAI issued. '
                 'Do not rely on it.</p></div>')
    issued = info["issued_at"].astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    body = (f'<div class="card">{top} {review}<table>'
            f'<tr><td>Document</td><td>{e(info["title"])} ({e(info["fmt"].upper())})</td></tr>'
            f'<tr><td>Business</td><td>{e(info["business"])}</td></tr><tr><td>Issued</td><td>{issued}</td></tr>'
            f'<tr><td>File fingerprint (SHA-256)</td><td><code>{e(info["file_sha256"])}</code></td></tr></table></div>'
            f'<div class="card">{check_badge}<ul>{checks}</ul></div>{match}'
            f'<div class="card"><b>Check your copy</b><p>Upload the file you were given. It must be identical to the one issued.</p>'
            f'<form method="post" enctype="multipart/form-data" action="/verify/d/{e(token)}/check"><input type="file" name="file" required> '
            f'<button type="submit">Check this file</button></form></div>')
    return _PAGE.format(body=body, how=e(HOW))
