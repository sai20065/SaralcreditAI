"""
The document model every generated document is built in, once, and rendered from (PDF, DOCX, XLSX, JSON).

Design rules:
- Every figure carries where it came from (Provenance). Numbers are produced by code; a model may only
  phrase prose, and prose is checked against the figures it was given (see validate.py).
- Insufficient data is a visible status on the section, never a silent omission or a guess.
- Flags are named codes decided by code. Any flag makes the section "needs review" for the owner.
- The model serialises to plain JSON (to_dict/from_dict) so a stored document can be re-rendered in
  another format without recomputing anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Optional, Union

SOURCE_KINDS = ("books", "document", "owner", "assumption", "agent", "official_web", "unofficial_web")
METHODS = ("computed", "read", "stated", "assumed")
STATUSES = ("verified", "indicative", "insufficient")
FLAG_CODES = (
    "missing_field",        # a value the document needs is absent (shown as a blank, listed for the owner)
    "insufficient_data",    # too little data for the section; nothing is guessed
    "arithmetic_mismatch",  # a table total does not equal the sum of its rows
    "ungrounded_number",    # model-written prose contains a number not in the figures it was given
    "uncited_claim",        # model-written prose cites a fact that does not exist, or cites none
    "no_consent",           # section needs owner consent that is not on record
    "assumption_used",      # a figure rests on a stated assumption, not on data
    "needs_owner_input",    # the owner must supply or confirm something before this is usable
)


@dataclass(frozen=True)
class Provenance:
    kind: str               # one of SOURCE_KINDS
    ref: str                # human-readable pointer, e.g. "ledger_entries 2026-01..2026-12", "documents#12 p.2"
    method: str = "computed"  # one of METHODS

    def label(self) -> str:
        return {"books": "from your books", "document": "read from an uploaded document",
                "owner": "stated by you", "assumption": "assumption", "agent": "computed by an agent",
                "official_web": "official source", "unofficial_web": "not an official source"}.get(self.kind, self.kind)


@dataclass
class Figure:
    label: str
    text: str                                   # display form, e.g. "Rs 12,34,000"
    value: Optional[Union[int, float, str]] = None  # raw value (paise as int for money)
    unit: str = ""                              # paise | days | percent | count | text
    prov: Optional[Provenance] = None
    fid: str = ""                               # F1..Fn, assigned by Doc.number_figures()


@dataclass
class Cell:
    text: str
    value: Optional[Union[int, float]] = None   # raw numeric value for sums and spreadsheet export


@dataclass
class Para:
    text: str
    authored_by: str = "code"                   # "code" | "model"
    cites: list[str] = field(default_factory=list)  # figure ids a model-written paragraph relied on


@dataclass
class FigureRow:
    """Key facts shown side by side (tiles)."""
    figures: list[Figure] = field(default_factory=list)


@dataclass
class Table:
    headers: list[str]
    rows: list[list[Cell]]
    caption: str = ""
    sum_col: Optional[int] = None               # if set, the LAST row is a total of rows[:-1] in this column
    prov: Optional[Provenance] = None


@dataclass
class Note:
    text: str
    kind: str = "info"                          # "info" | "warning"


Block = Union[Para, FigureRow, Table, Note]


@dataclass
class Flag:
    code: str                                   # one of FLAG_CODES
    message: str
    section: str = ""


@dataclass
class Section:
    key: str
    title: str
    status: str = "verified"                    # one of STATUSES
    reason: str = ""                            # why not verified, in plain words
    blocks: list[Block] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    headline: str = ""                          # what the data says, stated by code (e.g. "Two customers pay 71% of your sales")

    def add_flag(self, code: str, message: str) -> None:
        self.flags.append(Flag(code, message, self.key))


@dataclass
class Doc:
    kind: str
    title: str
    business_name: str
    generated_on: str                           # ISO date
    language: str = "en"
    audience: str = "owner"                     # "owner" | "bank" | "advisor"
    context: dict = field(default_factory=dict)
    sections: list[Section] = field(default_factory=list)
    summary: Optional[Para] = None
    disclaimer: str = ""
    metrics: dict = field(default_factory=dict)  # filled by validate.score()

    def figures(self) -> Iterator[Figure]:
        for s in self.sections:
            for b in s.blocks:
                if isinstance(b, FigureRow):
                    yield from b.figures

    def number_figures(self) -> dict[str, Figure]:
        """Assign F1..Fn in reading order; returns {fid: Figure}."""
        out: dict[str, Figure] = {}
        for i, f in enumerate(self.figures(), 1):
            f.fid = f"F{i}"
            out[f.fid] = f
        return out

    def all_flags(self) -> list[Flag]:
        return [f for s in self.sections for f in s.flags]

    def needs_review(self) -> list[Section]:
        return [s for s in self.sections if s.flags or s.status == "insufficient"]

    def to_dict(self) -> dict:
        return _enc(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Doc":
        return _dec_doc(d)


# ---- JSON (de)serialisation: explicit tags so a stored document re-renders exactly ----

def _enc(o: Any) -> Any:
    if isinstance(o, Doc):
        d = {k: _enc(v) for k, v in o.__dict__.items()}
        return d
    if isinstance(o, Section):
        return {"key": o.key, "title": o.title, "status": o.status, "reason": o.reason, "headline": o.headline,
                "blocks": [_enc(b) for b in o.blocks], "flags": [_enc(f) for f in o.flags]}
    if isinstance(o, Para):
        return {"_t": "para", "text": o.text, "authored_by": o.authored_by, "cites": list(o.cites)}
    if isinstance(o, FigureRow):
        return {"_t": "figures", "figures": [_enc(f) for f in o.figures]}
    if isinstance(o, Table):
        return {"_t": "table", "headers": list(o.headers), "caption": o.caption, "sum_col": o.sum_col,
                "rows": [[_enc(c) for c in r] for r in o.rows], "prov": _enc(o.prov)}
    if isinstance(o, Note):
        return {"_t": "note", "text": o.text, "kind": o.kind}
    if isinstance(o, (Figure, Cell, Flag, Provenance)):
        return {k: _enc(v) for k, v in o.__dict__.items()}
    if isinstance(o, dict):
        return {k: _enc(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_enc(v) for v in o]
    return o


def _prov(d: Optional[dict]) -> Optional[Provenance]:
    return Provenance(**d) if d else None


def _figure(d: dict) -> Figure:
    return Figure(label=d["label"], text=d["text"], value=d.get("value"), unit=d.get("unit", ""),
                  prov=_prov(d.get("prov")), fid=d.get("fid", ""))


def _block(d: dict) -> Block:
    t = d["_t"]
    if t == "para":
        return Para(d["text"], d.get("authored_by", "code"), list(d.get("cites", [])))
    if t == "figures":
        return FigureRow([_figure(f) for f in d["figures"]])
    if t == "table":
        return Table(list(d["headers"]), [[Cell(c["text"], c.get("value")) for c in r] for r in d["rows"]],
                     d.get("caption", ""), d.get("sum_col"), _prov(d.get("prov")))
    if t == "note":
        return Note(d["text"], d.get("kind", "info"))
    raise ValueError(f"unknown block type {t!r}")


def _dec_doc(d: dict) -> Doc:
    secs = [Section(s["key"], s["title"], s.get("status", "verified"), s.get("reason", ""),
                    [_block(b) for b in s.get("blocks", [])],
                    [Flag(f["code"], f["message"], f.get("section", "")) for f in s.get("flags", [])],
                    s.get("headline", ""))
            for s in d.get("sections", [])]
    summ = d.get("summary")
    return Doc(kind=d["kind"], title=d["title"], business_name=d["business_name"], generated_on=d["generated_on"],
               language=d.get("language", "en"), audience=d.get("audience", "owner"), context=dict(d.get("context", {})),
               sections=secs, summary=Para(summ["text"], summ.get("authored_by", "model"), list(summ.get("cites", []))) if summ else None,
               disclaimer=d.get("disclaimer", ""), metrics=dict(d.get("metrics", {})))
