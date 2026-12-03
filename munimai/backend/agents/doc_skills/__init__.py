"""
Document kinds, one SKILL.md each. A kind is a recipe: an ordered list of section keys plus the writing
guidance for the one model call that drafts the executive summary.

Same file shape as backend/agents/lyzr_skills/*/SKILL.md (a `---` frontmatter block, then the body), with
machine-readable `key: value` lines in the frontmatter. No YAML library is used: one line, one key.

  name        the kind (same as the folder name)
  title       what the owner sees ("Receivables report")
  description one line for the picker
  audience    owner | bank | advisor
  sections    comma-separated section keys, in order (empty for delegated kinds and for `custom`)
  formats     comma list among pdf, docx, xlsx, json
  delegate    optional: dossier | application | dpr (the kind is built by that existing PDF agent)
  needs_consent  optional: the consent purpose some sections need (they are marked insufficient without it)
  context     comma list of context keys the planner may fill and the owner may set
  requires    optional: context keys that must be present before generating (delegated kinds)
  triggers    comma list of phrases the planner matches (any script)

Editing a recipe here changes the generated document with no code change. Nothing is cached: the files are
read on every call, so an edit is live on the next request.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

SKILLS_DIR = Path(__file__).parent

FORMATS = ("pdf", "docx", "xlsx", "json")
AUDIENCES = ("owner", "bank", "advisor")
DELEGATES = ("dossier", "application", "dpr")

# display order in pickers; any other kind found on disk follows alphabetically
KIND_ORDER = ("business_profile", "credit_summary", "scheme_eligibility", "compliance_checklist",
              "receivables_report", "gst_summary", "monthly_report", "bank_ready_pack", "loan_application",
              "dpr", "custom")


@dataclass(frozen=True)
class Skill:
    kind: str
    title: str
    description: str
    audience: str
    sections: tuple[str, ...]
    formats: tuple[str, ...]
    delegate: str
    needs_consent: str
    context_keys: tuple[str, ...]
    requires: tuple[str, ...]
    triggers: tuple[str, ...]
    body: str                    # the writing guidance handed to the model for the executive summary
    path: str = ""


def _csv(value: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in (value or "").split(",") if x.strip())


def parse(text: str, kind_hint: str = "", path: str = "") -> Skill:
    """Parse one SKILL.md. Raises ValueError that names the file and the bad line."""
    where = path or kind_hint or "SKILL.md"
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"{where}: must start with a '---' frontmatter line")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise ValueError(f"{where}: frontmatter is not closed by a second '---' line") from None
    meta: dict[str, str] = {}
    for n, line in enumerate(lines[1:end], 2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"{where}:{n}: expected 'key: value', got {line!r}")
        k, v = line.split(":", 1)
        meta[k.strip().lower()] = v.strip()
    body = "\n".join(lines[end + 1:]).strip()
    kind = meta.get("name") or kind_hint
    if not kind:
        raise ValueError(f"{where}: missing 'name'")
    audience = meta.get("audience", "owner")
    if audience not in AUDIENCES:
        raise ValueError(f"{where}: audience must be one of {AUDIENCES}, got {audience!r}")
    formats = _csv(meta.get("formats", "pdf"))
    bad = [f for f in formats if f not in FORMATS]
    if bad or not formats:
        raise ValueError(f"{where}: formats must be a non-empty list among {FORMATS}, got {meta.get('formats')!r}")
    delegate = meta.get("delegate", "")
    if delegate and delegate not in DELEGATES:
        raise ValueError(f"{where}: delegate must be one of {DELEGATES}, got {delegate!r}")
    if delegate and formats != ("pdf",):
        raise ValueError(f"{where}: a delegated kind can only offer pdf")
    return Skill(kind=kind, title=meta.get("title") or kind.replace("_", " ").capitalize(),
                 description=meta.get("description", ""), audience=audience,
                 sections=_csv(meta.get("sections", "")), formats=formats, delegate=delegate,
                 needs_consent=meta.get("needs_consent", ""), context_keys=_csv(meta.get("context", "")),
                 requires=_csv(meta.get("requires", "")),
                 triggers=tuple(t.lower() for t in _csv(meta.get("triggers", ""))), body=body, path=path)


def load_all(root: Optional[Path] = None) -> dict[str, Skill]:
    """Every kind under `root` (default: this folder), keyed by kind, in display order."""
    root = Path(root) if root is not None else SKILLS_DIR
    found: dict[str, Skill] = {}
    for d in sorted(p for p in root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()):
        f = d / "SKILL.md"
        s = parse(f.read_text(encoding="utf-8"), kind_hint=d.name, path=str(f))
        found[s.kind] = s
    order = [k for k in KIND_ORDER if k in found] + sorted(k for k in found if k not in KIND_ORDER)
    return {k: found[k] for k in order}


def load(kind: str, root: Optional[Path] = None) -> Skill:
    skills = load_all(root)
    if kind not in skills:
        raise ValueError(f"unknown document kind {kind!r}; known kinds: {', '.join(skills)}")
    return skills[kind]
