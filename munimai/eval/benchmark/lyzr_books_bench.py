"""
Every plain-language books answer is compared with the figure the app's own code
computes (backend/analytics/series.py). Spends Lyzr credits: each question is a
manager call plus the specialist.

Run (from munimai/):  python -m eval.benchmark.lyzr_books_bench
"""

from __future__ import annotations

import psycopg

from backend.agents import lyzr_chat
from backend.agents.lyzr_team import DEMO_PHONE
from backend.analytics import series
from backend.analytics.grounding import numbers_in
from backend.config import DBSettings
from backend.trace import Trace

END = (2026, 11)  # last month in the demo books


def cases(months, s) -> list[tuple[str, float, str]]:
    """(question, expected figure, month that must be named or "")."""
    at = {m: i for i, m in enumerate(months)}
    sold = [i for i in range(len(months)) if s["sales"][i] > 0]
    low = min(sold, key=lambda i: s["sales"][i])
    return [
        ("How much did I sell in October?", s["sales"][at[(2026, 10)]], "October"),
        ("What were my purchases last month?", s["purchases"][at[END]], "November"),
        ("Did I sell anything in September?", s["sales"][at[(2026, 9)]], "September"),
        ("What are my total sales before GST across all months?", s["sales"].sum(), ""),
        ("Which month had my lowest sales, leaving out months with none?", s["sales"][low], "November"),
        ("How much GST did I pay on purchases in June?", s["input_tax"][at[(2026, 6)]], "June"),
    ]


def main() -> None:
    real, box = lyzr_chat._run, {}

    def spy(question, business_id):
        box["r"] = real(question, business_id)
        return box["r"]

    lyzr_chat._run = spy
    right = shown = 0
    with psycopg.connect(DBSettings.from_env().conninfo) as conn:
        bid = conn.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s", (DEMO_PHONE,)).fetchone()[0]
        months, values = series.load(conn, bid, END, 12)
        for question, expected, month in cases(months, values):
            box.clear()
            answer = lyzr_chat.gated_answer(conn, bid, question, Trace(business_id=bid))
            reply = box.get("r", {}).get("reply", "")
            figures = [v for v, _, _ in numbers_in(reply)]
            zero = expected == 0 and any(w in reply.lower() for w in ("no sales", "did not", "didn't", "no, "))
            ok = (zero or any(abs(v - expected) <= 0.5 for v in figures)) and month.lower() in reply.lower()
            right += ok
            shown += answer is not None
            print(f"\n{question}\n  expected {expected:,.2f} {month} | matches: {ok} | passed check: {answer is not None}"
                  f" | route: {box.get('r', {}).get('route')}\n  {reply!r}")
    print(f"\nmatching the app's figure: {right}/6 | passed the check: {shown}/6")


if __name__ == "__main__":
    main()
