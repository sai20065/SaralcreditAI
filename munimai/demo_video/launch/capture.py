"""
Capture all footage for the launch film at 1080p.

Produces, under demo_video/launch/raw/:
  - card_*.png     branded title / divider / outro cards (design-system styled)
  - act_*.webm     per-act screen recordings, paced to that act's VO duration

Pacing honours the VO-driven rule: each act's capture length is set to the sum of its
lines' VO durations (from vo_timing.json), so audio and visuals line up at assembly.
"""
import json, os, math
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(ROOT, "raw")
BASE = "http://127.0.0.1:8089"
FONTS = BASE + "/ui2/vendor/fonts.css"
LOGO = BASE + "/ui2/brand/logo-mark.svg"
VW, VH = 1920, 1080

timing = json.load(open(os.path.join(ROOT, "vo_timing.json"), encoding="utf-8"))
def act_dur(act):
    return sum(t["dur"] for t in timing if t["act"] == act)

def hold(page, seconds):
    page.wait_for_timeout(int(seconds * 1000))

# ---------- branded cards (rendered via set_content, captured as PNG) ----------
CARD_CSS = f"""
<style>
@import url('{FONTS}');
*{{margin:0;box-sizing:border-box}}
html,body{{width:{VW}px;height:{VH}px;overflow:hidden}}
body{{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:28px;
  font-family:'Bricolage Grotesque','Noto Sans',system-ui,sans-serif;
  background:radial-gradient(1200px 700px at 50% 30%, #0f3b38 0%, #09201e 55%, #061513 100%);color:#eaf4f2}}
.logo{{display:flex;align-items:center;gap:18px}}
.logo img{{width:72px;height:72px}}
.brand{{font-size:40px;font-weight:800;letter-spacing:-.5px}}
.brand em{{font-style:normal;color:#e7b23c}}
.tag{{font-size:20px;letter-spacing:.32em;text-transform:uppercase;color:#7fd8cf;font-weight:700}}
.head{{font-size:84px;font-weight:800;letter-spacing:-2px;text-align:center;line-height:1.02;max-width:1400px}}
.head .g{{background:linear-gradient(90deg,#2fc4ba,#e7b23c);-webkit-background-clip:text;background-clip:text;color:transparent}}
.sub{{font-size:28px;color:#aecbc6;text-align:center;max-width:1100px;line-height:1.4}}
.kick{{font-size:22px;font-weight:700;letter-spacing:.28em;text-transform:uppercase;color:#e7b23c}}
.chip{{display:inline-flex;gap:10px;align-items:center;font-size:18px;color:#bfe0db;border:1px solid #2a4e49;
  border-radius:999px;padding:10px 20px}}
.row{{display:flex;gap:16px;flex-wrap:wrap;justify-content:center}}
.link{{font-size:24px;color:#2fc4ba;font-weight:700;letter-spacing:.02em}}
</style>
"""

def card_intro():
    return CARD_CSS + f"""
    <div class="logo"><img src="{LOGO}"><span class="brand">Saralcredit<em>AI</em></span></div>
    <div class="head">We don't lend.<br><span class="g">We build the bridge.</span></div>
    <div class="tag">A UPI for lending</div>
    """

def card_divider(kick, head):
    return CARD_CSS + f"""
    <div class="kick">{kick}</div>
    <div class="head"><span class="g">{head}</span></div>
    """

def card_outro():
    return CARD_CSS + f"""
    <div class="logo"><img src="{LOGO}"><span class="brand">Saralcredit<em>AI</em></span></div>
    <div class="head">A UPI for<br><span class="g">lending.</span></div>
    <div class="row">
      <span class="chip">Consent-first</span><span class="chip">DPDP-aligned</span>
      <span class="chip">On our own infrastructure</span><span class="chip">Live today</span>
    </div>
    <div class="link">{os.environ.get("PUBLIC_LINK", "your-public-link.example")}</div>
    """

CARDS = {
    "intro": card_intro(),
    "div_owner": card_divider("The business owner", "Build a file banks trust"),
    "div_bank": card_divider("The bank", "Discover. Unlock. Decide."),
    "div_chat": card_divider("New", "Your lending analyst"),
    "outro": card_outro(),
}


def capture_cards(browser):
    ctx = browser.new_context(viewport={"width": VW, "height": VH}, device_scale_factor=1)
    pg = ctx.new_page()
    for name, html in CARDS.items():
        pg.set_content("<!doctype html><html><head><meta charset='utf-8'></head><body>" + html + "</body></html>",
                       wait_until="load")
        pg.wait_for_timeout(700)  # let webfont swap in
        pg.screenshot(path=os.path.join(RAW, f"card_{name}.png"))
        print("  card:", name)
    ctx.close()


def rec_ctx(browser):
    return browser.new_context(viewport={"width": VW, "height": VH}, device_scale_factor=1,
                               record_video_dir=RAW, record_video_size={"width": VW, "height": VH})


def save_webm(ctx, page, name):
    vid = page.video
    ctx.close()
    src = vid.path()
    dst = os.path.join(RAW, name + ".webm")
    if os.path.exists(dst):
        os.remove(dst)
    os.rename(src, dst)
    print("  footage:", name, f"{os.path.getsize(dst)//1024} KB")


def smooth_scroll(page, to, steps=28, pause=28):
    page.evaluate(
        """async ([to, steps, pause]) => {
            const el = document.scrollingElement || document.documentElement;
            const start = el.scrollTop, delta = (to - start) / steps;
            for (let i=0;i<steps;i++){ el.scrollTop = start + delta*(i+1); await new Promise(r=>setTimeout(r,pause)); }
        }""", [to, steps, pause])


def main():
    with sync_playwright() as p:
        br = p.chromium.launch(args=["--force-prefers-reduced-motion=false"])
        capture_cards(br)

        # ---- BRIDGE: role gate (03,04) ----
        ctx = rec_ctx(br); pg = ctx.new_page()
        pg.goto(BASE + "/start/", wait_until="networkidle"); hold(pg, 2)
        smooth_scroll(pg, 300); hold(pg, 2)
        try:
            el = pg.query_selector("a[href*='ui2'], a[href*='market']")
            if el: el.hover()
        except Exception:
            pass
        hold(pg, max(1, act_dur("bridge") - 5))
        save_webm(ctx, pg, "act_bridge")

        # ---- OWNER: chat + business portfolio + my loan file (05-09) ----
        ctx = rec_ctx(br); pg = ctx.new_page()
        pg.add_init_script("localStorage.setItem('munim_skip','1')")
        pg.goto(BASE + "/ui2/", wait_until="networkidle"); hold(pg, 2.5)
        # chat beat
        try:
            box = pg.query_selector("#composerText, textarea, input[type=text]")
            if box:
                box.click(); box.type("How is my business this month?", delay=35); hold(pg, 1)
        except Exception:
            pass
        hold(pg, 2)
        # business portfolio
        pg.click('[data-route="portfolio"]'); hold(pg, 3)
        smooth_scroll(pg, 500); hold(pg, 2); smooth_scroll(pg, 1000); hold(pg, 2)
        # my loan file
        pg.evaluate("(document.scrollingElement||document.documentElement).scrollTop=0")
        pg.click('[data-route="myfile"]'); hold(pg, 3)
        smooth_scroll(pg, 650); hold(pg, 2)
        hold(pg, max(1, act_dur("owner") - 22))
        save_webm(ctx, pg, "act_owner")

        # ---- SEAL: certificate (10,11) ----
        ctx = rec_ctx(br); pg = ctx.new_page()
        pg.add_init_script("localStorage.setItem('munim_skip','1')")
        pg.goto(BASE + "/ui2/", wait_until="networkidle"); hold(pg, 1.5)
        pg.click('[data-route="myfile"]'); hold(pg, 2.5)
        smooth_scroll(pg, 300)
        try:
            btn = pg.query_selector("#mfSeal, .mf-seal-btn, button:has-text('Seal')")
            if btn: btn.scroll_into_view_if_needed(); hold(pg, 1); btn.click(); hold(pg, 3)
        except Exception:
            pass
        hold(pg, max(1, act_dur("seal") - 10))
        save_webm(ctx, pg, "act_seal")

        # ---- BANK: marketplace + unlock (12,13,14) ----
        ctx = rec_ctx(br); pg = ctx.new_page()
        pg.goto(BASE + "/market/", wait_until="networkidle"); hold(pg, 2.5)
        smooth_scroll(pg, 300); hold(pg, 1.5)
        try:
            chip = pg.query_selector("[data-trade='tailoring'], .chip")
            if chip: chip.click(); hold(pg, 1.5)
        except Exception:
            pass
        pg.evaluate("(document.scrollingElement||document.documentElement).scrollTop=0"); hold(pg, 1)
        hold(pg, max(1, act_dur("bank") - 7))
        # trigger unlock -> opens portfolio (used by next act); but keep this act on the grid
        save_webm(ctx, pg, "act_bank")

        # ---- PORTFOLIO: full window (15,16,17,18) ----
        ctx = rec_ctx(br); pg = ctx.new_page()
        pg.goto(BASE + "/market/", wait_until="networkidle"); hold(pg, 1.5)
        un = pg.query_selector("[data-unlock]") or pg.query_selector("[data-open]")
        if un: un.click()
        hold(pg, 3.5)  # portfolio assembles
        rail = pg.query_selector_all(".pf-rail [data-go]")
        for a in rail[:6]:
            try:
                a.click(); hold(pg, 1.8)
            except Exception:
                pass
        # verify signature beat
        try:
            vb = pg.query_selector("#assureSect button, [data-verify]")
            if vb: vb.scroll_into_view_if_needed(); hold(pg, 0.6); vb.click(); hold(pg, 2)
        except Exception:
            pass
        hold(pg, max(1, act_dur("portfolio") - 20))
        save_webm(ctx, pg, "act_portfolio")

        # ---- CHAT: lending analyst (19,20,21) ----
        ctx = rec_ctx(br); pg = ctx.new_page()
        pg.goto(BASE + "/market/", wait_until="networkidle"); hold(pg, 1)
        un = pg.query_selector("[data-unlock]") or pg.query_selector("[data-open]")
        if un: un.click()
        hold(pg, 3)
        pg.click("#chatFab"); hold(pg, 1.5)
        qs = ["Can they repay the new loan?", "What are the risks?", "What does the owner's agent say?"]
        for q in qs:
            try:
                t = pg.query_selector("#cpText"); t.click(); t.fill(q)
                pg.click("#cpForm button[type=submit]"); hold(pg, 3.2)
            except Exception:
                pass
        hold(pg, max(1, act_dur("chat") - 18))
        save_webm(ctx, pg, "act_chat")

        br.close()
    print("capture done")


if __name__ == "__main__":
    main()
