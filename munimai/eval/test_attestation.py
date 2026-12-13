"""
Tests for the PKI attestation layer (backend/agents/attestation.py) and its
integration with the Certificate of Assurance.

Addresses the roundtable's CISO concern: a certificate must be provably *issued
by SaralcreditAI*, verifiable offline, and must fail verification the instant any
signed field is altered. Also checks the CCO fix — the tri-lingual disclaimer on
the certificate face.
"""

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.agents import assurance as A  # noqa: E402
from backend.agents import attestation as AT  # noqa: E402
from test_assurance import strong_file  # noqa: E402

pytestmark = pytest.mark.skipif(not AT.available(), reason="cryptography not installed on this host")


def _signed_cert():
    r = A.assure(strong_file(), signer=AT.default_signer())
    assert r["certificate"], "strong_file should be ready to seal"
    return r["certificate"]


def test_certificate_is_signed_and_verifies():
    cert = _signed_cert()
    sig = cert["signature"]
    assert sig["alg"] == "Ed25519"
    assert sig["signed_fields"] == AT.SIGNED_FIELDS
    v = AT.verify_cert(cert)
    assert v["ok"] and v["issuer"] == "SaralcreditAI"
    assert v["key_id"] == AT.public_key()["key_id"]


def test_signature_is_deterministic_across_owner_and_bank_sides():
    # assure() runs identically on both sides and must mint the same signed cert.
    a = A.assure(strong_file(), signer=AT.default_signer())["certificate"]
    b = A.assure(strong_file(), signer=AT.default_signer())["certificate"]
    assert a["id"] == b["id"]
    assert a["signature"]["value_b64"] == b["signature"]["value_b64"]


@pytest.mark.parametrize("field,newval", [
    ("content_hash", "sha256:deadbeef"),
    ("grade", "fully_assured_but_fake"),
    ("id", "SCAI-0000000000"),
    ("caveats", ["forged caveat"]),
])
def test_tampering_any_signed_field_fails_verification(field, newval):
    cert = copy.deepcopy(_signed_cert())
    cert[field] = newval
    v = AT.verify_cert(cert)
    assert not v["ok"]


def test_wrong_pinned_key_is_rejected():
    cert = _signed_cert()
    v = AT.verify_cert(cert, trusted_key_id="0000000000000000")
    assert not v["ok"] and "pinned" in v["reason"]


def test_unsigned_certificate_reports_unsigned():
    cert = A.assure(strong_file())["certificate"]  # no signer -> pure path
    assert "signature" not in cert
    v = AT.verify_cert(cert)
    assert not v["ok"] and "unsigned" in v["reason"]


def test_certificate_carries_trilingual_disclaimer():
    cert = _signed_cert()
    disc = cert["disclaimer"]
    assert set(disc) == {"en", "hi", "kn"}
    assert all(disc[k].strip() for k in disc)
    assert "not a government endorsement" in disc["en"].lower()


def test_issuer_public_key_is_exposed_for_pinning():
    pub = AT.public_key()
    assert pub["available"] and pub["alg"] == "Ed25519"
    assert len(pub["key_id"]) == 16 and pub["public_key_b64"]
