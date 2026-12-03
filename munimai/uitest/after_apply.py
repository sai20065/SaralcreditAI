"""
Browser check of the "After you apply" section of the Plan tab, against the real backend.
Run (separate gateway, never the one in use):  python uitest/after_apply.py [port]
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

sys.argv = sys.argv[:1] + ([sys.argv[1]] if len(sys.argv) > 1 else ["8099"])
sys.path.insert(0, str(Path(__file__).resolve().parent))
import features as F  # noqa: E402

SHOTS = F.SHOTS.parent / "after_apply"; SHOTS.mkdir(parents=True, exist_ok=True)


def open_plan(pg, mobile):
    if mobile:
        pg.click("#sideBtn"); pg.wait_for_timeout(350)
    pg.click("#ptabs [data-p=plan]")
    pg.wait_for_selector("#plan .stp", timeout=15000)


def run(b, vpname, vp, theme, lang="en"):
    tag = f"{vpname}-{theme}" + ("" if lang == "en" else f"-{lang}"); mobile = vpname == "phone"
    mid = F.seed("thin")
    h = {"X-Munim-Id": mid, "Content-Type": "application/json"}
    ctx, pg, errs = F.newpage(b, mid, vp, theme, lang)
    pg.goto(F.BASE + "/#chat"); pg.wait_for_timeout(1500)

    # nothing reported and the plan not complete: the section stays out of the way
    open_plan(pg, mobile)
    F.check(pg.locator("#plan .after").count() == 0, f"{tag}: no 'after you apply' clutter before there is anything to say")

    # the owner reported a submission (seeded through the API); the section appears
    requests.post(F.BASE + "/sim/goal/progress", headers=h, json={"stage": "submitted", "date": (date.today() - timedelta(days=9)).isoformat()}, timeout=60)
    pg.click("#ptabs [data-p=books]"); pg.click("#ptabs [data-p=plan]"); pg.wait_for_selector("#plan .after", timeout=15000)
    F.check(pg.locator("#plan .after .stp").count() == 5, f"{tag}: five post-application steps")
    F.check(pg.locator("#plan .after .stp.done").count() == 1 and pg.locator("#plan .after .stp.needs_you").count() == 1, f"{tag}: one done, one waiting on the owner")
    pg.screenshot(path=str(SHOTS / f"{tag}-1-submitted.png"))
    if lang != "en":
        F.check(not errs, f"{tag}: no console errors {errs[:3]}")
        F.check(F.overflow(pg) <= 0, f"{tag}: no sideways scroll")
        ctx.close(); return

    # report the acknowledgment with the date control
    d = pg.locator("#rp-acknowledged")
    F.check(d.get_attribute("max") == date.today().isoformat(), f"{tag}: date cannot be in the future in the control")
    pg.fill("#rp-acknowledged", (date.today() - timedelta(days=7)).isoformat())
    pg.click("[data-rep=acknowledged]")
    pg.wait_for_selector("#plan .after .stp.done >> nth=1", timeout=15000)
    F.check("day(s) since you submitted" in pg.inner_text("#plan .after"), f"{tag}: waiting step shows days since submission")
    F.check("cannot predict" in pg.inner_text("#plan .after"), f"{tag}: no promise about the bank's decision")
    F.check(pg.evaluate("document.activeElement.id") == "afterH", f"{tag}: focus moves to the section heading")
    F.check(pg.locator("[data-rep=queried]").count() == 1, f"{tag}: 'bank asked for more' is offered, not forced")
    pg.screenshot(path=str(SHOTS / f"{tag}-2-acknowledged.png"))

    # a date before the submission is refused with a plain message
    pg.fill("#rp-sanctioned", (date.today() - timedelta(days=30)).isoformat()); pg.click("[data-rep=sanctioned]")
    pg.wait_for_selector("#toasts >> text=earlier than", timeout=10000)
    F.check(True, f"{tag}: an out-of-order date is refused with a plain message")

    # undo is allowed from the latest step backwards only
    pg.click("[data-undo=submitted]")
    pg.wait_for_selector("#toasts >> text=first", timeout=10000)
    F.check(pg.locator("#plan .after .stp.done").count() == 2, f"{tag}: cannot remove submission while the acknowledgment stands on it")
    pg.click("[data-undo=acknowledged]"); pg.wait_for_selector("#plan .after .stp.done >> nth=0", timeout=15000)
    pg.wait_for_function("document.querySelectorAll('#plan .after .stp.done').length === 1", timeout=15000)
    F.check(pg.locator("#rp-acknowledged").count() == 1, f"{tag}: undo reopens the acknowledgment step")

    F.check(F.overflow(pg) <= 0, f"{tag}: no sideways scroll")
    small = pg.evaluate(F.JS_SMALL); F.check(not small, f"{tag}: targets >= 44px {small}")
    pg.screenshot(path=str(SHOTS / f"{tag}-3-undone.png"))
    F.check(not errs, f"{tag}: no console errors {errs[:3]}")
    ctx.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        for vpname, vp in (("desktop", (1440, 900)), ("phone", (390, 844))):
            for theme in ("light", "dark"):
                run(b, vpname, vp, theme)
        for lg in ("hi", "kn"):
            run(b, "desktop", (1440, 900), "light", lg)
        b.close()
    print("\nfailures:", len(F.FAILS))
    for f in F.FAILS:
        print("  -", f)
    sys.exit(1 if F.FAILS else 0)
