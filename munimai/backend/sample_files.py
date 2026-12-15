"""Which made-up sample files may carry a signed certificate.

sim_ui_bank/data.js is the source; regenerate after editing it:  python -m backend.sample_files
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from .agents.inspectors import _figure

_ROOT = Path(__file__).resolve().parent.parent
REGISTRY = _ROOT / "backend" / "sample_fingerprints.json"


def fingerprint(file: dict) -> str:
    """Covers everything a certificate attests: the evidence and the figures the inspectors read."""
    body = {"id": file.get("id"), "expiryDays": file.get("expiryDays"), "evidence": file.get("evidence"),
            "figures": [_figure(file, k) for k in ("inflow", "margin", "EMI", "GST")]}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def load_from_data_js() -> list[dict]:
    script = "global.window={};require(process.argv[1]);process.stdout.write(JSON.stringify(window.FILES))"
    out = subprocess.run(["node", "-e", script, str(_ROOT / "sim_ui_bank" / "data.js")],
                         capture_output=True, check=True, encoding="utf-8", timeout=30)
    return json.loads(out.stdout)


def is_registered(file: dict) -> bool:
    try:
        known = json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return fingerprint(file) in known


if __name__ == "__main__":
    prints = sorted(fingerprint(f) for f in load_from_data_js())
    REGISTRY.write_text(json.dumps(prints, indent=1) + "\n", encoding="utf-8")
    print(f"registered {len(prints)} sample files")
