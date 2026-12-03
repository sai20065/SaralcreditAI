"""
The documentation system's feedback loop: what real use says about each document recipe.

It reads what is already stored for every generated document (flag codes, the status of each section, the owner's rating)
and reports, per kind of document, where it is weak. It is a report for the people who maintain the recipes, not an
automatic tuner:

- It counts. No owner name, figure, note or document text appears in its output, so the report is safe to share.
- It never edits a recipe (doc_skills/<kind>/SKILL.md) or the frozen thresholds (thresholds.json). A person reads the report,
  changes a recipe on purpose, and the next report shows whether the weak spot moved.
- It is not exposed over the API: it spans every owner's documents, which no single owner may see.

Run (from munimai/):  python -m backend.docgen.learn            # readable table
                      python -m backend.docgen.learn --json     # the same, as JSON
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from typing import Iterable, Optional

import psycopg

MIN_DOCS = 3                      # below this many documents a share means nothing, so no weak spot is called
WEAK_SECTION_SHARE = 0.5          # a section with no usable data in half or more of the documents
LOW_RATING = 3.5                  # mean rating under this, with at least MIN_DOCS ratings
CODE_ALERT = ("ungrounded_number", "arithmetic_mismatch", "uncited_claim")     # checks that should never fire in real use


def _sections(ir: Optional[dict]) -> list[tuple[str, str]]:
    out = []
    for s in (ir or {}).get("sections", []) or []:
        if isinstance(s, dict) and s.get("key"):
            out.append((str(s["key"]), str(s.get("status", ""))))
    return out


def collect(conn: psycopg.Connection, business_ids: Optional[Iterable[int]] = None) -> dict:
    """Counts per kind, from stored documents. `business_ids` narrows it (tests, or one business); None means all."""
    sql = "SELECT kind, status, rating, flags, ir FROM generated_documents"
    args: tuple = ()
    if business_ids is not None:
        ids = list(business_ids)
        sql += " WHERE business_id = ANY(%s)"
        args = (ids,)
    kinds: dict[str, dict] = defaultdict(lambda: {"n": 0, "reviewed": 0, "ratings": [], "with_flags": 0,
                                                  "codes": Counter(), "sections": Counter(), "insufficient": Counter()})
    for kind, status, rating, flags, ir in conn.execute(sql, args).fetchall():
        k = kinds[kind]
        k["n"] += 1
        k["reviewed"] += status == "reviewed"
        if rating:
            k["ratings"].append(int(rating))
        codes = {str(f.get("code")) for f in (flags or []) if isinstance(f, dict) and f.get("code")}
        k["with_flags"] += bool(codes)
        k["codes"].update(codes)
        for key, st in _sections(ir):
            k["sections"][key] += 1
            k["insufficient"][key] += st == "insufficient"
    return kinds


def report(conn: psycopg.Connection, business_ids: Optional[Iterable[int]] = None) -> dict:
    raw = collect(conn, business_ids)
    kinds, weak = {}, []
    for kind, k in sorted(raw.items()):
        n = k["n"]
        mean = round(sum(k["ratings"]) / len(k["ratings"]), 2) if k["ratings"] else None
        kinds[kind] = {"documents": n, "reviewed": k["reviewed"], "rated": len(k["ratings"]), "mean_rating": mean,
                       "with_flags": k["with_flags"], "flag_codes": dict(sorted(k["codes"].items())),
                       "insufficient_by_section": {s: c for s, c in sorted(k["insufficient"].items()) if c}}
        for code in CODE_ALERT:
            if k["codes"].get(code):
                weak.append({"kind": kind, "severity": "high", "what": f"'{code}' fired in {k['codes'][code]} of {n} documents",
                             "check": "A code check that should never fire did. Find the document with this flag and fix its section builder before anything else."})
        if mean is not None and len(k["ratings"]) >= MIN_DOCS and mean < LOW_RATING:
            weak.append({"kind": kind, "severity": "medium", "what": f"owners rate it {mean} out of 5 on average ({len(k['ratings'])} ratings)",
                         "check": "Read the owners' notes for this kind (they are stored with the documents and deliberately not copied here), "
                                  "then adjust the recipe's summary instructions or sections."})
        if n >= MIN_DOCS:
            for sec, total in sorted(k["sections"].items()):
                share = k["insufficient"][sec] / total if total else 0
                if share >= WEAK_SECTION_SHARE:
                    weak.append({"kind": kind, "severity": "medium", "section": sec,
                                 "what": f"section '{sec}' had too little data to fill in {k['insufficient'][sec]} of {total} documents",
                                 "check": "Is the recipe asking for something owners usually cannot give yet? Either move the section to a later "
                                          "stage of the owner's journey, or let the builder use a weaker source and label it as such."})
    order = {"high": 0, "medium": 1}
    weak.sort(key=lambda w: (order[w["severity"]], w["kind"], w.get("section", "")))
    return {"documents": sum(v["documents"] for v in kinds.values()), "kinds": kinds, "weak_spots": weak,
            "note": f"Weak spots are called only with at least {MIN_DOCS} documents. Recipes and thresholds are changed by a person, never by this report."}


def render(rep: dict) -> str:
    lines = [f"Documents analysed: {rep['documents']}", ""]
    for kind, v in rep["kinds"].items():
        rating = f"{v['mean_rating']}/5 from {v['rated']}" if v["mean_rating"] is not None else "not rated yet"
        lines.append(f"{kind}: {v['documents']} documents, {v['reviewed']} reviewed, {rating}, {v['with_flags']} with review flags")
    lines += ["", "Weak spots:"] + ([f"- [{w['severity']}] {w['kind']}: {w['what']}\n    {w['check']}" for w in rep["weak_spots"]] or ["- none found yet"])
    lines += ["", rep["note"]]
    return "\n".join(lines)


if __name__ == "__main__":
    from ..config import DBSettings
    with psycopg.connect(DBSettings.from_env().conninfo) as c:
        r = report(c)
    print(json.dumps(r, indent=2, ensure_ascii=False) if "--json" in sys.argv else render(r))
