"""
Make sample documents for one of the synthetic MSMEs with the real DocAgent and save them under docs/samples/new_documentation_features/.
The summary paragraph of each is written by the Lyzr doc-writer agent (one Lyzr call per document) behind the DocAgent's own checks;
pass --no-lyzr to use the fixed template instead (no credits).

Run from munimai/:  python -m scripts.make_doc_samples lakshmi-tailoring business_profile receivables_report:docx
                    python -m scripts.make_doc_samples lakshmi-tailoring --all
                    python -m scripts.make_doc_samples --pack        # join the PDFs in the folder into one sample pack with a cover page
"""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg

from backend.agents.doc_agent import DocAgent
from backend.agents.lyzr_docwriter import LyzrDocWriter
from backend.config import DBSettings
from backend.docgen.sections import SECTIONS  # noqa: F401  (import check)
from scripts.seed_synthetic_msmes import phone

OUT = Path(__file__).resolve().parent.parent / "docs" / "samples" / "new_documentation_features"
ALL = ["business_profile", "credit_summary", "receivables_report", "compliance_checklist", "scheme_eligibility", "gst_summary",
       "monthly_report", "dpr"]
CTX = {"dpr": {"scheme": "PMEGP", "activity": "service", "project_cost_rupees": 800000, "own_contribution_rupees": 80000,
               "employees": 4, "product_or_service": "Stitching and boutique services", "interest_rate_pct": 11.0}}


def pack() -> None:
    import pymupdf
    from backend.pdfdoc import html_to_pdf
    parts = sorted(OUT.glob("*__*.pdf"), key=lambda p: (p.name.split("__")[0] != "lakshmi-tailoring", ALL.index(p.stem.split("__")[1])
                                                        if p.stem.split("__")[1] in ALL else 99, p.name))
    rows = "".join(f"<tr><td>{p.stem.split('__')[1].replace('_', ' ').title()}</td><td>{p.stem.split('__')[0].replace('-', ' ').title()}</td></tr>"
                   for p in parts)
    cover = html_to_pdf(
        "<div class='note'><b>SYNTHETIC TEST DATA - the businesses, people, numbers and documents below are made up.</b></div>"
        "<h1>New documentation features: sample pack</h1><p>Documents produced by the DocAgent from the books and uploaded documents of made-up MSMEs. "
        "Every figure shows where it came from (F1, F2, ...). Code checks each document and lists what it flagged. "
        "The short summary at the top of most documents was written by a Lyzr agent and kept only because it passed the same checks; where it did not, "
        "a fixed summary was used and the page says so. Every document is a draft for the owner to review.</p>"
        f"<h2>Contents</h2><table><tr><th>Document</th><th>Business</th></tr>{rows}</table>"
        "<h2>What to look for</h2><p>The source line under every figure; the AI-written or template label on the summary; the review flags; "
        "the consent-gated sections; blanks left where the owner has not said something; the monthly report of Sri Ganesh General Stores, "
        "which shows the two problems planted in its books (a duplicated purchase invoice and a purchase without an invoice number).</p>")
    out = pymupdf.open(stream=cover, filetype="pdf")
    for p in parts:
        with pymupdf.open(p) as d:
            out.insert_pdf(d)
    out.subset_fonts()
    out.save(OUT.parent / "new_documentation_features_sample.pdf", garbage=4, deflate=True, clean=True)
    print("pack:", len(out), "pages,", len(parts), "documents")


def main() -> None:
    if "--pack" in sys.argv:
        return pack()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    slug, kinds = args[0], (ALL if "--all" in sys.argv else args[1:])
    OUT.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(DBSettings.from_env().conninfo) as conn:
        bid = conn.execute("SELECT id FROM businesses WHERE whatsapp_phone=%s", (phone(slug),)).fetchone()[0]
        agent = DocAgent(conn, None, None, summary_llm=None if "--no-lyzr" in sys.argv else LyzrDocWriter(None))
        for spec in kinds:
            kind, _, fmt = spec.partition(":")
            g = agent.generate(bid, kind, dict(CTX.get(kind, {})), fmt or "pdf")
            (OUT / f"{slug}__{kind}.{fmt or 'pdf'}").write_bytes(g.data)
            print(f"{kind:<22} {len(g.data):>7} bytes  summary_by={g.metrics.get('summary_by')} fallback={g.metrics.get('summary_fallback')!r} "
                  f"review_required={g.review_required} flags={sorted({f['code'] for f in g.flags})}")


if __name__ == "__main__":
    main()
