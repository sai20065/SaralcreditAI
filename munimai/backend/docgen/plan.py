"""
Free text -> a document request. Deterministic: no model, same philosophy as backend/router.py.

`plan(text)` returns either a DocRequest (what to build, with a plain "Preparing: ..." line the UI can show
for confirmation) or a Clarify (a question and the list of kinds to pick from). It never guesses between two
equally good matches: a tie is a Clarify.

How a kind is chosen: every skill lists `triggers` (phrases, any script). A kind's score is the word count of
its longest matching trigger, so "receivables report" beats "receivables". The highest unique score wins;
a tie, or no match at all, is a Clarify. A request that names sections ("just the receivables and my GST")
becomes the `custom` kind with those sections, picked by the keyword table below.

Context is extracted by rules: bank and scheme from the same lists the application agent uses, language
words and script, format words, month names, amounts in rupees/lakh, tenure. Only keys the chosen kind
declares in its `context:` line are kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional, Union

from ..agents.application import BANKS, SCHEMES
from ..agents.doc_skills import Skill, load_all
from ..voice import detect_language

# ------------------------------------------------------------------------- section vocabulary
SECTION_TITLES: dict[str, str] = {
    "identity": "Business details",
    "financials_12m": "Money in and out (last 12 months)",
    "credit": "Affordability from cash flow",
    "readiness": "Books and GST discipline",
    "behaviour": "Customers and record keeping",
    "recommendations": "What to do next",
    "schemes_fit": "Scheme eligibility",
    "compliance_checklist": "Registrations and licences",
    "receivables": "Money owed to you",
    "gst_summary": "GST summary (draft)",
    "findings": "Books issues to fix",
    "documents_on_file": "Documents on file",
    "market_context": "Market context",
    "assumptions": "Assumptions",
    "rr_next": "What to do next",
    "rr_loansize": "What loan size your cash supports",
    "rr_known": "What we have on record",
    "lp_summary": "Executive summary",
    "lp_business": "The business",
    "lp_financials": "Financial analysis",
    "lp_project": "Project and funding",
    "lp_capacity": "Repayment capacity",
    "lp_reasonable": "Is the amount reasonable?",
    "lp_risks": "Risks and how they are covered",
    "lp_documents": "Documents for the lender",
    "lp_method": "Method, standards and terms",
}
SECTION_ORDER = tuple(SECTION_TITLES)

# words that pick a section when the request names sections instead of a kind. Latin words match as prefixes
# (so "receivable" finds "receivables"); words of four letters or fewer must match whole.
SECTION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "identity": ("identity", "business details", "my details", "gstin", "udyam"),
    "financials_12m": ("income", "expense", "cash flow", "cashflow", "sales", "revenue", "turnover", "profit",
                       "money in", "monthly figures", "आमदनी", "खर्च", "ಆದಾಯ", "ಖರ್ಚು"),
    "credit": ("credit", "affordability", "emi", "creditworth", "क्रेडिट", "ಕ್ರೆಡಿಟ್"),
    "readiness": ("readiness", "books quality", "books score", "discipline", "ready for"),
    "behaviour": ("concentration", "buyers", "customers", "cadence", "behaviour", "behavior", "books integrity"),
    "recommendations": ("recommendation", "suggestion", "next steps", "what should i do", "improve"),
    "schemes_fit": ("scheme", "eligib", "subsidy", "योजना", "पात्रता", "ಯೋಜನೆ", "ಅರ್ಹತೆ"),
    "compliance_checklist": ("licence", "license", "registration", "compliance", "लाइसेंस", "अनुपालन", "ಪರವಾನಗಿ"),
    "receivables": ("receivable", "outstanding", "overdue", "unpaid", "who owes", "dues", "aging", "ageing",
                    "बकाया", "उधारी", "ಬಾಕಿ"),
    "gst_summary": ("gst", "gstr", "tax", "जीएसटी", "ಜಿಎಸ್ಟಿ", "ಜಿಎಸ್‌ಟಿ"),
    "findings": ("finding", "audit", "issues", "errors", "problems", "mistakes"),
    "documents_on_file": ("documents on file", "my documents", "uploaded", "papers", "proofs", "दस्तावेज", "ದಾಖಲೆ"),
    "market_context": ("market", "benchmark", "industry"),
}

LANG_NAMES = {"en": "English", "hi": "Hindi", "kn": "Kannada"}
FMT_NAMES = {"pdf": "PDF", "docx": "Word", "xlsx": "Excel", "json": "JSON"}

# ------------------------------------------------------------------------- vocabularies
# alias -> exactly one entry of application.BANKS / SCHEMES (checked by eval/test_docgen_plan.py)
_BANK_ALIASES: dict[str, str] = {
    "state bank of india": "State Bank of India", "state bank": "State Bank of India", "sbi": "State Bank of India",
    "स्टेट बैंक": "State Bank of India", "एसबीआई": "State Bank of India", "ಎಸ್ಬಿಐ": "State Bank of India",
    "ಎಸ್‌ಬಿಐ": "State Bank of India", "ಸ್ಟೇಟ್ ಬ್ಯಾಂಕ್": "State Bank of India",
    "bank of baroda": "Bank of Baroda", "baroda": "Bank of Baroda", "बैंक ऑफ बड़ौदा": "Bank of Baroda",
    "ಬ್ಯಾಂಕ್ ಆಫ್ ಬರೋಡಾ": "Bank of Baroda",
    "canara bank": "Canara Bank", "canara": "Canara Bank", "केनरा": "Canara Bank", "ಕೆನರಾ": "Canara Bank",
    "union bank of india": "Union Bank of India", "union bank": "Union Bank of India",
    "punjab national bank": "Punjab National Bank", "pnb": "Punjab National Bank",
    "karnataka gramin bank": "Karnataka Gramin Bank", "karnataka gramin": "Karnataka Gramin Bank",
    "ಕರ್ನಾಟಕ ಗ್ರಾಮೀಣ": "Karnataka Gramin Bank",
    "karnataka bank": "Karnataka Bank", "ಕರ್ನಾಟಕ ಬ್ಯಾಂಕ್": "Karnataka Bank",
}
_SCHEME_ALIASES: dict[str, str] = {
    "mudra shishu": "MUDRA Shishu", "mudra kishore": "MUDRA Kishore", "mudra tarun": "MUDRA Tarun",
    "mudra": "MUDRA", "मुद्रा": "MUDRA", "ಮುದ್ರಾ": "MUDRA",
    "pmegp": "PMEGP", "पीएमईजीपी": "PMEGP",
    "pm svanidhi": "PM SVANidhi", "svanidhi": "PM SVANidhi",
    "stand up india": "Stand-Up India", "standup india": "Stand-Up India",
    "cgtmse": "CGTMSE-covered term loan",
    "working capital": "Working capital (OD/CC)", "overdraft": "Working capital (OD/CC)",
    "cash credit": "Working capital (OD/CC)",
    "vishwakarma": "PM Vishwakarma", "startup india": "Startup India",
}
_LANG_WORDS: dict[str, str] = {
    "hindi": "hi", "हिंदी": "hi", "हिन्दी": "hi", "ಹಿಂದಿ": "hi",
    "kannada": "kn", "कन्नड़": "kn", "कन्नड": "kn", "ಕನ್ನಡ": "kn",
    "english": "en", "अंग्रेज़ी": "en", "अंग्रेजी": "en", "ಇಂಗ್ಲಿಷ್": "en",
}
_FMT_PATTERNS: dict[str, re.Pattern] = {
    "pdf": re.compile(r"\bpdf\b|पीडीएफ|ಪಿಡಿಎಫ್", re.I),
    "docx": re.compile(r"\b(?:docx?|word file|word document|word doc|word format|ms word|microsoft word|"
                       r"as word|in word|a word)\b|वर्ड|ವರ್ಡ್", re.I),
    "xlsx": re.compile(r"\b(?:xlsx?|excel|spreadsheet)\b|एक्सेल|ಎಕ್ಸೆಲ್", re.I),
    "json": re.compile(r"\bjson\b", re.I),
}
_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
           "nov": 11, "dec": 12}
_MONTH_RE = re.compile(r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
                       r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b(?:\s*,?\s*(20\d\d))?", re.I)
_MAY_OK = re.compile(r"\b(?:for|in|of|during|month of)\s+may\b|\bmay\s+20\d\d\b", re.I)
_REL_MONTH = re.compile(r"\b(last|previous|prior|this|current)\s+month\b", re.I)
_ISO_DATE = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
_UNIT = {"lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000, "crore": 10_000_000,
         "crores": 10_000_000, "cr": 10_000_000, "crs": 10_000_000, "k": 1_000, "thousand": 1_000,
         "हजार": 1_000, "लाख": 100_000, "करोड़": 10_000_000, "ಸಾವಿರ": 1_000, "ಲಕ್ಷ": 100_000}
_AMOUNT_UNIT = re.compile(r"(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|crs?|k|thousand|"
                          r"हजार|लाख|करोड़|ಸಾವಿರ|ಲಕ್ಷ)(?![A-Za-z])", re.I)
_AMOUNT_PLAIN = re.compile(r"(?:rs\.?|inr|₹)\s*(\d[\d,]*(?:\.\d+)?)(?![\d,]*\s*(?:lakh|lac|crore|cr|k\b|thousand))", re.I)
_TENURE = re.compile(r"\b(\d{1,3})\s*(months?|mos?|years?|yrs?)\b", re.I)
_CUSTOM_WORDS = ("custom", "just the", "only the", "only my", "pick sections", "choose sections", "combine",
                 "include only")


# ------------------------------------------------------------------------- results
@dataclass
class DocRequest:
    kind: str
    context: dict = field(default_factory=dict)
    fmt: str = "pdf"
    custom_sections: list[str] = field(default_factory=list)
    echo: str = ""                                   # "Preparing: Receivables report for State Bank of India, as PDF"
    missing: list[str] = field(default_factory=list)  # context the kind requires that the text did not give
    warnings: list[str] = field(default_factory=list)


@dataclass
class Clarify:
    message: str
    options: list[str] = field(default_factory=list)  # kind titles
    kinds: list[str] = field(default_factory=list)    # the matching kind ids, same order as options


# ------------------------------------------------------------------------- helpers
def _latin(phrase: str) -> bool:
    return phrase.isascii()


def _phrase_found(low: str, phrase: str) -> bool:
    """Latin phrases match on word boundaries (a hyphen or space inside matches either); other scripts by substring."""
    if not _latin(phrase):
        return phrase in low
    toks = re.sub(r"[\s\-]+", " ", phrase).split()
    pat = r"(?<![a-z0-9])" + r"[\s\-]+".join(re.escape(t) for t in toks) + r"(?![a-z0-9])"
    return re.search(pat, low) is not None


def _phrase_words(phrase: str) -> int:
    return max(1, len(re.sub(r"[\s\-]+", " ", phrase).split()))


def _keyword_found(low: str, kw: str) -> bool:
    if not _latin(kw):
        return kw in low
    toks = re.sub(r"[\s\-]+", " ", kw).split()
    pat = r"(?<![a-z0-9])" + r"[\s\-]+".join(re.escape(t) for t in toks)
    if len(kw) <= 4:
        pat += r"(?![a-z0-9])"
    return re.search(pat, low) is not None


def _longest_alias(low: str, aliases: dict[str, str]) -> Optional[str]:
    for alias in sorted(aliases, key=len, reverse=True):
        if _phrase_found(low, alias):
            return aliases[alias]
    return None


def _rs(n: int) -> str:
    s = str(int(n))
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
    return "Rs " + (f"{head},{tail}" if head else tail)


def _month_label(ym: str) -> str:
    try:
        y, m = ym.split("-")
        return date(int(y), int(m), 1).strftime("%B %Y")
    except (ValueError, TypeError):
        return ym


def describe(title: str, context: dict, fmt: str, custom_sections: Optional[list[str]] = None,
             verb: str = "Preparing") -> str:
    """The plain-language confirmation line, e.g. 'Preparing: Receivables report for State Bank of India, in Hindi, as PDF'."""
    head = title
    if custom_sections:
        names = [SECTION_TITLES.get(k, k) for k in custom_sections]
        head += " with " + (names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1])
    bits = []
    if context.get("bank"):
        bits.append(f"for {context['bank']}")
    if context.get("scheme"):
        bits.append(f"under {context['scheme']}")
    if context.get("month"):
        bits.append(f"for {_month_label(str(context['month']))}")
    if context.get("amount_rupees"):
        try:
            bits.append(f"of {_rs(int(context['amount_rupees']))}")
        except (TypeError, ValueError):
            pass
    line = head + (" " + " ".join(bits) if bits else "")
    lang = context.get("language")
    parts = [line]
    if lang and lang != "en":
        parts.append(f"in {LANG_NAMES.get(lang, lang)}")
    parts.append(f"as {FMT_NAMES.get(fmt, fmt)}")
    return f"{verb}: " + ", ".join(parts)


# ------------------------------------------------------------------------- extraction
def _extract_language(text: str, low: str) -> Optional[str]:
    best: Optional[tuple[int, str]] = None
    for word, code in _LANG_WORDS.items():
        m = re.search(r"(?<![a-z])" + re.escape(word), low) if _latin(word) else re.search(re.escape(word), low)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), code)
    if best:
        return best[1]
    code = detect_language(text)
    return code if code != "en" else None


def _extract_format(low: str) -> Optional[str]:
    best: Optional[tuple[int, str]] = None
    for fmt, pat in _FMT_PATTERNS.items():
        m = pat.search(low)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), fmt)
    return best[1] if best else None


def _extract_month(low: str, today: date) -> Optional[str]:
    rel = _REL_MONTH.search(low)
    if rel:
        y, m = today.year, today.month
        if rel.group(1).lower() in ("last", "previous", "prior"):
            y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        return f"{y}-{m:02d}"
    for m in _MONTH_RE.finditer(low):
        name, year = m.group(1).lower()[:3], m.group(2)
        if name == "may" and not _MAY_OK.search(low):
            continue
        num = _MONTHS[name]
        y = int(year) if year else (today.year if num <= today.month else today.year - 1)
        return f"{y}-{num:02d}"
    return None


def _extract_amount(text: str) -> Optional[int]:
    m = _AMOUNT_UNIT.search(text)
    if m:
        unit = _UNIT.get(m.group(2).lower(), _UNIT.get(m.group(2)))
        return int(float(m.group(1).replace(",", "")) * unit)
    m = _AMOUNT_PLAIN.search(text)
    if m:
        return int(float(m.group(1).replace(",", "")))
    return None


def _extract_tenure(low: str) -> Optional[int]:
    m = _TENURE.search(low)
    if not m:
        return None
    n = int(m.group(1))
    return n * 12 if m.group(2).lower().startswith(("y",)) else n


def extract_context(text: str, today: Optional[date] = None) -> tuple[dict, Optional[str]]:
    """(context, fmt). Everything the rules can read from the text; filtering to a kind happens in plan()."""
    today = today or date.today()
    low = text.lower()
    ctx: dict = {}
    if (b := _longest_alias(low, _BANK_ALIASES)):
        ctx["bank"] = b
    if (s := _longest_alias(low, _SCHEME_ALIASES)):
        ctx["scheme"] = s
    if (lang := _extract_language(text, low)):
        ctx["language"] = lang
    if (mo := _extract_month(low, today)):
        ctx["month"] = mo
    if (iso := _ISO_DATE.search(low)):
        try:
            ctx["as_of"] = date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3))).isoformat()
        except ValueError:
            pass
    if (amt := _extract_amount(text)) is not None:
        ctx["amount_rupees"] = amt
    if (ten := _extract_tenure(low)) is not None:
        ctx["tenure_months"] = ten
    return ctx, _extract_format(low)


def pick_sections(text: str) -> list[str]:
    low = text.lower()
    return [k for k in SECTION_ORDER if k in SECTION_KEYWORDS and any(_keyword_found(low, w) for w in SECTION_KEYWORDS[k])]


def _kind_scores(low: str, skills: dict[str, Skill]) -> dict[str, int]:
    scores = {}
    for kind, sk in skills.items():
        if kind == "custom":
            continue
        best = max((_phrase_words(t) for t in sk.triggers if _phrase_found(low, t)), default=0)
        if best:
            scores[kind] = best
    return scores


# ------------------------------------------------------------------------- the planner
def plan(text: str, root: Optional[Path] = None, today: Optional[date] = None) -> Union[DocRequest, Clarify]:
    skills = load_all(root)
    all_titles = [(k, s.title) for k, s in skills.items()]
    text = (text or "").strip()
    low = text.lower()

    def ask(msg: str, kinds: list[str]) -> Clarify:
        return Clarify(msg, [skills[k].title for k in kinds], list(kinds))

    if not text:
        return ask("Which document would you like me to prepare?", [k for k, _ in all_titles])

    scores = _kind_scores(low, skills)
    sections = pick_sections(text)
    wants_custom = "custom" in skills and any(_phrase_found(low, w) for w in _CUSTOM_WORDS)

    kind: Optional[str] = None
    custom: list[str] = []
    if wants_custom and len(sections) >= 2:
        kind, custom = "custom", sections
    elif scores:
        top = max(scores.values())
        tied = [k for k, v in scores.items() if v == top]
        if len(tied) > 1:
            kinds = tied + (["custom"] if "custom" in skills else [])
            return ask("I could prepare more than one of these from what you wrote. Which one do you mean?", kinds)
        kind = tied[0]
    elif sections and "custom" in skills:
        kind, custom = "custom", sections
    if kind is None:
        return ask("I am not sure which document you want. I can prepare these. Which one do you mean?",
                   [k for k, _ in all_titles])

    skill = skills[kind]
    ctx, fmt = extract_context(text, today)
    allowed = set(skill.context_keys) | {"language"}
    context = {k: v for k, v in ctx.items() if k in allowed}
    warnings: list[str] = []
    if fmt and fmt not in skill.formats:
        warnings.append(f"{skill.title} is only available as {', '.join(f.upper() for f in skill.formats)}; "
                        f"{FMT_NAMES.get(fmt, fmt)} is not offered for it.")
    fmt = fmt or skill.formats[0]
    missing = [k for k in skill.requires if k not in context]
    return DocRequest(kind=kind, context=context, fmt=fmt, custom_sections=custom,
                      echo=describe(skill.title, context, fmt, custom or None), missing=missing, warnings=warnings)
