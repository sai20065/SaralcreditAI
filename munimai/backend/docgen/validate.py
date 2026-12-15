"""
Code-only checks over a Doc. No model ever does arithmetic or verification here.

- check():              adds named flags (idempotent): insufficient data, table sums, assumptions, and
                        model-written prose whose numbers or citations do not match the figures it was given.
- check_model_text():   the strict number/citation grounding test for one piece of model-written prose.
- template_summary():   deterministic fallback executive summary built only from text already in the doc.
- score() / review_required(): metrics, and a yes/no on whether a human must look before this is shared.
                        The cut-offs live in thresholds.json (frozen config, not prompts).
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from pathlib import Path
from typing import Optional

from .ir import Doc, Figure, FigureRow, Para, Section, Table

_THRESHOLDS = Path(__file__).resolve().parent / "thresholds.json"


def load_thresholds() -> dict:
    with open(_THRESHOLDS, encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------------------------
# grounding of model-written text
# ---------------------------------------------------------------------------------------------

_MARK = re.compile(r"\[\s*(F\d+)\s*\]")
_FID = re.compile(r"\bF\d+\b")
_RS = re.compile(r"(?:\bRs\b\.?|\bINR\b|₹)\s*", re.I)
_RUN = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ORD = re.compile(r"(?:st|nd|rd|th)\b", re.I)
_SCALE = re.compile(r"\s*(lakhs?|lacs?|crores?|cr)\b", re.I)
_YEAR = re.compile(r"(?:19|20)\d\d")


def _ascii_digits(text: str) -> str:
    """Kannada and Devanagari digits become 0-9 so they are checked like any other number."""
    out = []
    for ch in text:
        if ch.isdigit() and not ch.isascii():
            try:
                out.append(str(unicodedata.decimal(ch)))
                continue
            except ValueError:
                pass
        out.append(ch)
    return "".join(out)


def _canon(num: str) -> str:
    """'12,34,000.00' -> '1234000'; '12.50' -> '12.5'."""
    s = num.replace(",", "").strip().rstrip(".")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def _fmt(x: float, nd: int) -> str:
    return _canon(f"{x:.{nd}f}")


def _figure_numbers(f: Figure) -> tuple[set[str], set[str]]:
    """(plain, scaled): numbers a figure justifies. 'scaled' ones are only valid before 'lakh' / 'crore'."""
    plain: set[str] = set()
    scaled: set[str] = set()
    for run in _RUN.findall(_ascii_digits(f.text or "")):
        plain.add(_canon(run))
    v = f.value
    if isinstance(v, str):
        for run in _RUN.findall(_ascii_digits(v)):
            plain.add(_canon(run))
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        # exact forms only (no rounding): 2 decimals is the finest a figure is shown in
        plain.add(_canon(repr(v)))
        plain.add(_fmt(float(v), 2))
        bases = [float(v)]
        if f.unit == "paise":
            rupees = float(v) / 100.0
            bases.append(rupees)
            plain.add(_fmt(rupees, 2))
        if f.unit == "percent" and abs(float(v)) <= 1:
            plain.add(_fmt(float(v) * 100, 2))
        for b in bases:
            for div in (1e5, 1e7):
                scaled.add(_fmt(b / div, 2))
    return plain, scaled


def _model_problems(text: str, cites: list[str], figures: dict[str, Figure]) -> list[tuple[str, str]]:
    """[(flag code, message)] for one model-written paragraph. Empty means it is grounded."""
    problems: list[tuple[str, str]] = []
    cites = list(cites or [])
    valid = [c for c in cites if c in figures]
    for c in cites:
        if c not in figures:
            problems.append(("uncited_claim", f"cites {c}, which is not a known figure"))

    t = _ascii_digits(text or "")
    for fid in _MARK.findall(t) + [m for m in _FID.findall(t)]:
        if fid not in figures:
            problems.append(("uncited_claim", f"mentions {fid}, which is not a known figure"))
    t = _MARK.sub(" ", t)
    t = _FID.sub(" ", t)
    t = _RS.sub(" ", t)

    plain: set[str] = set()
    scaled: set[str] = set()
    for c in valid:
        p, s = _figure_numbers(figures[c])
        plain |= p
        scaled |= s

    has_digit = any(ch.isdigit() for ch in t)
    seen: set[str] = set()
    for m in _RUN.finditer(t):
        raw = m.group(0).rstrip(",")
        num = _canon(raw)
        before = t[m.start() - 1] if m.start() > 0 else ""
        after = t[m.end():]
        if before.isalpha():                       # part of a code such as "GSTR3B"
            continue
        if _ORD.match(after):                      # 1st, 2nd, 3rd, 4th
            continue
        if re.match(r"[A-Z]", after[:1]):          # "3B", "26AS": form and section identifiers
            continue
        if _YEAR.fullmatch(num):
            continue
        sc = _SCALE.match(after)
        ok = num in plain or (bool(sc) and num in scaled)
        if not ok and num not in seen:
            seen.add(num)
            problems.append(("ungrounded_number", f"number {raw} is not in the figures this text cites"))

    if has_digit and not cites:
        problems.append(("uncited_claim", "contains numbers but cites no figure"))
    if not has_digit and not cites and len(text or "") > 400:
        problems.append(("uncited_claim", "uncited long text"))
    # de-duplicate, keep order
    out, keys = [], set()
    for code, msg in problems:
        if (code, msg) not in keys:
            keys.add((code, msg))
            out.append((code, msg))
    return out


def check_model_text(text: str, cites: list[str], figures: dict[str, Figure]) -> list[str]:
    """[] means the text is grounded; otherwise plain-language problem strings."""
    return [msg for _, msg in _model_problems(text, cites, figures)]


# ---------------------------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------------------------

def _add_once(sec: Section, code: str, message: str) -> None:
    if not any(f.code == code and f.message == message for f in sec.flags):
        sec.add_flag(code, message)


def _snippet(text: str, n: int = 60) -> str:
    s = " ".join((text or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _sum_problem(tb: Table) -> Optional[str]:
    name = tb.caption or (tb.headers[tb.sum_col] if tb.sum_col is not None and 0 <= tb.sum_col < len(tb.headers) else "table")
    if tb.sum_col is None:
        return None
    if len(tb.rows) < 2:
        return None
    col = tb.sum_col
    try:
        vals = [r[col].value for r in tb.rows[:-1]]
        total = tb.rows[-1][col].value
    except IndexError:
        return f"Table '{name}': the total column is missing from some rows, so the total cannot be checked."
    if total is None or any(v is None for v in vals):
        return f"Table '{name}': some amounts have no raw value, so the total cannot be checked."
    s = sum(vals)
    floaty = any(isinstance(x, float) for x in vals + [total])
    same = math.isclose(s, total, rel_tol=1e-9, abs_tol=1e-9) if floaty else s == total
    if not same:
        return f"Table '{name}': the total {total} does not equal the sum of its rows {s}."
    return None


def check(doc: Doc, expected_sections: Optional[list[str]] = None) -> None:
    """Add flags decided by code. Safe to run twice: the same (section, code, message) is never added again."""
    figures = doc.number_figures()

    for sec in doc.sections:
        if sec.status == "insufficient":
            _add_once(sec, "insufficient_data", sec.reason or "Not enough data for this section; nothing has been guessed.")
        for b in sec.blocks:
            if isinstance(b, FigureRow):
                for f in b.figures:
                    if f.prov is not None and f.prov.kind == "assumption":
                        _add_once(sec, "assumption_used", f"'{f.label}' rests on an assumption: {f.prov.ref}")
            elif isinstance(b, Table):
                if b.prov is not None and b.prov.kind == "assumption":
                    _add_once(sec, "assumption_used", f"Table '{b.caption or 'table'}' rests on an assumption: {b.prov.ref}")
                msg = _sum_problem(b)
                if msg:
                    _add_once(sec, "arithmetic_mismatch", msg)
            elif isinstance(b, Para) and b.authored_by == "model":
                for code, msg in _model_problems(b.text, b.cites, figures):
                    _add_once(sec, code, f"AI-written paragraph (\"{_snippet(b.text)}\"): {msg}")

    # the executive summary is not inside a section; its problems are recorded in metrics
    if doc.summary is not None and doc.summary.authored_by == "model":
        doc.metrics["summary_problems"] = [m for _, m in _model_problems(doc.summary.text, doc.summary.cites, figures)]
    else:
        doc.metrics.pop("summary_problems", None)

    if expected_sections is not None:
        present = {s.key for s in doc.sections}
        missing = [k for k in expected_sections if k not in present]
        doc.metrics["missing_sections"] = missing
        doc.metrics["expected_sections"] = list(expected_sections)
        if missing and doc.sections:
            for k in missing:
                _add_once(doc.sections[0], "missing_field", f"Expected section '{k}' is not in this document.")


# ---------------------------------------------------------------------------------------------
# template summary
# ---------------------------------------------------------------------------------------------

def _sentence(s: str) -> str:
    s = " ".join((s or "").split())
    return s if not s or s[-1] in ".!?" else s + "."


def template_summary(doc: Doc) -> Para:
    """Plain deterministic summary. Uses only the business name, title, section counts and given headlines."""
    secs = doc.sections
    insuff = [s for s in secs if s.status == "insufficient"]
    have = [s for s in secs if s.status != "insufficient"]
    if doc.kind == "loan_pack":
        # a lender reads the conclusion first: the request, the repayment answer, the main risk and what is still to add
        order = ("lp_summary", "lp_capacity", "lp_risks", "lp_documents")
        heads = [s.headline for k in order for s in have if s.key == k and s.headline.strip()]
        if heads:
            line = " ".join(_sentence(h) for h in heads[:4])
            if insuff:
                line += " Still needing data: " + ", ".join(s.title for s in insuff[:3]) + "."
            return Para(line, authored_by="code", cites=[])
    if doc.kind == "readiness_roadmap":
        order = ("rr_next", "rr_loansize", "rr_known")
        heads = [s.headline for k in order for s in have if s.key == k and s.headline.strip()]
        if heads:
            return Para(" ".join(_sentence(h) for h in heads[:3]), authored_by="code", cites=[])
    parts = [f"This is the {doc.title} for {doc.business_name or '________'}, prepared on {doc.generated_on}."]
    n = len(secs)
    if n == 1:
        parts.append("Its only section does not have enough data yet." if insuff else "Its only section has data.")
    elif n > 1:
        if not insuff:
            parts.append(f"All {n} sections have data.")
        elif not have:
            parts.append(f"None of its {n} sections has enough data yet.")
        else:
            parts.append(f"{len(have)} of its {n} sections {'has' if len(have) == 1 else 'have'} data "
                         f"and {len(insuff)} {'does' if len(insuff) == 1 else 'do'} not have enough data yet.")
    heads = [s.headline for s in have if s.headline.strip()][:2]
    if heads:
        parts.append("What stands out: " + " ".join(_sentence(h) for h in heads))
    if insuff:
        parts.append("Still needing data: " + ", ".join(s.title for s in insuff[:3]) + ".")
    return Para(" ".join(parts), authored_by="code", cites=[])


# ---------------------------------------------------------------------------------------------
# score and review decision
# ---------------------------------------------------------------------------------------------

def _model_paras(doc: Doc) -> list[Para]:
    out = [b for s in doc.sections for b in s.blocks if isinstance(b, Para) and b.authored_by == "model"]
    if doc.summary is not None and doc.summary.authored_by == "model":
        out.append(doc.summary)
    return out


def _score(doc: Doc, expected_sections: Optional[list[str]]) -> dict:
    figures = doc.number_figures()
    present = {s.key for s in doc.sections}
    if expected_sections:
        completeness = len([k for k in expected_sections if k in present]) / len(expected_sections)
    else:
        completeness = 1.0
    flags = doc.all_flags()
    by_code: dict[str, int] = {}
    for f in flags:
        by_code[f.code] = by_code.get(f.code, 0) + 1
    figs = list(figures.values())
    with_prov = sum(1 for f in figs if f.prov is not None)
    paras = _model_paras(doc)
    grounded = sum(1 for p in paras if not _model_problems(p.text, p.cites, figures))
    res = {
        "completeness": completeness,
        "sections_total": len(doc.sections),
        "sections_insufficient": sum(1 for s in doc.sections if s.status == "insufficient"),
        "flags_total": len(flags),
        "flags_by_code": by_code,
        "figures_total": len(figs),
        "figures_with_provenance_rate": (with_prov / len(figs)) if figs else 1.0,
        "model_paras": len(paras),
        "model_paras_grounded_rate": (grounded / len(paras)) if paras else 1.0,
        "needs_review_sections": len(doc.needs_review()),
    }
    return res


def score(doc: Doc, expected_sections: Optional[list[str]] = None) -> dict:
    """Metrics for the document; also stored into doc.metrics (flat keys)."""
    res = _score(doc, expected_sections)
    doc.metrics.update(res)
    return res


def review_required(doc: Doc) -> bool:
    """True when a human must look before this document is shared. Cut-offs come from thresholds.json.
    Reads the document as it is now; does not overwrite doc.metrics."""
    th = load_thresholds()
    expected = doc.metrics.get("expected_sections")
    m = _score(doc, expected if isinstance(expected, list) else None)
    figures = doc.number_figures()
    ungrounded = sum(1 for p in _model_paras(doc) if _model_problems(p.text, p.cites, figures))
    share = (m["sections_insufficient"] / m["sections_total"]) if m["sections_total"] else 0.0
    return bool(
        ungrounded > th["max_ungrounded_model_paras"]
        or m["figures_with_provenance_rate"] < th["min_figures_with_provenance_rate"]
        or share > th["max_insufficient_share"]
        or m["flags_by_code"].get("arithmetic_mismatch", 0) > th["max_arithmetic_mismatches"]
        or m["completeness"] < th["min_completeness"]
    )
