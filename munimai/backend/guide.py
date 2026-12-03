"""
The screen guide: given the outline of the page the owner is looking at
(headings, field labels, button names; never what is typed), say which of the
owner's stored details belong where. No model is used here, and nothing on the
page is operated.

The extension sends the outline to this machine only. Page text is untrusted.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

import psycopg

from .agents import fit as _fit
from .docstore import mask_ids

# Government, scheme and bank sites. A host matches itself and its subdomains.
SITES = (
    "gov.in", "nic.in", "mudra.org.in", "cgtmse.in", "sidbi.in", "nsic.co.in", "standupmitra.in",
    "jansamarth.in", "sbi.co.in", "onlinesbi.sbi", "bankofbaroda.in", "canarabank.com",
    "unionbankofindia.co.in", "pnbindia.in", "karnatakabank.com",
)
LOCAL_HOSTS = ("127.0.0.1", "localhost")
MAX_HEADINGS, MAX_FIELDS, MAX_BUTTONS, MAX_CHARS = 20, 80, 20, 120

# Checked first: SaralCredit holds none of these and never fills them.
SENSITIVE = re.compile(
    r"aadh?aar|आधार|\bpan\b|\botp\b|one[- ]time|password|captcha|\bcvv\b|\bm?pin\b(?!\s*code)|"
    r"account\s*(no|number)|\bifsc\b|card\s*number", re.I)

# (detail key, label pattern); the first match wins.
FIELDS = (
    ("gstin", r"\bgstin\b|\bgst\s*(no\b|number|registration)"),
    ("udyam", r"\budyam\b"),
    ("name", r"name\s+of\s+(the\s+)?(enterprise|unit|business|firm|organi[sz]ation)|"
             r"\b(enterprise|business|firm|unit)\s+name"),
    ("loan_amount", r"loan\s+amount|amount\s+of\s+loan|loan\s+required"),
    ("turnover", r"\bturnover\b"),
    ("entity_type", r"type\s+of\s+(organi[sz]ation|enterprise|entity)|constitution\s+of"),
    ("msme_category", r"(msme|enterprise)\s+(category|classification|size)"),
    ("activity", r"(nature|type)\s+of\s+(activity|business)|major\s+activity"),
    ("gender", r"\bgender\b"),
    ("category", r"(social|caste)\s+category"),
    ("education", r"education|qualification"),
    ("age", r"\bage\b"),
)


def allowed_site(url: str) -> bool:
    parts = urlsplit(url or "")
    host = (parts.hostname or "").lower()
    if host in LOCAL_HOSTS:
        return parts.scheme in ("http", "https")
    return parts.scheme == "https" and any(host == s or host.endswith("." + s) for s in SITES)


def _mask(text: str) -> str:
    """Identity numbers, phone numbers and e-mail addresses that show up in page text."""
    text = mask_ids(text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text)
    return re.sub(r"(?<!\d)(\+?91[- ]?)?[6-9]\d{9}(?!\d)", "[phone]", text)


def clean_outline(body: dict) -> dict:
    def texts(key: str, limit: int) -> list[str]:
        values = body.get(key) if isinstance(body.get(key), list) else []
        out = []
        for v in values:
            t = _mask(" ".join(str(v).split()))[:MAX_CHARS]
            if t and t not in out:
                out.append(t)
        return out[:limit]

    return {"url": str(body.get("url") or "")[:500], "title": _mask(str(body.get("title") or ""))[:MAX_CHARS],
            "headings": texts("headings", MAX_HEADINGS), "fields": texts("fields", MAX_FIELDS),
            "buttons": texts("buttons", MAX_BUTTONS)}


def details(conn: psycopg.Connection, bid: int) -> dict[str, tuple[str, str]]:
    """key -> (value to show, where it came from), only for what is really on file."""
    name, gstin, udyam, attrs = conn.execute(
        "SELECT display_name, gstin, udyam_number, attrs FROM businesses WHERE id=%s", (bid,)).fetchone()
    out: dict[str, tuple[str, str]] = {}
    if name and name != "My business":
        out["name"] = (name, "From your profile")
    if gstin:
        out["gstin"] = (gstin, "From your profile")
    if udyam:
        out["udyam"] = (udyam, "From your profile")
    for key, _, kind, options in _fit.FIELDS:
        value = (attrs or {}).get(key)
        if value in (None, ""):
            continue
        if kind == "choice":
            value = dict(options).get(value, value)
        elif kind == "number":
            value = f"{float(value):.0f}"
        else:
            continue
        out[key] = (str(value), "From your eligibility answers")
    turnover = _fit.FitAgent(conn).context(bid)["turnover_rupees"]  # None without consent
    if turnover:
        out["turnover"] = (f"{turnover:.0f}", "Money in over 12 months, from your books; not an audited turnover")
    return out


def read_page(conn: psycopg.Connection, bid: int, outline: dict) -> dict:
    if not allowed_site(outline["url"]):
        return {"allowed": False, "fill": [], "type_yourself": [], "other": [], "buttons": []}
    have = details(conn, bid)
    fill, secret, other = [], [], []
    for label in outline["fields"]:
        if SENSITIVE.search(label):
            secret.append(label)
            continue
        key = next((k for k, pattern in FIELDS if re.search(pattern, label, re.I)), None)
        if key and key in have:
            fill.append({"label": label, "value": have[key][0], "source": have[key][1]})
        else:
            other.append(label)
    return {"allowed": True, "fill": fill, "type_yourself": secret, "other": other, "buttons": outline["buttons"]}
