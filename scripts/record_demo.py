#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""record_demo.py -- drive the LIVE SaralcreditAI app and record the demo tour.

Produces one continuous 1920x1080 webm of the real app (dark theme), plus a
timing log of scene boundaries so the editor can cut and place narration.
Nothing is faked: chat answers, OCR and books all come from the live models.
"""
import sys, json, time, math
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/14_Demo_Recording")
CLIPS = OUT / "clips"; CLIPS.mkdir(parents=True, exist_ok=True)
VID = OUT / "video"; VID.mkdir(parents=True, exist_ok=True)
REPO = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION")
UI = "http://127.0.0.1:8088/ui/"
MID = "demo-kavitha-2026"
W, H = 1920, 1080

CURSOR_JS = """
if(!document.getElementById('democur')){
  var c=document.createElement('div');c.id='democur';
  c.style.cssText='position:fixed;z-index:2147483647;width:22px;height:22px;left:960px;top:540px;'+
    'pointer-events:none;transition:left .018s linear,top .018s linear;'+
    'background:radial-gradient(circle at 35% 35%,#fff,#2dc4ba 60%,#0b6b66);border-radius:50%;'+
    'box-shadow:0 2px 10px rgba(0,0,0,.5),0 0 0 3px rgba(45,196,186,.35)';
  document.body.appendChild(c);
  window.__cur=function(x,y){var e=document.getElementById('democur');if(e){e.style.left=x+'px';e.style.top=y+'px';}};
}
"""

log = []  # scene boundaries: {scene, label, t}
T0 = None
def mark(scene, label):
    log.append({"scene": scene, "label": label, "t": round(time.time()-T0, 2)})
    print(f"  [{log[-1]['t']:6.1f}s] {scene}: {label}")

def make_bill_image(ctx):
    """Render a supplier bill to PNG for the OCR scene (real file the app reads)."""
    html = """<!doctype html><meta charset=utf-8><body style="margin:0;background:#fff;font-family:Arial;width:720px">
    <div style="padding:34px;color:#111">
      <div style="font-size:12px;color:#b45309;border:1px solid #f59e0b;background:#fff7ed;padding:5px 9px;border-radius:6px;display:inline-block">DEMO / SAMPLE</div>
      <h1 style="margin:14px 0 2px;color:#0f5f61">Mysore Silk Emporium</h1>
      <div style="color:#555;font-size:13px">GSTIN 29CCCCC2222C1Z5 · Mysuru, Karnataka</div>
      <hr style="margin:16px 0;border:none;border-top:2px solid #0f5f61">
      <table style="font-size:15px;width:100%"><tr><td><b>Tax Invoice</b></td><td style="text-align:right">No: MYS/2611/042</td></tr>
      <tr><td>Date: 18-11-2026</td><td style="text-align:right">To: Kavitha Garments Pvt Ltd</td></tr></table>
      <table style="width:100%;border-collapse:collapse;margin-top:18px;font-size:14px">
        <tr style="background:#eef6f5"><th style="border:1px solid #ccc;padding:8px;text-align:left">Item</th><th style="border:1px solid #ccc;padding:8px">HSN</th><th style="border:1px solid #ccc;padding:8px">Qty (m)</th><th style="border:1px solid #ccc;padding:8px">Rate</th><th style="border:1px solid #ccc;padding:8px">Amount</th></tr>
        <tr><td style="border:1px solid #ccc;padding:8px">Cotton fabric (shirting)</td><td style="border:1px solid #ccc;padding:8px;text-align:center">5208</td><td style="border:1px solid #ccc;padding:8px;text-align:center">160</td><td style="border:1px solid #ccc;padding:8px;text-align:right">180</td><td style="border:1px solid #ccc;padding:8px;text-align:right">28,800</td></tr>
      </table>
      <table style="width:100%;margin-top:14px;font-size:15px"><tr><td style="text-align:right">Taxable value</td><td style="text-align:right;width:140px">Rs 28,800</td></tr>
      <tr><td style="text-align:right">CGST 2.5% + SGST 2.5%</td><td style="text-align:right">Rs 1,440</td></tr>
      <tr><td style="text-align:right"><b>Invoice total</b></td><td style="text-align:right"><b>Rs 30,240</b></td></tr></table>
    </div></body>"""
    pg = ctx.new_page()
    pg.set_viewport_size({"width": 720, "height": 560})
    pg.set_content(html)
    pg.wait_for_timeout(300)
    img = REPO / "02_Procurement_and_Purchases" / "supplier_bill_sample.png"
    pg.screenshot(path=str(img))
    pg.close()
    print("bill image ->", img)
    return img

def run():
    global T0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": W, "height": H},
                                  record_video_dir=str(VID), record_video_size={"width": W, "height": H},
                                  device_scale_factor=1)
        ctx.add_init_script(CURSOR_JS)
        bill = make_bill_image(ctx)
        import glob as _glob
        _inv = sorted(_glob.glob(str(REPO/"03_Sales_and_Invoices"/"IMG_tax_invoice_*.png")))
        INVOICE_IMG = Path(_inv[0]) if _inv else None

        page = ctx.new_page()
        page.goto(UI)
        page.evaluate("""(id)=>{localStorage.setItem('munim_id',id);localStorage.setItem('munim_theme','dark');
            localStorage.setItem('munim_lang','en');localStorage.setItem('munim_skip','1');
            localStorage.setItem('munim_review','0');}""", MID)
        page.reload()
        page.wait_for_timeout(2500)
        page.evaluate(CURSOR_JS)
        T0 = time.time()

        def cur_to(sel, settle=600):
            try:
                el = page.query_selector(sel)
                if not el: return None
                b = el.bounding_box()
                if not b: return None
                x, y = b["x"]+b["width"]/2, b["y"]+b["height"]/2
                # animate the visible cursor
                cx, cy = page.evaluate("()=>{var e=document.getElementById('democur');return e?[parseFloat(e.style.left),parseFloat(e.style.top)]:[960,540]}")
                for i in range(1, 16):
                    page.evaluate("([x,y])=>window.__cur&&window.__cur(x,y)", [cx+(x-cx)*i/15, cy+(y-cy)*i/15])
                    page.wait_for_timeout(16)
                page.wait_for_timeout(settle)
                return el
            except Exception as e:
                print("cur_to fail", sel, e); return None

        def click(sel, settle=700):
            el = cur_to(sel, 350)
            if el:
                try: el.click(timeout=4000)
                except Exception as e: print("click fail", sel, e)
            page.wait_for_timeout(settle)
            return el

        def hold(ms): page.wait_for_timeout(ms)

        def them_count():
            return len(page.query_selector_all(".msg.them .bubble"))

        def wait_reply(timeout=45000, baseline=0):
            """Wait until a NEW assistant reply (after `baseline`) has fully landed:
            no .live dots, real text, stable across two polls."""
            end = time.time()+timeout/1000
            last = ""; stable = 0
            while time.time() < end:
                try:
                    bubbles = page.query_selector_all(".msg.them .bubble")
                    if len(bubbles) > baseline:
                        b = bubbles[-1]
                        has_live = b.query_selector(".live") is not None
                        txt = (b.inner_text() or "").strip()
                        if not has_live and len(txt) > 25:
                            if txt == last:
                                stable += 1
                                if stable >= 2:
                                    return txt
                            else:
                                stable = 0; last = txt
                except Exception: pass
                page.wait_for_timeout(600)
            return last

        def type_msg(text, lang=None):
            if lang: click(f'button[data-l="{lang}"]', 500)
            base = them_count()
            cur_to("#msg", 200)
            page.fill("#msg", text)
            page.wait_for_timeout(400)
            click("#send", 300)
            return base

        def scrollfeed():
            page.evaluate("()=>{var f=document.getElementById('feed');if(f)f.scrollTop=f.scrollHeight;}")

        # ---------------- S2: identity + language switching + theme ----------------
        mark("S2", "Business identity + languages")
        hold(1800)
        for l in ("kn", "hi", "en"):          # show the UI translate across all 3 languages
            click(f'button[data-l="{l}"]', 900)
        click("#themeBtn", 900)               # theme toggle...
        click("#themeBtn", 900)               # ...and back to dark
        hold(1200)

        # ---------------- S3: books panel ----------------
        mark("S3", "Books, read automatically")
        click('button[data-p="books"]', 600)
        hold(3000)

        # ---------------- S4: OCR real document images ----------------
        mark("S4", "Photograph a bill -> OCR")
        for img in (bill, INVOICE_IMG):
            if not img: continue
            base = them_count()
            cur_to("#attach", 500)
            try: page.set_input_files("#file", str(img))
            except Exception as e: print("file set fail", e)
            hold(1000)
            wait_reply(60000, baseline=base)   # EasyOCR over Tailscale SSH ~13s each
            scrollfeed(); hold(2500)

        def turn(text, lang=None, settle=3200):
            base = type_msg(text, lang=lang)
            wait_reply(55000, baseline=base); hold(settle); scrollfeed(); hold(1800)

        # ---------------- S5: conversation (part 1) — Kannada eligibility + Hindi receivables ----------------
        mark("S5", "Ask in your language, cited")
        turn("ಮುದ್ರಾ ಸಾಲಕ್ಕೆ ನಾನು ಅರ್ಹಳೇ? ನನ್ನ ಪುಸ್ತಕಗಳ ಪ್ರಕಾರ ಹೇಳಿ.", lang="kn")     # Kannada
        turn("मुझे अभी कौन-कौन कितना पैसा देना बाकी है, और कुल कितना?", lang="hi")          # Hindi: who owes me money

        # ---------------- S6: conversation (part 2) — English schemes (cited) + Hindi GST ----------------
        mark("S6", "Schemes & GST, reconciled")
        turn("Which government schemes am I eligible for, and on what official clause?", lang="en")  # English
        turn("इस महीने मुझे कितना जीएसटी भरना है?", lang="hi")                               # Hindi: GST this month

        # ---------------- S6B: conversation (part 3) — English bank-PDF ask + Kannada loan readiness ----------------
        mark("S6B", "Ask for your bank file")
        turn("Please prepare a bank-ready file I can submit to a bank for a loan.", lang="en")  # English
        turn("ಎರಡು ಹೊಸ ಯಂತ್ರ ಕೊಳ್ಳಲು ಟರ್ಮ್ ಸಾಲ ತೆಗೆದುಕೊಳ್ಳಲು ನಾನು ಸಿದ್ಧಳೇ?", lang="kn")  # Kannada: term loan?

        # ---------------- S7: Close the month (Virtual CA) run ----------------
        mark("S7", "Close the month — Virtual CA")
        click('button[data-route="close"]', 1500); hold(1500)
        for sel in ['#clRun', '#closeRoot button.primary', '.workspace button.primary']:
            if page.query_selector(sel): click(sel, 1200); break
        hold(5000)      # real close: prepare -> audit -> verify -> snapshot
        page.evaluate("()=>{var w=document.querySelector('#v-close .workspace');if(w)w.scrollTop=360;}")
        hold(3000)

        # ---------------- S8: OTP gate -> approve -> file -> SIMULATED receipt ----------------
        mark("S8", "Owner approves with a one-time code")
        if page.query_selector("#clGetCode"):
            click("#clGetCode", 1800)                      # /sim/code -> shows code
            code = ""
            el = page.query_selector("#theCode")
            if el: code = (el.inner_text() or "").strip()
            if code and page.query_selector("#clCode"):
                cur_to("#clCode", 200); page.fill("#clCode", code); hold(800)
                click("#clApprove", 2500)                  # /sim/approve
                if page.query_selector("#clFile"):
                    click("#clFile", 2500)                 # /sim/file -> SIMULATED receipt
        hold(2500)
        page.evaluate("()=>{var w=document.querySelector('#v-close .workspace');if(w)w.scrollTop=w.scrollHeight;}")
        hold(2500)

        # ---------------- S9: Insights ----------------
        mark("S9", "Insights")
        click('button[data-route="insights"]', 1800); hold(3200)
        page.evaluate("()=>{var w=document.querySelector('#v-ins .workspace');if(w)w.scrollTop=420;}")
        hold(2800)

        # ---------------- S10: Intelligence (quant) ----------------
        mark("S10", "Intelligence: the maths")
        click('button[data-route="intel"]', 2200); hold(3800)
        page.evaluate("()=>{var w=document.querySelector('#v-intel .workspace');if(w)w.scrollTop=520;}")
        hold(3200)

        # ---------------- S11: scheme fit + readiness + consent + compliance ----------------
        mark("S11", "Scheme fit & readiness")
        click('button[data-route="chat"]', 400)
        click('button[data-p="ready"]', 800)
        if page.query_selector("#fitBtn"): click("#fitBtn", 2000)
        hold(3200)
        # close the fit dialog if it opened, so later panes are clickable
        for sel in ['#fitDlg .close', '#fitDlg button', '.scrim.on .close']:
            if page.query_selector(sel):
                try: page.query_selector(sel).click(timeout=1500)
                except Exception: pass
                break
        page.keyboard.press("Escape"); hold(800)

        # ---------------- S12: plan + trace + memory (trust & transparency) ----------------
        mark("S12", "Plan, trace & memory")
        click('button[data-p="plan"]', 1600); hold(2600)       # goal / plan tracker
        click('button[data-p="trace"]', 1600); hold(3000)      # agent trace (every step)

        # ---------------- S13: documents, bank file, loan application, DPR ----------------
        mark("S13", "Documents, bank file, loan pack")
        click('button[data-p="files"]', 1200); hold(2600)      # my documents + actions
        if page.query_selector("#appBtn"):                     # loan application dialog
            click("#appBtn", 1800)
            page.keyboard.press("Escape"); hold(700)
        if page.query_selector("#dprBtn"):                     # project report (DPR) dialog
            click("#dprBtn", 1800)
            page.keyboard.press("Escape"); hold(700)
        hold(1500)

        mark("END", "tour complete")
        hold(1500)

        page.close()
        vid_path = page.video.path() if page.video else None
        ctx.close(); browser.close()

    # move/rename the produced webm
    webm = None
    if vid_path and Path(vid_path).exists():
        webm = Path(vid_path)
    else:
        vids = sorted(VID.glob("*.webm"))
        webm = vids[-1] if vids else None
    final = VID / "app_tour.webm"
    if webm and webm.exists():
        if webm.resolve() != final.resolve():
            webm.replace(final)
    (OUT / "scene_timings.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\nwebm ->", final if final.exists() else "(none)")
    print("timings ->", OUT / "scene_timings.json")
    print("total scenes:", len(log))

if __name__ == "__main__":
    run()
