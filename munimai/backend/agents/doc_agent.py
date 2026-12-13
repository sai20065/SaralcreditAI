"""
The DocAgent: generates a document on request, separately from the chat flow.

It assembles ONLY from what the existing agents already computed (backend/docgen/sections.py), puts every
figure in a structured document with its source (backend/docgen/ir.py), checks it in code
(backend/docgen/validate.py), renders it (backend/docgen/render.py), saves it as a DRAFT the owner reviews and
logs what happened (backend/docgen/store.py). A model, if one is available, writes one short executive summary
from a numbered fact list; any problem with it, or no model at all, falls back to a template summary, so a
document never fails because a model did.

Document kinds are recipes in backend/agents/doc_skills/<kind>/SKILL.md. Editing one changes the document with
no code change. Kinds that an existing agent already builds as a PDF (bank_ready_pack, loan_application, dpr)
are delegated to it, then saved and logged the same way (with no stored document body).

Owner preferences (last bank, scheme, language, format) are NOT remembered: backend/agents/memory.py has no
write API for owner-stated facts other than record_turn, which belongs to the chat path. See docs/DOC_AGENT.md.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Optional

import psycopg

from ..docgen import passport, render, store, validate
from ..docgen.ir import Doc, FigureRow, Note, Para
from ..docgen.plan import FMT_NAMES, LANG_NAMES, SECTION_ORDER, Clarify, DocRequest, describe, plan as _plan
from ..docgen.sections import SECTIONS, Ctx, build_section
from ..trace import Trace
from . import doc_skills
from .application import AppRequest, ApplicationAgent
from .doc_skills import Skill
from .dossier import DossierAgent
from .dpr import DprAgent, DprRequest

DISCLAIMER = ("Prepared by SaralcreditAI from your own records and the sources named in this document. "
              "A draft for your review; not advice, not a bank decision.")
LANGUAGES = ("en", "hi", "kn")
MAX_FACTS = 80
SUMMARY_TOKENS = 220
_CITE = re.compile(r"\[\s*(F\d+)\s*\]")
# words a model-written summary may never use: a promise or a decision is not ours to make
_BANNED = re.compile(r"\b(approv\w*|guarant\w*|sanction\w*|assured|will be (?:granted|given|disbursed)|"
                     r"(?:has|have|been) (?:filed|submitted)|legal advice|you must|definitely will)\b", re.I)

_RULES = (
    "Rules for this one task:\n"
    "- Write 3 to 5 short sentences, under 100 words, in plain English.\n"
    "- You are given numbered facts, each written 'F3: Label: value'. Use only those facts.\n"
    "- After each claim that uses a fact, cite it as [F3]. Cite only fact numbers you were given.\n"
    "- Copy every number exactly as it is written in the fact. Do not write a number that is not in a fact you cite. "
    "Do not calculate, round, add up or compare numbers.\n"
    "- Do not state or imply an approval, a promise, a guarantee, a filing, a decision or legal advice.\n"
    "- If a section could not be completed, say so briefly, without numbers, and do not fill the gap."
)


@dataclass
class GeneratedDoc:
    doc_id: int
    kind: str
    fmt: str
    data: bytes
    mime: str
    filename: str
    flags: list[dict] = field(default_factory=list)
    review_required: bool = True
    metrics: dict = field(default_factory=dict)
    status: str = "draft"
    echo: str = ""
    security: dict = field(default_factory=dict)      # the passport: code, verify path, security check results


# ------------------------------------------------------------------------- small helpers
def _json_safe(obj: Any) -> Any:
    """Round-trip through JSON so numpy scalars and Decimals become plain numbers before they are stored."""
    def default(o: Any):
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        if hasattr(o, "item"):
            return o.item()
        if isinstance(o, (date,)):
            return o.isoformat()
        raise TypeError(f"not JSON serialisable: {type(o).__name__}")
    return json.loads(json.dumps(obj, default=default, ensure_ascii=False))


def _digits(text: str) -> list[str]:
    """Digit runs with Kannada/Devanagari digits turned into 0-9, sorted: what a translation must preserve."""
    t = "".join(str(unicodedata.decimal(c, c)) if c.isdigit() and not c.isascii() else c for c in text or "")
    return sorted(re.findall(r"\d+", t))


def _call_translate(fn: Callable, text: str, lang: str) -> str:
    """Translators in this codebase take (text); accept (text, lang) too."""
    try:
        positional = [p for p in inspect.signature(fn).parameters.values()
                      if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) and p.default is p.empty]
    except (TypeError, ValueError):
        positional = []
    return fn(text, lang) if len(positional) >= 2 else fn(text)


def _chat(llm: Any, messages: list[dict], trace: Optional[Trace]) -> str:
    try:
        res = llm.chat(messages, temperature=0.0, max_tokens=SUMMARY_TOKENS, trace=trace, agent="doc_agent")
    except TypeError:        # a stub with a narrower signature
        res = llm.chat(messages)
    return (getattr(res, "text", res) or "").strip()


def _model_name(llm: Any) -> str:
    return str(getattr(getattr(llm, "s", None), "model_served_name", None) or type(llm).__name__)


def _flag_dicts(doc: Doc) -> list[dict]:
    return [{"code": f.code, "message": f.message, "section": f.section} for f in doc.all_flags()]


def _stamp_assumed(pdf: bytes, assumed: Optional[dict]) -> bytes:
    """A visible band at the top of page 1 naming every detail the owner did not give and the system filled in with a default.
    `assumed` = {"lang": "hi", "en": ["purpose: For a bank loan"], "local": ["उद्देश्य: बैंक लोन के लिए"]}.
    The English line is always written; the owner's-language line follows when it differs. Never raises: a stamp that
    cannot be drawn leaves the document as it was (the chat reply still names the assumption)."""
    if not assumed or not assumed.get("en"):
        return pdf
    try:
        import pymupdf

        from . import doc_slots
        fonts = Path(__file__).resolve().parents[2] / "assets" / "fonts"
        lang = assumed.get("lang", "en")
        doc = pymupdf.open(stream=pdf, filetype="pdf")
        page = doc[0]
        w = page.rect.width
        local = lang in ("hi", "kn") and assumed.get("local")
        band = pymupdf.Rect(28, 6, w - 28, 36 if local else 24)
        page.draw_rect(band, color=(0.85, 0.6, 0.1), fill=(1.0, 0.96, 0.82), width=0.6)
        page.insert_textbox(band + (4, 2, -4, 0),
                            f"{doc_slots.ASSUMED_TAG['en']}: " + "; ".join(assumed["en"]), fontsize=7.5, color=(0.45, 0.25, 0.0),
                            fontname="notosans", fontfile=str(fonts / "NotoSans-Regular.ttf"))
        if local:
            ff = fonts / ("NotoSansDevanagari-Regular.ttf" if lang == "hi" else "NotoSansKannada-Regular.ttf")
            page.insert_textbox(pymupdf.Rect(band.x0 + 4, band.y0 + 13, band.x1 - 4, band.y1),
                                f"{doc_slots.ASSUMED_TAG[lang]}: " + "; ".join(assumed["local"]), fontsize=7.5,
                                color=(0.45, 0.25, 0.0), fontname="notolocal", fontfile=str(ff))
        out = doc.tobytes(deflate=True)
        doc.close()
        return out
    except Exception:
        return pdf


# ------------------------------------------------------------------------- the agent
class DocAgent:
    def __init__(self, conn: psycopg.Connection, llm: Any = None, translate: Optional[Callable] = None,
                 *, skills_root: Optional[Path] = None, summary_llm: Any = None) -> None:
        self.conn, self.llm, self.translate = conn, llm, translate
        self.summary_llm = summary_llm if summary_llm is not None else llm    # words the one summary; the delegated builders keep `llm`
        self.skills_root = Path(skills_root) if skills_root is not None else None

    # -------------------------------------------------------------- catalogue and planning
    def _skills(self) -> dict[str, Skill]:
        return doc_skills.load_all(self.skills_root)

    def kinds(self) -> list[dict]:
        return [{"kind": s.kind, "title": s.title, "description": s.description, "audience": s.audience,
                 "formats": list(s.formats), "context_keys": list(s.context_keys),
                 "requires": list(s.requires), "sections": list(s.sections), "delegated": bool(s.delegate),
                 "needs_consent": s.needs_consent}
                for s in self._skills().values()]

    def plan(self, text: str, today: Optional[date] = None) -> "DocRequest | Clarify":
        return _plan(text, self.skills_root, today)

    # -------------------------------------------------------------- generate
    def generate(self, business_id: int, kind: str, context: Optional[dict] = None, fmt: str = "pdf", *,
                 custom_sections: Optional[list[str]] = None, trace: Optional[Trace] = None) -> GeneratedDoc:
        t0 = time.perf_counter()
        skill = doc_skills.load(kind, self.skills_root)
        fmt = (fmt or "pdf").lower()
        if fmt not in skill.formats:
            raise ValueError(f"The {skill.title} is only available as {', '.join(f.upper() for f in skill.formats)}; "
                             f"{FMT_NAMES.get(fmt, fmt)} is not offered for it.")
        row = self.conn.execute("SELECT display_name FROM businesses WHERE id=%s", (business_id,)).fetchone()
        if row is None:
            raise ValueError("no such business")
        context = dict(context or {})
        assumed = context.pop("assumed", None)           # details a default filled in; written on page 1 of a PDF
        lang = str(context.get("language") or "en")
        if lang not in LANGUAGES:
            raise ValueError(f"language must be one of {LANGUAGES}, got {lang!r}")
        if skill.delegate:
            if custom_sections:
                raise ValueError(f"The {skill.title} is built by an existing agent and has no sections to pick.")
            return self._delegated(business_id, skill, context, fmt, trace, t0, assumed)

        keys = self._section_keys(skill, custom_sections)
        ctx = Ctx.from_dict(context)
        if "audience" not in context:
            ctx.audience = skill.audience
        if trace:
            trace.emit("doc_agent", "agent_start", {"kind": kind, "fmt": fmt, "sections": keys, "language": lang})

        built, ms = self._build_sections(business_id, keys, ctx)
        if "assumptions" not in keys and any(
                f.prov is not None and f.prov.kind == "assumption" for s in built.values() for b in s.blocks
                if isinstance(b, FigureRow) for f in b.figures):
            built["assumptions"] = build_section(self.conn, business_id, "assumptions", self._with_sections(ctx, built))
            keys.append("assumptions")
        title = skill.title + (f" for {ctx.bank}" if ctx.bank else "")
        doc = Doc(kind=kind, title=title, business_name=row[0], generated_on=ctx.today().isoformat(), language="en",
                  audience=ctx.audience, context=ctx.to_dict(), sections=[built[k] for k in keys], disclaimer=DISCLAIMER)

        figures = doc.number_figures()
        summary, how, why = self._summary(doc, skill, figures, trace)
        doc.summary = summary
        validate.check(doc, keys)
        validate.score(doc, keys)
        if os.environ.get("LYZR_REVIEW") == "1":        # warnings only: the reviewer can add notes, never approve or change a figure
            from . import lyzr_reviewer
            doc.metrics["reviewer"] = lyzr_reviewer.review(self.conn, business_id, doc)
        tr = self._translate(doc, lang)
        doc.metrics.update({"summary_by": how, "summary_fallback": why, "section_ms": ms, "language": lang, **tr})
        review = validate.review_required(doc)

        data, mime, _ext = render.render(doc, fmt)
        if assumed and fmt == "pdf":
            data = _stamp_assumed(data, assumed)
            doc.metrics["assumed"] = list(assumed.get("en") or [])
        if fmt == "pdf" and context.get("enhance"):
            from ..docgen import infographic            # charts drawn from computed data; added before the security check and QR
            data = infographic.enhance(data, doc, self.conn, business_id, llm=self.llm)
            doc.metrics["enhanced"] = True
        name = render.filename(doc, fmt)
        model_used = _model_name(self.summary_llm) if how == "model" else "none"
        flags = _flag_dicts(doc)
        body = _json_safe(doc.to_dict())
        # the security check and the QR: nothing leaves without them (raises SecurityError, and nothing is stored, on a hard failure)
        pp = passport.issue(self.conn, business_id, data, fmt, kind, title=skill.title, flags=flags,
                            content_sha256=hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest())
        data, sha = pp.data, pp.file_sha256
        duration = int((time.perf_counter() - t0) * 1000)
        doc_id = store.save(self.conn, business_id, kind, fmt, doc.context, body, sha, flags,
                            _json_safe(doc.metrics), model_used, duration)
        passport.link(self.conn, pp.token, doc_id)
        statuses = {s.key: s.status for s in doc.sections}
        store.audit_log({"event": "generate", "doc_id": doc_id, "business_id": business_id, "kind": kind, "fmt": fmt,
                         "sha256": sha, "context_keys": list(doc.context), "flag_codes": [f["code"] for f in flags],
                         "section_statuses": statuses, "metrics": doc.metrics, "model_used": model_used,
                         "duration_ms": duration, "review_required": review})
        if trace:
            trace.emit("doc_agent", "agent_end", {"doc_id": doc_id, "kind": kind, "fmt": fmt, "flags": len(flags),
                                                  "review_required": review, "summary_by": how, "model": model_used},
                       latency_ms=duration)
        return GeneratedDoc(doc_id, kind, fmt, data, mime, name, flags, review, _json_safe(doc.metrics), "draft",
                            describe(skill.title, doc.context, fmt, [k for k in keys if k != "assumptions"] if kind == "custom" else None,
                                     verb="Prepared"), pp.info())

    # -------------------------------------------------------------- re-render, review, feedback
    def render_stored(self, business_id: int, doc_id: int, fmt: str) -> GeneratedDoc:
        """The same stored document in another format. Nothing is recomputed, so every figure is identical."""
        row = store.get(self.conn, business_id, doc_id)
        if row is None:
            raise ValueError("no such document for this business")
        fmt = (fmt or "").lower()
        try:
            skill: Optional[Skill] = doc_skills.load(row["kind"], self.skills_root)
        except ValueError:
            skill = None
        allowed = skill.formats if skill else doc_skills.FORMATS
        if fmt not in allowed:
            raise ValueError(f"This document is available as {', '.join(f.upper() for f in allowed)}, not {fmt!r}.")
        if row["ir"] is None:
            raise ValueError("This document was built by an existing agent and is not stored in a form that can be "
                             "turned into another format. Generate it again as a PDF.")
        doc = Doc.from_dict(row["ir"])
        data, mime, _ext = render.render(doc, fmt)
        pp = passport.issue(self.conn, business_id, data, fmt, row["kind"], title=skill.title if skill else row["kind"], flags=row["flags"],
                            content_sha256=hashlib.sha256(json.dumps(_json_safe(row["ir"]), sort_keys=True).encode()).hexdigest(), doc_id=doc_id)
        data, sha = pp.data, pp.file_sha256
        store.audit_log({"event": "rerender", "doc_id": doc_id, "business_id": business_id, "kind": row["kind"], "fmt": fmt,
                         "sha256": sha, "context_keys": list(row["context"]), "flag_codes": [f["code"] for f in row["flags"]],
                         "section_statuses": {s.key: s.status for s in doc.sections}, "metrics": row["metrics"],
                         "model_used": row["model_used"], "duration_ms": 0, "review_required": validate.review_required(doc)})
        echo = describe(skill.title if skill else row["kind"], row["context"], fmt, None, verb="Prepared")
        return GeneratedDoc(doc_id, row["kind"], fmt, data, mime, render.filename(doc, fmt), row["flags"],
                            validate.review_required(doc), row["metrics"], row["status"], echo, pp.info())

    def review(self, business_id: int, doc_id: int) -> dict:
        d = store.mark_reviewed(self.conn, business_id, doc_id)
        store.audit_log({"event": "review", "doc_id": doc_id, "business_id": business_id, "kind": d["kind"], "fmt": d["fmt"]})
        return {k: v for k, v in d.items() if k != "ir"}

    def feedback(self, business_id: int, doc_id: int, rating: int, note: str = "") -> dict:
        d = store.record_feedback(self.conn, business_id, doc_id, rating, note)
        store.audit_log({"event": "feedback", "doc_id": doc_id, "business_id": business_id, "kind": d["kind"], "fmt": d["fmt"],
                         "metrics": {"rating": d["rating"]}})
        return {k: v for k, v in d.items() if k != "ir"}

    # -------------------------------------------------------------- sections
    @staticmethod
    def _section_keys(skill: Skill, custom_sections: Optional[list[str]]) -> list[str]:
        if skill.kind == "custom":
            picked = list(dict.fromkeys(custom_sections or []))
            if not picked:
                raise ValueError("Pick at least one section for a custom document.")
            keys = sorted(picked, key=lambda k: SECTION_ORDER.index(k) if k in SECTION_ORDER else len(SECTION_ORDER))
        else:
            if custom_sections:
                raise ValueError("custom_sections only apply to the custom document kind.")
            keys = list(dict.fromkeys(skill.sections))
        unknown = [k for k in keys if k not in SECTIONS]
        if unknown:
            where = f" in {skill.path}" if skill.path else ""
            raise ValueError(f"unknown section(s) {', '.join(map(repr, unknown))}{where}; known sections: {', '.join(SECTIONS)}")
        return keys

    @staticmethod
    def _with_sections(ctx: Ctx, built: dict) -> Ctx:
        ctx.extras["_sections"] = list(built.values())
        return ctx

    def _build_sections(self, business_id: int, keys: list[str], ctx: Ctx):
        """Every builder except `assumptions` first (it reads the others), then `assumptions`."""
        built: dict = {}
        ms: dict[str, int] = {}
        for k in [k for k in keys if k != "assumptions"] + [k for k in keys if k == "assumptions"]:
            t = time.perf_counter()
            built[k] = build_section(self.conn, business_id, k, self._with_sections(ctx, built))
            ms[k] = int((time.perf_counter() - t) * 1000)
        ctx.extras.pop("_sections", None)
        return {k: built[k] for k in keys}, ms

    # -------------------------------------------------------------- executive summary
    def _summary(self, doc: Doc, skill: Skill, figures: dict, trace: Optional[Trace]) -> tuple[Para, str, str]:
        """(paragraph, 'model'|'template', why the template was used). Never raises."""
        template = lambda why: (validate.template_summary(doc), "template", why)     # noqa: E731
        if self.summary_llm is None:
            return template("no_model")
        facts = [f"{fid}: {f.label}: {f.text}" for fid, f in list(figures.items())[:MAX_FACTS]]
        if not facts:
            return template("no_facts")
        gaps = [s.title for s in doc.sections if s.status == "insufficient"]
        messages = [
            {"role": "system", "content": f"{skill.body}\n\n{_RULES}"},
            {"role": "user", "content": f"Document: {doc.title}\nAudience: {doc.audience}\n\nFacts:\n" + "\n".join(facts) +
             f"\n\nSections that could not be completed: {', '.join(gaps) if gaps else 'none'}.\n\nWrite the summary now."}]
        try:
            text = _chat(self.summary_llm, messages, trace)
        except Exception:
            return template("model_error")
        text = text.strip().strip('"').strip()
        if not text or len(text) > 1200:
            return template("empty_or_too_long")
        cites = list(dict.fromkeys(_CITE.findall(text)))
        if not cites:
            return template("no_citation")
        if _BANNED.search(text):
            return template("banned_claim")
        if validate.check_model_text(text, cites, figures):
            return template("ungrounded")
        return Para(text, "model", cites), "model", ""

    # -------------------------------------------------------------- translation (an aid; figures are never touched)
    def _translate(self, doc: Doc, lang: str) -> dict:
        """Translate only section titles, headlines, reasons, note text, the summary and the disclaimer. An item whose
        translation changes any digit sequence (or fails) keeps its English. Figure text and tables are never sent."""
        if lang == "en":
            return {}
        if self.translate is None:
            doc.disclaimer += " (Shown in English: translation was not available.)"
            return {"translation": "unavailable", "language_requested": lang}
        doc.language = lang
        items: list[tuple[str, Callable[[str], None]]] = []

        def add(text: str, setter: Callable[[str], None]) -> None:
            if text and text.strip():
                items.append((text, setter))

        for s in doc.sections:
            add(s.title, lambda v, s=s: setattr(s, "title", v))
            add(s.headline, lambda v, s=s: setattr(s, "headline", v))
            add(s.reason, lambda v, s=s: setattr(s, "reason", v))
            for b in s.blocks:
                if isinstance(b, Note):
                    add(b.text, lambda v, b=b: setattr(b, "text", v))
        if doc.summary is not None:
            add(doc.summary.text, lambda v: setattr(doc.summary, "text", v))
        add(doc.disclaimer, lambda v: setattr(doc, "disclaimer", v))
        done = kept = 0
        for text, setter in items:
            try:
                out = (_call_translate(self.translate, text, lang) or "").strip()
            except Exception:
                out = ""
            if out and _digits(out) == _digits(text):
                setter(out)
                done += 1
            else:
                kept += 1
        return {"translation": "applied", "translated_items": done, "kept_english_items": kept,
                "language_name": LANG_NAMES.get(lang, lang)}

    # -------------------------------------------------------------- delegated kinds
    def _delegated(self, business_id: int, skill: Skill, context: dict, fmt: str, trace: Optional[Trace], t0: float,
                   assumed: Optional[dict] = None) -> GeneratedDoc:
        missing = [k for k in skill.requires if context.get(k) in (None, "")]
        if missing:
            raise ValueError(f"To prepare the {skill.title} I still need: {', '.join(missing)}.")
        lang = str(context.get("language") or "en")
        tr = (lambda text: _call_translate(self.translate, text, lang)) if (self.translate and lang != "en") else None
        fallbacks: list[str] = []
        if skill.delegate == "dossier":
            pdf = DossierAgent(self.conn, self.llm).build(business_id, trace=trace)
        elif skill.delegate == "application":
            req = AppRequest(bank=str(context["bank"]), scheme=str(context.get("scheme") or "Other"),
                             amount_rupees=self._int(context, "amount_rupees"), purpose=str(context["purpose"]),
                             tenure_months=self._int(context, "tenure_months", 36),
                             phone=str(context.get("phone") or ""), address=str(context.get("address") or ""))
            pdf = ApplicationAgent(self.conn, self.llm, tr).build(business_id, req, trace=trace)
        elif skill.delegate == "dpr":
            agent = DprAgent(self.conn, self.llm, tr)
            pdf = agent.build(business_id, self._dpr_request(context), trace=trace)
            fallbacks = list(agent.fallbacks)
        else:                                        # pragma: no cover - the loader rejects other values
            raise ValueError(f"unknown delegate {skill.delegate!r}")
        if assumed:
            pdf = _stamp_assumed(pdf, assumed)
        stub = Doc(kind=skill.kind, title=skill.title, business_name="", generated_on=date.today().isoformat())
        name = render.filename(stub, "pdf")
        pp = passport.issue(self.conn, business_id, pdf, "pdf", skill.kind, title=skill.title, applicable=False)
        pdf, sha = pp.data, pp.file_sha256
        duration = int((time.perf_counter() - t0) * 1000)
        metrics = {"delegate": skill.delegate, "bytes": len(pdf), "summary_by": "delegate", "fallbacks": len(fallbacks)}
        if assumed:
            metrics["assumed"] = list(assumed.get("en") or [])
        saved_ctx = {k: v for k, v in context.items() if v not in (None, "")}
        doc_id = store.save(self.conn, business_id, skill.kind, "pdf", _json_safe(saved_ctx), None, sha, [], metrics,
                            _model_name(self.llm) if self.llm is not None else "none", duration)
        store.audit_log({"event": "generate", "doc_id": doc_id, "business_id": business_id, "kind": skill.kind, "fmt": "pdf",
                         "sha256": sha, "context_keys": list(saved_ctx), "flag_codes": [], "section_statuses": {},
                         "metrics": metrics, "model_used": "delegate:" + skill.delegate, "duration_ms": duration,
                         "review_required": True})
        passport.link(self.conn, pp.token, doc_id)
        if trace:
            trace.emit("doc_agent", "agent_end", {"doc_id": doc_id, "kind": skill.kind, "delegate": skill.delegate}, latency_ms=duration)
        return GeneratedDoc(doc_id, skill.kind, "pdf", pdf, "application/pdf", name, [], True, metrics, "draft",
                            describe(skill.title, saved_ctx, "pdf", None, verb="Prepared"), pp.info())

    @staticmethod
    def _int(ctx: dict, key: str, default: Optional[int] = None) -> int:
        v = ctx.get(key)
        if v in (None, ""):
            if default is None:
                raise ValueError(f"{key} is needed")
            return default
        try:
            return int(float(str(v).replace(",", "")))
        except ValueError as e:
            raise ValueError(f"{key} must be a number, got {v!r}") from e

    def _dpr_request(self, ctx: dict) -> DprRequest:
        def num(key: str, cast):
            v = ctx.get(key)
            if v in (None, ""):
                return None
            try:
                return cast(float(str(v).replace(",", "")))
            except ValueError as e:
                raise ValueError(f"{key} must be a number, got {v!r}") from e

        return DprRequest(scheme=str(ctx.get("scheme") or "PMEGP"), activity=str(ctx.get("activity") or ""),
                          project_cost_rupees=num("project_cost_rupees", int), own_contribution_rupees=num("own_contribution_rupees", int),
                          loan_amount_rupees=num("loan_amount_rupees", int) if ctx.get("loan_amount_rupees") not in (None, "") else
                          (num("amount_rupees", int) if ctx.get("amount_rupees") not in (None, "") else None),
                          employees=num("employees", int), tenure_months=num("tenure_months", int) or 60,
                          interest_rate_pct=num("interest_rate_pct", float), product_or_service=str(ctx.get("product_or_service") or ""),
                          growth_pct=num("growth_pct", float) or 0.0)
