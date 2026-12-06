"""
The Lyzr chart-picker: one hosted agent that chooses which of the 40 chart types best fits each piece of data in a document.

It sees only the SHAPE of the data (section, chart types that fit, number of points, why it may help), never a figure, so no business
numbers leave the machine. The code gates its answer: an idx or chart type that was not offered is dropped, there is at most one chart
per opportunity and a fixed cap overall, and a caption containing a digit is blanked. Nothing the agent says reaches the page except a
chart type the code already said was valid and a caption without numbers; the charts themselves are drawn from computed data.

Order of use: Lyzr (LYZR_CHARTS=1, made-up businesses only) -> the local model -> None, and the caller falls back to fixed rules.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any, Optional

import psycopg
from pydantic import BaseModel

from .lyzr_chat import TIMEOUT_S, _clients, _event_loop
from .lyzr_docwriter import may_send
from .lyzr_team import agent_ids

AGENT = "chart-picker"
MAX_PICKS = 8
_DIGIT = re.compile(r"\d")


class ChartPick(BaseModel):
    idx: int
    chart_type: str
    caption: str = ""


class PickSchema(BaseModel):                    # what Lyzr is asked to return: every field required, no defaults (a defaulted field is
    idx: int                                    # left out of the schema's required list, and Lyzr answers such a schema with a 500)
    chart_type: str
    caption: str


class PicksSchema(BaseModel):
    selections: list[PickSchema]


def enabled() -> bool:
    return os.environ.get("LYZR_CHARTS", "") == "1"


def describe(opps: list[Any]) -> list[dict]:
    """What the agent is allowed to see about each opportunity: no values."""
    return [{"idx": i, "section": o.section_key, "chart_types": list(o.chart_types_possible),
             "points": _points(o.data), "why": o.reason} for i, o in enumerate(opps)]


def _points(data: Any) -> int:
    if isinstance(data, dict):
        for v in data.values():
            if isinstance(v, (list, tuple)) and v:
                return len(v)
        return 1
    return len(data) if isinstance(data, (list, tuple)) else 1


def build_prompt(opps: list[Any], audience: str, max_n: int = MAX_PICKS) -> str:
    return (f"Audience: {audience}\nPick at most {max_n} charts.\nOpportunities:\n"
            + json.dumps(describe(opps), ensure_ascii=False))


def parse(raw: str) -> list[ChartPick]:
    """Lenient on purpose: a local model may leave out a caption. Anything that is not a pick is skipped."""
    start, end = raw.find("{"), raw.rfind("}")
    if not 0 <= start < end:
        return []
    try:
        rows = json.loads(raw[start:end + 1]).get("selections", [])
        return [ChartPick(idx=int(r["idx"]), chart_type=str(r["chart_type"]), caption=str(r.get("caption") or ""))
                for r in rows if isinstance(r, dict) and "idx" in r and "chart_type" in r]
    except (ValueError, TypeError, AttributeError):
        return []


def gate(picks: list[ChartPick], opps: list[Any], max_n: int = MAX_PICKS) -> list[ChartPick]:
    """Keep only picks the code already considers valid; blank any caption that carries a number."""
    kept, used = [], set()
    for p in picks:
        if len(kept) >= max_n:
            break
        if not 0 <= p.idx < len(opps) or p.idx in used or p.chart_type not in opps[p.idx].chart_types_possible:
            continue
        used.add(p.idx)
        kept.append(ChartPick(idx=p.idx, chart_type=p.chart_type, caption="" if _DIGIT.search(p.caption) else p.caption.strip()))
    return kept


async def _ask(prompt: str) -> str:
    studio, _ = await _clients()
    agent = await studio.aget_agent(agent_ids()[AGENT])
    return (await agent.arun(prompt)).response


def _call_lyzr(prompt: str) -> str:
    return asyncio.run_coroutine_threadsafe(asyncio.wait_for(_ask(prompt), TIMEOUT_S), _event_loop()).result()


def _call_local(local: Any, prompt: str) -> str:
    system = ("Choose charts for a business document. Reply with JSON only: "
              '{"selections": [{"idx": 0, "chart_type": "...", "caption": "..."}]}. Use only idx and chart_type values listed; '
              "captions are one short sentence with no numbers.")
    if hasattr(local, "json_call"):
        return json.dumps(local.json_call(system, prompt))
    return local.chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}]).text


def pick(conn: Optional[psycopg.Connection], business_id: Optional[int], opps: list[Any], audience: str = "owner", *,
         local: Any = None, max_n: int = MAX_PICKS) -> Optional[list[ChartPick]]:
    """Gated picks from Lyzr, else the local model, else None (the caller then uses its fixed rules)."""
    if not opps:
        return []
    prompt = build_prompt(opps, audience, max_n)
    attempts = []
    if enabled() and conn is not None and business_id is not None and may_send(conn, business_id):
        attempts.append(_call_lyzr)
    if local is not None:
        attempts.append(lambda p: _call_local(local, p))
    for call in attempts:
        try:
            picks = gate(parse(call(prompt)), opps, max_n)
        except Exception:                                   # outside service or bad reply: try the next, then the rules
            continue
        if picks:
            return picks
    return None
