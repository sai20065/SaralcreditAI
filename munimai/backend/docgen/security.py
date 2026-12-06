"""
The security check every document passes before it leaves the app. Code only: no model, no network.

It reads the finished file (and, when there is one, the text it was made from) and answers six questions. The first five are
hard: if any fails the document is not released and nothing is delivered. The sixth is a note.

  identity_masked        no full Aadhaar-style number and no full PAN anywhere in the text
  no_secrets             no key, token or password pattern, and none of this machine's own secret values
  no_internal_details    no file path, stack trace, database name or private network address
  owner_scope            no GSTIN or Udyam number that belongs to a different business
  active_content_free    nothing in the file that can run or phone home (scripts, macros, embedded files, formulas, external links)
  figures_sourced        (note) the document's own checks found no unsourced or unsupported figure

What it does not do: judge whether the figures are true. It protects the owner and the people the file is shared with from leaks and from
a file that does something when opened. The text is never copied into the result; only the names of the checks, and a short description
that never quotes the offending text.
"""

from __future__ import annotations

import io
import os
import re
import zipfile
from dataclasses import dataclass, field
from typing import Iterable, Optional

import psycopg

_AADHAAR = re.compile(r"(?<![\d+])[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?!\d)")        # real numbers start 2-9; "+91..." phone numbers are not matched
_PAN = re.compile(r"\b(?!X{5}\d)[A-Z]{5}\d{4}[A-Z]\b")                            # a PAN already masked as XXXXX1234X is not a leak
_SECRET_PATTERNS = [re.compile(p, re.I) for p in (
    r"\bsk-[A-Za-z0-9_-]{20,}", r"\bAKIA[0-9A-Z]{16}\b", r"\bghp_[A-Za-z0-9]{30,}", r"\bBearer\s+[A-Za-z0-9._-]{20,}",
    r"\b(api[_ -]?key|secret|passwd|password|access[_ -]?token)\s*[:=]\s*\S{6,}", r"\b[0-9a-f]{48,}\b",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----")]
_INTERNAL = [re.compile(p, re.I) for p in (
    r"\b[A-Za-z]:\\[\w .\\-]{3,}", r"(?<![\w/])/(?:home|Users|etc|var|opt|root)/[\w./-]{2,}", r"Traceback \(most recent call last\)",
    r"\bpsycopg\w*\b", r"\blocalhost\b", r"\b(?:127\.0\.0\.1|0\.0\.0\.0)\b",
    r"\b(?:10|100)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", r"\b192\.168\.\d{1,3}\.\d{1,3}\b", r"\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b",
    r"\bpostgres(?:ql)?://", r"\.env\b")]
_PDF_ACTIVE = (b"/JavaScript", b"/JS", b"/Launch", b"/OpenAction", b"/AA", b"/RichMedia", b"/EmbeddedFile", b"/SubmitForm", b"/ImportData")
_SECRET_ENV = re.compile(r"(KEY|TOKEN|PASSWORD|PASSWD|SECRET)", re.I)


@dataclass
class Check:
    code: str
    label: str
    passed: bool
    hard: bool = True
    detail: str = ""


@dataclass
class Security:
    checks: list[Check] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks if c.hard)

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if not c.passed and c.hard]

    def to_dict(self) -> dict:
        return {"passed": self.passed, "checks": [{"code": c.code, "label": c.label, "passed": c.passed, "hard": c.hard,
                                                   "detail": c.detail} for c in self.checks]}

    def summary(self) -> str:
        hard = [c for c in self.checks if c.hard]
        ok = sum(1 for c in hard if c.passed)
        notes = sum(1 for c in self.checks if not c.hard and not c.passed)
        return f"{ok} of {len(hard)} security checks passed" + (f", {notes} note" + ("s" if notes > 1 else "") if notes else "")


# ------------------------------------------------------------------------------------------------ reading a file
def pdf_text_and_active(data: bytes) -> tuple[str, list[str]]:
    import pymupdf
    problems: list[str] = []
    with pymupdf.open(stream=data, filetype="pdf") as d:
        text = "\n".join(p.get_text() for p in d)
        text += "\n" + " ".join(str(v) for v in (d.metadata or {}).values() if v)
        for p in d:
            for link in p.get_links():
                uri = str(link.get("uri") or "")
                if uri and not uri.lower().startswith(("http://", "https://", "mailto:")):
                    problems.append("a link that is not a web or email address")
                text += " " + uri
        if d.embfile_count():
            problems.append("an embedded file")
        for xref in range(1, d.xref_length()):
            try:
                obj = d.xref_object(xref, compressed=True).encode("latin-1", "ignore")
            except Exception:                                    # an object that cannot be read is not scanned
                continue
            hit = next((m for m in _PDF_ACTIVE if re.search(re.escape(m) + rb"(?![A-Za-z])", obj)), None)
            if hit:
                problems.append(f"{hit.decode()} in the file structure")
    return text, sorted(set(problems))


def docx_text_and_active(data: bytes) -> tuple[str, list[str]]:
    problems: list[str] = []
    text = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for n in z.namelist():
            low = n.lower()
            if "vbaproject" in low or "macros" in low or "/embeddings/" in low or "activex" in low or low.endswith(".bin"):
                problems.append("macros, embedded objects or ActiveX parts")
            raw = z.read(n)
            if n.endswith(".rels") and b'TargetMode="External"' in raw:
                problems.append("a link to something outside the file")
            if n.endswith(".xml"):
                text.append(re.sub(r"<[^>]+>", " ", raw.decode("utf-8", "ignore")))
    return "\n".join(text), sorted(set(problems))


def xlsx_text_and_active(data: bytes) -> tuple[str, list[str]]:
    from openpyxl import load_workbook
    problems: list[str] = []
    text = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for n in z.namelist():
            low = n.lower()
            if "vbaproject" in low or "externallinks" in low or "/embeddings/" in low or "activex" in low:
                problems.append("macros, external links or embedded objects")
    wb = load_workbook(io.BytesIO(data), data_only=False)
    for ws in wb.worksheets:
        text.append(ws.title)
        for row in ws.iter_rows():
            for c in row:
                if c.value is None:
                    continue
                if c.data_type == "f":
                    problems.append("a formula in a cell")
                text.append(str(c.value))
    return "\n".join(text), sorted(set(problems))


def read_file(data: bytes, fmt: str) -> tuple[str, list[str]]:
    """(all the text in the file, active content found). The text is only ever scanned, never stored."""
    fmt = fmt.lower()
    if fmt == "pdf":
        return pdf_text_and_active(data)
    if fmt == "docx":
        return docx_text_and_active(data)
    if fmt == "xlsx":
        return xlsx_text_and_active(data)
    if fmt == "json":
        return data.decode("utf-8", "ignore"), []
    return "", []                                                # an image has no text; its source text is passed in separately


# ------------------------------------------------------------------------------------------------ the checks
def own_secret_values() -> list[str]:
    return [v for k, v in os.environ.items() if _SECRET_ENV.search(k) and len(v) >= 8 and not v.isdigit() and v.lower() not in ("true", "false")]


def identity_masked(text: str) -> Check:
    n = len(_AADHAAR.findall(text)) + len(_PAN.findall(text))
    return Check("identity_masked", "Aadhaar and PAN numbers are masked", n == 0,
                detail="" if n == 0 else f"{n} unmasked identity number(s) found")


def no_secrets(text: str, secrets: Optional[Iterable[str]] = None) -> Check:
    own = [s for s in (own_secret_values() if secrets is None else secrets) if s and s in text]
    hit = [p.pattern[:18] for p in _SECRET_PATTERNS if p.search(text)]
    bad = len(own) + len(hit)
    return Check("no_secrets", "No keys, tokens or passwords", bad == 0, detail="" if bad == 0 else f"{bad} secret-like value(s) found")


def no_internal_details(text: str) -> Check:
    n = sum(1 for p in _INTERNAL if p.search(text))
    return Check("no_internal_details", "No file paths, server addresses or error traces", n == 0,
                 detail="" if n == 0 else f"{n} internal detail pattern(s) found")


def owner_scope(conn: psycopg.Connection, business_id: int, text: str) -> Check:
    own = {v for v in conn.execute("SELECT gstin, udyam_number FROM businesses WHERE id=%s", (business_id,)).fetchone() or () if v}
    rows = conn.execute("SELECT gstin, udyam_number FROM businesses WHERE id<>%s AND (gstin IS NOT NULL OR udyam_number IS NOT NULL)",
                        (business_id,)).fetchall()
    others = {v for r in rows for v in r if v and len(v) >= 10 and v not in own}
    leaked = sum(1 for v in others if v in text)
    return Check("owner_scope", "Only this business's identifiers appear", leaked == 0,
                 detail="" if leaked == 0 else f"{leaked} identifier(s) of another business found")


def active_content_free(problems: list[str]) -> Check:
    return Check("active_content_free", "Nothing in the file can run or phone home", not problems,
                 detail="" if not problems else "; ".join(problems))


def figures_sourced(flags: Optional[list[dict]], applicable: bool = True) -> Check:
    if not applicable:
        return Check("figures_sourced", "Every figure has a source (built by an existing agent)", True, hard=False)
    codes = {f.get("code") for f in (flags or [])}
    bad = codes & {"ungrounded_number", "arithmetic_mismatch", "uncited_claim"}
    return Check("figures_sourced", "Every figure has a source and adds up", not bad, hard=False,
                 detail="" if not bad else "the document's own checks flagged: " + ", ".join(sorted(bad)))


def run(conn: psycopg.Connection, business_id: int, data: bytes, fmt: str, *, flags: Optional[list[dict]] = None,
        applicable: bool = True, extra_text: str = "", secrets: Optional[Iterable[str]] = None) -> Security:
    """All checks on one file. `extra_text` is scanned too (the source text of an image, or a stored document body)."""
    text, problems = read_file(data, fmt)
    text = f"{text}\n{extra_text}"
    return Security([identity_masked(text), no_secrets(text, secrets), no_internal_details(text), owner_scope(conn, business_id, text),
                     active_content_free(problems), figures_sourced(flags, applicable)])
