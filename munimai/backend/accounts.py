"""Owner accounts: phone-number login, sessions, profile and business images.

The phone number is NOT verified (no OTP step yet), so anyone who knows a number can open that account.
An account never attaches to an existing WhatsApp or visitor business for that number; it gets its own.
"""

from __future__ import annotations

import hashlib
import io
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import psycopg
from psycopg.types.json import Jsonb

SESSION_DAYS = 30
MAX_IMAGE_PIXELS = 40_000_000

SECTORS = {  # key -> (label shown to banks, marketplace filter key)
    "paper_products": ("Paper products manufacturing", "manuf"),
    "manufacturing": ("Manufacturing", "manuf"),
    "garments": ("Tailoring and garments", "tailoring"),
    "kirana": ("Kirana and retail", "kirana"),
    "food": ("Food and catering", "food"),
    "services": ("Services", "services"),
}
DISTRICTS = ("Bengaluru", "Mysuru", "Hubli", "Other")
IMAGE_KINDS = ("photo", "logo")

_UNSAFE = re.compile(r"[<>\"`\x00-\x1f\x7f]")


def clean(value, limit: int = 80) -> str:
    """Owner-typed text is shown on the lender's screen, so markup characters are dropped."""
    return " ".join(_UNSAFE.sub(" ", str(value or "")).split())[:limit]


def normalize_phone(raw: str) -> Optional[str]:
    digits = re.sub(r"[\s\-()]", "", str(raw or ""))
    m = re.fullmatch(r"(?:\+91|91|0)?([6-9]\d{9})", digits)
    return "+91" + m.group(1) if m else None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def login(conn: psycopg.Connection, phone: str, name: str = "") -> dict:
    """Find or create the owner and their business, and open a session. ``phone`` must already be normalized."""
    name = clean(name, 60)
    row = conn.execute(
        "INSERT INTO owners (phone, name) VALUES (%s,%s) ON CONFLICT (phone) DO UPDATE SET last_login_at=now()"
        " RETURNING id, (xmax = 0)", (phone, name)).fetchone()
    owner_id, is_new = row[0], row[1]
    biz = conn.execute("SELECT id FROM businesses WHERE owner_id=%s", (owner_id,)).fetchone()
    if not biz:
        biz = conn.execute(
            "INSERT INTO businesses (whatsapp_phone, display_name, language, is_synthetic, owner_id)"
            " VALUES (%s,'My business','kn',FALSE,%s) RETURNING id", (f"acct:{owner_id}", owner_id)).fetchone()
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO owner_sessions (token_hash, owner_id, expires_at) VALUES (%s,%s,%s)",
                 (_hash(token), owner_id, datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)))
    return {"owner_id": owner_id, "business_id": biz[0], "token": token, "is_new": is_new}


def resolve(conn: psycopg.Connection, token: str) -> Optional[tuple[int, int]]:
    """(owner_id, business_id) for a live session, else None."""
    if not token or len(token) > 200:
        return None
    row = conn.execute(
        "SELECT s.owner_id, b.id FROM owner_sessions s JOIN businesses b ON b.owner_id = s.owner_id"
        " WHERE s.token_hash=%s AND s.revoked_at IS NULL AND s.expires_at > now()", (_hash(token),)).fetchone()
    return (row[0], row[1]) if row else None


def logout(conn: psycopg.Connection, token: str) -> None:
    conn.execute("UPDATE owner_sessions SET revoked_at=now() WHERE token_hash=%s AND revoked_at IS NULL", (_hash(token or ""),))


def profile(conn: psycopg.Connection, bid: int) -> dict:
    r = conn.execute(
        "SELECT o.phone, o.name, b.display_name, b.gstin, b.udyam_number, b.language, b.attrs, o.last_login_at"
        " FROM businesses b JOIN owners o ON o.id=b.owner_id WHERE b.id=%s", (bid,)).fetchone()
    attrs = r[6] or {}
    images = {k: f"/media/business/{bid}/{k}?v={s[:8]}" for k, s in
              conn.execute("SELECT kind, sha256 FROM business_images WHERE business_id=%s", (bid,))}
    return {"phone": r[0], "owner_name": r[1], "business_name": "" if r[2] == "My business" else r[2], "gstin": r[3] or "",
            "udyam": r[4] or "", "language": r[5], "pan": attrs.get("pan", ""), "sector": attrs.get("sector_key", ""),
            "district": attrs.get("district", ""), "area": attrs.get("area", ""), "pincode": attrs.get("pincode", ""),
            "loan_amount": attrs.get("loan_amount") or "", "loan_purpose": attrs.get("loan_purpose", ""),
            "images": images, "last_login_at": r[7].isoformat()}


def save_profile(conn: psycopg.Connection, bid: int, body: dict) -> dict:
    """Validate and store. Returns {"error": ...} or the saved profile."""
    name = clean(body.get("business_name"))
    if not name:
        return {"error": "Enter your business name."}
    gstin = clean(body.get("gstin"), 15).upper()
    udyam = clean(body.get("udyam"), 19).upper()
    pan = clean(body.get("pan"), 10).upper()
    pincode = clean(body.get("pincode"), 6)
    sector = body.get("sector") if body.get("sector") in SECTORS else ""
    district = body.get("district") if body.get("district") in DISTRICTS else ""
    if gstin and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]", gstin):
        return {"error": "That GSTIN does not look right. It has 15 characters."}
    if udyam and not re.fullmatch(r"UDYAM-[A-Z]{2}-\d{2}-\d{7}", udyam):
        return {"error": "The Udyam number looks like UDYAM-KR-03-0012345."}
    if pan and not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan):
        return {"error": "The PAN looks like ABCDE1234F."}
    if pincode and not re.fullmatch(r"\d{6}", pincode):
        return {"error": "The PIN code has 6 digits."}
    try:
        amount = int(float(str(body.get("loan_amount") or 0).replace(",", "")))
    except (ValueError, OverflowError):
        return {"error": "Enter the loan amount as a number."}
    if not 0 <= amount <= 100_000_000:
        return {"error": "Enter a loan amount up to 10 crore."}
    attrs = {"pan": pan, "sector_key": sector, "sector": SECTORS[sector][0] if sector else "", "district": district,
             "area": clean(body.get("area"), 60), "pincode": pincode, "loan_amount": amount or None,
             "loan_purpose": clean(body.get("loan_purpose"), 120)}
    conn.execute("UPDATE businesses SET display_name=%s, gstin=%s, udyam_number=%s, attrs = coalesce(attrs,'{}'::jsonb) || %s WHERE id=%s",
                 (name, gstin or None, udyam or None, Jsonb(attrs), bid))
    owner_name = clean(body.get("owner_name"), 60)
    if owner_name:
        conn.execute("UPDATE owners SET name=%s WHERE id=(SELECT owner_id FROM businesses WHERE id=%s)", (owner_name, bid))
    return profile(conn, bid)


def to_jpeg(data: bytes, max_side: int = 1280) -> bytes:
    """Decode any supported photo, apply its rotation, shrink it and re-encode. Drops EXIF, including GPS."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > MAX_IMAGE_PIXELS:
            raise ValueError("image too large")
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((max_side, max_side))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=85)
        return out.getvalue()


def save_image(conn: psycopg.Connection, bid: int, kind: str, data: bytes) -> str:
    jpeg = to_jpeg(data, 1280 if kind == "photo" else 512)
    sha = hashlib.sha256(jpeg).hexdigest()
    conn.execute(
        "INSERT INTO business_images (business_id, kind, jpeg, sha256) VALUES (%s,%s,%s,%s)"
        " ON CONFLICT (business_id, kind) DO UPDATE SET jpeg=EXCLUDED.jpeg, sha256=EXCLUDED.sha256, updated_at=now()",
        (bid, kind, jpeg, sha))
    return f"/media/business/{bid}/{kind}?v={sha[:8]}"
