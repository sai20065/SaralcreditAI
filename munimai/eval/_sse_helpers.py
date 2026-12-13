"""Shared helpers for the interaction tests: drive /sim/chat in-process and read its server-sent events. Not a test module."""

from __future__ import annotations

import json
import os
import uuid
from types import SimpleNamespace

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

load_dotenv()


class NoModel:
    """A boss model that never answers usefully: every LLM-written paragraph takes its template fallback."""
    def chat(self, *a, **k):
        return SimpleNamespace(text="")

    def json_call(self, *a, **k):
        return {}


def parse_sse(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.split("\n\n"):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if len(lines) >= 2 and lines[0].startswith("event: ") and lines[1].startswith("data: "):
            out.append((lines[0][7:], json.loads(lines[1][6:])))
    return out


class Chat:
    """One browser: a fixed X-Munim-Id, so pending questions and the business persist across turns."""

    def __init__(self, gw, lang: str = "auto") -> None:
        self.client = TestClient(gw.app)
        self.headers = {"X-Munim-Id": "pytest-" + uuid.uuid4().hex[:12]}
        self.lang = lang

    def say(self, text: str) -> list[tuple[str, dict]]:
        r = self.client.post("/sim/chat", data={"text": text, "language": self.lang, "speak": "0"}, headers=self.headers)
        assert r.status_code == 200
        return parse_sse(r.text)

    def fetch(self, url: str) -> bytes:
        r = self.client.get(url, headers=self.headers)
        assert r.status_code == 200
        return r.content


def kinds(events) -> list[str]:
    return [e for e, _ in events]


def first(events, name: str) -> dict:
    return next(d for e, d in events if e == name)


@pytest.fixture()
def gw(monkeypatch):
    """The real gateway with the model stubbed and Bhashini off, so nothing outside this machine is called."""
    from backend import gateway
    monkeypatch.setattr(gateway, "_llm", NoModel())
    monkeypatch.setattr(gateway, "_bhashini", None)
    monkeypatch.setenv("INTENT_SLOTS_LLM", "0")
    monkeypatch.setenv("DIRECT_DOCS", "1")
    gateway._PENDING.clear()
    return gateway
