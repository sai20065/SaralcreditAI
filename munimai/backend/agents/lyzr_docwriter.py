"""
The Lyzr part of the document system: one hosted agent that words the single executive summary at the top of a generated document.

It is a drop-in for the model the DocAgent already uses (`.chat(messages)`), so the DocAgent's own checks stay the only gate: the
summary is kept only if it cites real fact numbers, quotes no number that is not in those facts, and uses no promise or decision
wording. Otherwise the fixed template is used. Nothing else about a document comes from Lyzr: sections, figures, flags, review rules
and rendering are code.

Only made-up businesses may be sent: the shared demo business and the synthetic MSMEs from testdata/synthetic_msmes/. Anything else,
a Lyzr error, or LYZR_DOCS unset means the local model (or the template) is used. One call per document, so credits track documents made.
"""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from typing import Any, Optional

import psycopg
from pydantic import BaseModel

from ..docstore import mask_ids
from .lyzr_chat import TIMEOUT_S, _clients, _event_loop
from .lyzr_team import agent_ids, is_demo

SYNTHETIC_PREFIX = "web:synthetic-msme-"
AGENT = "doc-writer"


class DocSummary(BaseModel):
    summary: str


def enabled() -> bool:
    return os.environ.get("LYZR_DOCS", "") == "1"


def may_send(conn: psycopg.Connection, business_id: int) -> bool:
    """True only for a made-up business: the demo business, or a synthetic MSME from the test data."""
    if is_demo(conn, business_id):
        return True
    return conn.execute("SELECT 1 FROM businesses WHERE id=%s AND is_synthetic AND whatsapp_phone LIKE %s",
                        (business_id, SYNTHETIC_PREFIX + "%")).fetchone() is not None


def parse(raw: str) -> str:
    """The summary text from a reply that should be {"summary": "..."} but may be plain text."""
    start, end = raw.find("{"), raw.rfind("}")
    if 0 <= start < end:
        try:
            return DocSummary.model_validate_json(raw[start:end + 1]).summary.strip()
        except ValueError:
            pass
    return raw.strip()


async def _ask(prompt: str) -> str:
    studio, _ = await _clients()
    agent = await studio.aget_agent(agent_ids()[AGENT])
    return parse((await agent.arun(prompt)).response)


def _call_lyzr(prompt: str) -> str:
    return asyncio.run_coroutine_threadsafe(asyncio.wait_for(_ask(prompt), TIMEOUT_S), _event_loop()).result()


class LyzrDocWriter:
    """What the DocAgent calls instead of a local model. `fallback` is the local model used if Lyzr is unreachable."""

    def __init__(self, fallback: Any = None):
        self.fallback, self.used = fallback, "lyzr"

    @property
    def s(self) -> SimpleNamespace:             # how DocAgent names the model in its metrics and audit log
        return SimpleNamespace(model_served_name="lyzr:doc-writer" if self.used == "lyzr" else
                               str(getattr(getattr(self.fallback, "s", None), "model_served_name", "local-model")))

    def chat(self, messages: list[dict], **kw: Any) -> SimpleNamespace:
        prompt = mask_ids("\n\n".join(str(m.get("content", "")) for m in messages))
        try:
            self.used = "lyzr"
            return SimpleNamespace(text=_call_lyzr(prompt))
        except Exception:                        # outside service: the document is still made, with the local model or the template
            self.used = "fallback"
            if self.fallback is None:
                raise
            return self.fallback.chat(messages, **kw)


def writer_for(conn: psycopg.Connection, business_id: Optional[int], local: Any) -> Any:
    """The model to hand the DocAgent for this business: Lyzr for a made-up business when switched on, else the local one."""
    if business_id is not None and enabled() and may_send(conn, business_id):
        return LyzrDocWriter(local)
    return local

