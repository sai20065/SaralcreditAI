"""
Browser check of the document maker against the REAL backend (no route stubs): free-text request, the picker,
review and rating, a real download, and the chat path ("generate ... as a word file").

Run (separate gateway, never the one in use):  python uitest/docgen_real.py [port]
"""
import os
import sys
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

sys.argv = sys.argv[:1] + ([sys.argv[1]] if len(sys.argv) > 1 else ["8099"])
sys.path.insert(0, str(Path(__file__).resolve().parent))
import features as F  # noqa: E402  (reuses seed(), newpage(), check(), overflow())

SHOTS = F.SHOTS.parent / "docgen_real"; SHOTS.mkdir(parents=True, exist_ok=True)


def run(b, vpname, vp, theme):
    tag = f"{vpname}-{theme}"; mobile = vpname == "phone"
    ctx, pg, errs = F.newpage(b, F.seed("rich"), vp, theme)
    pg.goto(F.BASE + "/#chat"); pg.wait_for_timeout(2500)
    F.open_panel(pg, "files", mobile)
    pg.wait_for_selector("#genSec:not([hidden])", timeout=10000)
    F.check(pg.locator("#myDocs .empty").count() == 1, f"{tag}: new owner starts with no documents")

    # 1. free text -> a real receivables report as Excel
    pg.fill("#genText", "a receivables report for SBI as excel")
    pg.click("#genGo"); pg.wait_for_selector("#genOut .dcard [data-review]", timeout=90000)
    F.check("Money owed" in pg.inner_text("#genOut") or "eceivable" in pg.inner_text("#genOut"), f"{tag}: card names the document")
    F.check(pg.locator("#genOut .dcard .chip", has_text="Draft").count() >= 1, f"{tag}: starts as a draft")
    href = pg.get_attribute("#genOut a.chip", "href")
    r = requests.get(F.BASE + href, timeout=30)
    F.check(r.ok and r.content[:2] == b"PK", f"{tag}: real .xlsx downloads ({len(r.content)} bytes)")
    F.check("missing_field" not in pg.inner_text("#genOut") and "ungrounded" not in pg.inner_text("#genOut"), f"{tag}: no raw flag codes on screen")
    clipped = pg.evaluate("""() => { const c = document.querySelector('#genOut a.chip'), h = document.querySelector('#genOut .dcard');
        return c.getBoundingClientRect().right - h.getBoundingClientRect().right; }""")
    F.check(clipped <= 0.5, f"{tag}: download chip stays inside its card (overhang {clipped:.1f}px)")
    pg.screenshot(path=str(SHOTS / f"{tag}-receivables-card.png"))
    F.check(F.overflow(pg) <= 0, f"{tag}: no sideways scroll")

    # 2. another format of the same stored document
    with pg.expect_download(timeout=60000) as dl:
        pg.locator("#genOut [data-fmt]").first.click()
    F.check(dl.value.suggested_filename.rsplit(".", 1)[-1] in ("pdf", "docx", "json"), f"{tag}: other format downloads ({dl.value.suggested_filename})")

    # 3. review (needs a confirmation) then rating
    pg.click("#genOut [data-review]"); pg.wait_for_selector("#cfm.on"); pg.click("#cfmYes")
    try:
        pg.wait_for_selector("#genOut .chip:has-text('Reviewed')", timeout=20000)
    except Exception:
        pass
    F.check(pg.locator("#genOut .chip", has_text="Reviewed").count() >= 1, f"{tag}: marked reviewed after confirmation")
    pg.locator("#genOut .stars label[data-n='5']").click(); pg.fill("#genOut textarea", "clear"); pg.click("#genOut [data-send]"); pg.wait_for_timeout(1200)
    F.check(pg.locator("#genOut", has_text="Thank").count() == 1, f"{tag}: rating accepted")
    pg.wait_for_timeout(800)
    F.check(pg.locator("#myDocs .dl").count() == 1 and "5" in pg.inner_text("#myDocs"), f"{tag}: My documents lists it with the rating")

    # 4. picker -> compliance checklist as Word
    pg.click("#genPick"); pg.wait_for_selector("#genDlg.on"); pg.select_option("#gdKind", "compliance_checklist"); pg.wait_for_timeout(200)
    opts = pg.locator("#gdFmt option").all_inner_texts()
    F.check(any("Word" in o for o in opts), f"{tag}: picker offers Word for the checklist ({opts})")
    pg.select_option("#gdFmt", "docx"); pg.click("#gdGo"); pg.wait_for_selector("#genOut .dcard", timeout=90000)
    try:
        pg.wait_for_function("document.querySelectorAll('#myDocs .dl').length === 2", timeout=20000)
    except Exception:
        pass
    F.check(pg.locator("#genDlg.on").count() == 0, f"{tag}: picker closes on success")
    F.check(pg.locator("#myDocs .dl").count() == 2, f"{tag}: both documents listed")

    # 5. a request it cannot place -> asks instead of guessing
    pg.fill("#genText", "give me a document"); pg.click("#genGo"); pg.wait_for_selector("#genOut [data-kind]", timeout=60000)
    F.check(pg.locator("#genOut [data-kind]").count() >= 3, f"{tag}: unclear request shows choices ({pg.locator('#genOut [data-kind]').count()})")
    pg.screenshot(path=str(SHOTS / f"{tag}-clarify.png"))

    # 6. chat path
    if mobile:
        pg.click("#sideClose"); pg.wait_for_timeout(300)
    pg.click("#bnav [data-route=chat]" if mobile else "#tabs [data-route=chat]"); pg.wait_for_timeout(300)
    pg.fill("#msg", "generate a compliance checklist as a word file"); pg.keyboard.press("Enter")
    pg.wait_for_selector("#col .cardwrap [data-review]", timeout=120000)
    F.check("draft" in pg.inner_text("#col").lower(), f"{tag}: chat reply says it is a draft")
    F.check(pg.locator("#col a.chip[download]").count() >= 1, f"{tag}: chat shows a download chip")
    pg.screenshot(path=str(SHOTS / f"{tag}-chat.png"))
    F.check(F.overflow(pg) <= 0, f"{tag}: no sideways scroll in chat")
    small = pg.evaluate(F.JS_SMALL); F.check(not small, f"{tag}: targets >= 44px {small}")
    F.check(not errs, f"{tag}: no console errors {errs[:3]}")
    ctx.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        for vpname, vp in (("desktop", (1440, 900)), ("phone", (390, 844))):
            for theme in ("light", "dark"):
                run(b, vpname, vp, theme)
        b.close()
    print("\nfailures:", len(F.FAILS))
    for f in F.FAILS:
        print("  -", f)
    sys.exit(1 if F.FAILS else 0)
