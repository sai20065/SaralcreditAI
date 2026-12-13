"""
Attestation — PKI signing for the Certificate of Assurance.

Addresses the CISO's roundtable concern: the certificate's ``content_hash`` is a
SHA-256 digest, which proves the data was *not tampered with* but does **not**
prove *who issued it*. Anyone can recompute that hash. A bank needs to verify,
offline and without trusting our server at request time, that a given
certificate was really minted by SaralcreditAI.

So we sign the certificate's **deterministic** fields with an Ed25519 private
key held by the issuer and ship the signature + the issuer public key on the
certificate itself. A bank (or anyone) can then verify the signature with a
vendored public key, no network call needed.

Why only the deterministic fields? ``assurance.assure()`` runs identically on the
owner side (before sealing) and the bank side (after unlocking), and must produce
the *same* certificate both times. ``issued_at`` is wall-clock and differs per
call, so it is excluded from the signed payload; ``id`` and ``content_hash`` are
content-derived and stable, so signing those binds the signature to exactly the
sealed facts.

Key handling:
  * Ed25519 (RFC 8032) via the ``cryptography`` library — compact, deterministic
    signatures, fast offline verification.
  * The private key lives at ``backend/keys/attestation_ed25519.key`` (raw 32
    bytes, hex). It is generated once on first use and must never be committed.
  * ``key_id`` is the first 16 hex chars of SHA-256 over the raw public key — a
    short fingerprint a bank can pin.

This module is import-safe: if ``cryptography`` is missing it degrades to a
no-signer (certificates are still minted, just unsigned) rather than crashing the
gateway.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
from typing import Callable, Optional

_KEY_DIR = Path(__file__).resolve().parent.parent / "keys"
_KEY_FILE = _KEY_DIR / "attestation_ed25519.key"

ALG = "Ed25519"
# The deterministic certificate fields the signature binds to. issued_at is
# intentionally excluded (wall-clock, differs per call); everything here is
# content-derived and identical on the owner and bank sides.
SIGNED_FIELDS = ["id", "content_hash", "grade", "caveats"]

try:  # cryptography is optional; the trust layer must not hard-crash without it.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )
    from cryptography.exceptions import InvalidSignature
    _HAVE_CRYPTO = True
except Exception:  # pragma: no cover - exercised only on hosts without the lib
    _HAVE_CRYPTO = False


def available() -> bool:
    """True when real Ed25519 signing/verification is possible on this host."""
    return _HAVE_CRYPTO


def _payload(cert: dict) -> bytes:
    """Canonical bytes for the signed fields — stable key order, UTF-8."""
    body = {k: cert.get(k) for k in SIGNED_FIELDS}
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _key_id(raw_pub: bytes) -> str:
    return hashlib.sha256(raw_pub).hexdigest()[:16]


def _load_or_create_sk() -> "Ed25519PrivateKey":
    """Load the issuer private key, generating and persisting one on first use."""
    if _KEY_FILE.exists():
        raw = bytes.fromhex(_KEY_FILE.read_text().strip())
        return Ed25519PrivateKey.from_private_bytes(raw)
    sk = Ed25519PrivateKey.generate()
    raw = sk.private_bytes_raw()
    _KEY_DIR.mkdir(parents=True, exist_ok=True)
    _KEY_FILE.write_text(raw.hex())
    try:  # best-effort tighten perms (POSIX); harmless no-op on Windows
        os.chmod(_KEY_FILE, 0o600)
    except Exception:
        pass
    return sk


# --- module-level signer, loaded lazily and cached -------------------------
_SK: Optional["Ed25519PrivateKey"] = None
_RAW_PUB: Optional[bytes] = None


def _ensure_key() -> None:
    global _SK, _RAW_PUB
    if _SK is None:
        _SK = _load_or_create_sk()
        _RAW_PUB = _SK.public_key().public_bytes_raw()


def public_key() -> dict:
    """Issuer public key + fingerprint, for out-of-band trust / pinning."""
    if not _HAVE_CRYPTO:
        return {"alg": ALG, "available": False}
    _ensure_key()
    return {
        "alg": ALG,
        "available": True,
        "key_id": _key_id(_RAW_PUB),
        "public_key_b64": base64.b64encode(_RAW_PUB).decode(),
    }


def sign_cert(cert: dict) -> Optional[dict]:
    """Return the signature block for a certificate, or None if signing is off."""
    if not _HAVE_CRYPTO or not cert:
        return None
    _ensure_key()
    sig = _SK.sign(_payload(cert))
    return {
        "alg": ALG,
        "key_id": _key_id(_RAW_PUB),
        "signed_fields": list(SIGNED_FIELDS),
        "value_b64": base64.b64encode(sig).decode(),
        "public_key_b64": base64.b64encode(_RAW_PUB).decode(),
    }


def default_signer() -> Optional[Callable[[dict], Optional[dict]]]:
    """A signer callable for assurance.assure(signer=...), or None when unavailable."""
    return sign_cert if _HAVE_CRYPTO else None


def verify_cert(cert: dict, trusted_key_id: Optional[str] = None) -> dict:
    """Verify a certificate's signature offline.

    Recomputes the signed payload from the certificate's own deterministic
    fields and checks the Ed25519 signature against the public key carried on the
    signature block. If ``trusted_key_id`` is given, the certificate's key
    fingerprint must also match it (pin the issuer).
    """
    if not cert or not isinstance(cert, dict):
        return {"ok": False, "reason": "no certificate supplied"}
    sig = cert.get("signature")
    if not sig:
        return {"ok": False, "reason": "certificate is unsigned"}
    if not _HAVE_CRYPTO:
        return {"ok": False, "reason": "no verification library available on this host"}
    if sig.get("alg") != ALG:
        return {"ok": False, "reason": "unsupported signature algorithm: " + str(sig.get("alg"))}
    try:
        raw_pub = base64.b64decode(sig["public_key_b64"])
        value = base64.b64decode(sig["value_b64"])
    except Exception:
        return {"ok": False, "reason": "malformed signature encoding"}
    kid = _key_id(raw_pub)
    if trusted_key_id and kid != trusted_key_id:
        return {"ok": False, "reason": "signing key is not the pinned issuer key", "key_id": kid}
    try:
        Ed25519PublicKey.from_public_bytes(raw_pub).verify(value, _payload(cert))
    except InvalidSignature:
        return {"ok": False, "reason": "signature does not match the certificate contents", "key_id": kid}
    except Exception as e:  # pragma: no cover
        return {"ok": False, "reason": "verification error: " + str(e), "key_id": kid}
    return {
        "ok": True,
        "key_id": kid,
        "issuer": "SaralcreditAI",
        "signed_fields": sig.get("signed_fields", list(SIGNED_FIELDS)),
        "detail": "Ed25519 signature valid — this certificate was issued by the holder of key " + kid,
    }
