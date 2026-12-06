"""Clean screenshots of the real app for the pitch deck (no caption overlays)."""
import sys, time, uuid
from pathlib import Path

import pymupdf
import requests
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "munimai"))
import make_demo2 as m2  # noqa: E402  (seed_books)

BASE = "http://127.0.0.1:8088"
OUT = HERE / "deckimg"; OUT.mkdir(exist_ok=True)
mid = "deck-" + uuid.uuid4().hex[:8]
H = {"X-Munim-Id": mid}

requests.get(BASE + "/sim/profile", headers=H)
requests.post(BASE + "/sim/profile", headers=H, json={"name": "Anita Tailors", "gstin": "29ABCDE1234F1Z5"})
conn, bid = m2.seed_books(mid)
requests.post(BASE + "/sim/consent", headers=H, json={"on": True})
with open(HERE / "assets" / "udyam.pdf", "rb") as f:
    requests.post(BASE + "/sim/image", headers=H, files={"file": ("udyam.pdf", f, "application/pdf")})
requests.post(BASE + "/sim/fit", headers=H, json={"attrs": {
    "activity": "manufacturing", "loan_amount": 1500000, "age": 34, "gender": "female", "category": "general",
    "education": "10th", "new_business": True, "availed_govt_subsidy": False, "loan_last_5y": False, "street_vendor": False,
    "artisan_trade": True, "govt_service": False, "entity_type": "proprietorship", "innovative": False,
    "msme_category": "micro", "years_incorporated": 5}})

with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge", headless=True, args=["--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width": 1440, "height": 810}, device_scale_factor=2)
    ctx.add_init_script(f"localStorage.setItem('munim_id','{mid}');localStorage.setItem('munim_skip','1');localStorage.setItem('munim_lang','kn')")
    pg = ctx.new_page()
    pg.goto(BASE + "/sim/"); pg.wait_for_selector("#ready .score b", timeout=60000); time.sleep(1.5)
    # (a) Kannada question, Kannada reply, readiness card
    pg.fill("#msg", "ಸಾಲಕ್ಕಾಗಿ ನನ್ನ ಪುಸ್ತಕಗಳು ಎಷ್ಟು ಸಿದ್ಧವಾಗಿವೆ?"); pg.keyboard.press("Enter")
    pg.wait_for_selector(".cardwrap", timeout=120000); time.sleep(4.0)
    pg.screenshot(path=str(OUT / "kn.png"))
    # (b) scheme fit results
    pg.click("#fitBtn"); pg.wait_for_selector("#fitOut details.sc", timeout=30000); time.sleep(0.8)
    pg.locator("#fitOut details.sc", has_text="Startup India").first.scroll_into_view_if_needed(); time.sleep(0.8)
    pg.screenshot(path=str(OUT / "fit.png"))
    pg.click("#fitClose")
    # (c) readiness panel
    pg.evaluate("document.getElementById('side').scrollTo(0, document.getElementById('readySec').offsetTop - 20)"); time.sleep(0.6)
    pg.screenshot(path=str(OUT / "ready.png"))
    # (d) bank file -> verify page
    pg.click("#bankBtn"); pg.wait_for_function("document.querySelectorAll('a.chip').length>=2", timeout=240000)
    href = pg.locator("a.chip", has_text="SaralcreditAI-bank-file").last.get_attribute("href")
    verify = pg.locator("a.chip", has_text="Verify page").last.get_attribute("href")
    data = pg.request.get(BASE + href).body()
    d = pymupdf.open(stream=data, filetype="pdf")
    d[0].get_pixmap(dpi=130).save(str(OUT / "bankpdf.png")); d[1].get_pixmap(dpi=130).save(str(OUT / "bankpdf2.png"))
    v = ctx.new_page(); v.set_viewport_size({"width": 900, "height": 760})
    v.goto(BASE + verify); time.sleep(1.0); v.screenshot(path=str(OUT / "verify.png"))
    b.close()
print("done", mid)
