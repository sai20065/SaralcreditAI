#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate real PDFs through the live SaralcreditAI app and download them.
Phase 4 'PDF generation' — nothing is mocked; each file comes from the app."""
import json, urllib.request, sys
from pathlib import Path

BASE = "http://127.0.0.1:8088"
MID = "demo-kavitha-2026"
OUT = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/13_Generated_PDF_Reports")
OUT.mkdir(parents=True, exist_ok=True)
H = {"Content-Type": "application/json", "X-Munim-Id": MID}

def post(path, body):
    req = urllib.request.Request(BASE+path, data=json.dumps(body).encode(), headers=H, method="POST")
    return json.loads(urllib.request.urlopen(req, timeout=180).read().decode())

def get_bytes(path):
    req = urllib.request.Request(BASE+path, headers={"X-Munim-Id": MID})
    return urllib.request.urlopen(req, timeout=120).read()

# 1) consent on (needed for profile / credit / scheme)
print("consent:", post("/sim/consent", {"on": True}))

JOBS = [
    ("business_profile", {}),
    ("credit_summary", {"context": {"bank": "Karnataka Grameena Demo Bank"}}),
    ("scheme_eligibility", {}),
    ("compliance_checklist", {}),
    ("receivables_report", {}),
    ("gst_summary", {}),
    ("monthly_report", {}),
    ("bank_ready_pack", {}),
]
manifest = []
for kind, extra in JOBS:
    body = {"kind": kind, "fmt": "pdf", **extra}
    try:
        r = post("/sim/docgen", body)
    except Exception as e:
        print(f"[FAIL] {kind}: {e}"); manifest.append({"kind": kind, "error": str(e)}); continue
    if r.get("error") or r.get("clarify"):
        print(f"[skip] {kind}: {r.get('error') or 'needs clarify'}"); manifest.append({"kind": kind, "error": r.get("error") or "clarify"}); continue
    data = get_bytes(r["url"])
    fn = OUT / f"{kind}.pdf"
    fn.write_bytes(data)
    passport = r.get("passport") or {}
    manifest.append({"kind": kind, "file": fn.name, "bytes": len(data), "status": r.get("status"),
                     "flags": r.get("flags"), "passport": passport})
    print(f"[ok] {kind:22s} {len(data):>7} bytes  status={r.get('status')}  hash={ (passport.get('sha256') or passport.get('hash') or '')[:16] }")

(OUT / "generation_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
print("\nmanifest ->", OUT / "generation_manifest.json")
print("pdfs in folder:", sorted(p.name for p in OUT.glob("*.pdf")))
