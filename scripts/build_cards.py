#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render the extra motion-graphic cards (bank evaluation + economic impact)
to 1920x1080 PNGs, matching the existing title/closing card styling."""
from pathlib import Path
from playwright.sync_api import sync_playwright

CARDS = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/14_Demo_Recording/cards")
CARDS.mkdir(parents=True, exist_ok=True)
W, H = 1920, 1080

BASE = """
<!doctype html><meta charset=utf-8>
<style>
 *{margin:0;padding:0;box-sizing:border-box;font-family:'Segoe UI',Arial,sans-serif}
 html,body{width:1920px;height:1080px;overflow:hidden}
 body{background:
   radial-gradient(1300px 950px at 100% 100%, rgba(245,181,68,.50), transparent 58%),
   radial-gradient(900px 700px at 0% 0%, rgba(45,196,186,.10), transparent 60%),
   linear-gradient(120deg,#07161b 0%,#0e3b39 58%,#10302f 100%);
   color:#E7F2F0}
 .wrap{width:100%;height:100%;padding:92px 120px;display:flex;flex-direction:column}
 .brand{font-size:40px;font-weight:700;letter-spacing:-1px;
   background:linear-gradient(90deg,#2DC4BA,#7BE0D8 40%,#F5B544);
   -webkit-background-clip:text;background-clip:text;color:transparent}
 h1{font-size:72px;font-weight:700;letter-spacing:-1.5px;margin-top:10px;line-height:1.05}
 h1 .g{color:#F5B544}
 .sub{font-size:34px;color:#A6BDC2;margin-top:18px;max-width:1500px;line-height:1.35}
 .cols{display:flex;gap:56px;margin-top:54px}
 .col{flex:1;background:rgba(16,38,45,.55);border:1px solid #24444D;border-radius:20px;padding:40px 44px}
 .col h2{font-size:27px;letter-spacing:2px;text-transform:uppercase;color:#7BE0D8;margin-bottom:26px}
 .col.gov h2{color:#F5B544}
 .col li{list-style:none;font-size:29px;line-height:1.5;margin:16px 0;padding-left:46px;position:relative;color:#E7F2F0}
 .col li:before{content:'';position:absolute;left:0;top:12px;width:22px;height:22px;border-radius:50%;
   background:rgba(45,196,186,.18);border:2px solid #2DC4BA}
 .col.gov li:before{background:rgba(245,181,68,.18);border-color:#F5B544}
 .stats{display:flex;gap:70px;margin-top:70px;justify-content:center}
 .stat{text-align:center}
 .stat .n{font-size:104px;font-weight:700;letter-spacing:-3px;
   background:linear-gradient(90deg,#2DC4BA,#F5B544);-webkit-background-clip:text;background-clip:text;color:transparent}
 .stat .l{font-size:30px;color:#A6BDC2;margin-top:6px}
 .pills{display:flex;gap:26px;flex-wrap:wrap;margin-top:56px;justify-content:center}
 .pill{font-size:31px;padding:18px 36px;border-radius:999px;border:1px solid #2DC4BA;color:#7BE0D8;background:rgba(45,196,186,.08)}
 .pill.gone{border-color:#FF9A6A;color:#FF9A6A;background:rgba(255,154,106,.07)}
 .pill.gone s{text-decoration:line-through;opacity:.85}
 .flow{font-size:46px;font-weight:600;text-align:center;margin-top:64px;line-height:1.5}
 .flow .g{color:#F5B544}
 .foot{margin-top:auto;font-size:26px;color:#5f7d82;letter-spacing:1px}
 .center{align-items:center;text-align:center}
</style>
<div class="wrap @CLS@">@BODY@</div>
"""

CARDS_HTML = {
 "bankeval": """
  <div class="brand">SaralcreditAI</div>
  <h1>What the bank sees. <span class="g">What the nation gains.</span></h1>
  <div class="cols">
    <div class="col">
      <h2>For the bank</h2>
      <li>Not one number re-entered by hand</li>
      <li>GST and bank statement already reconcile</li>
      <li>Every figure carries its source</li>
      <li>5 safety checks &amp; a scan code</li>
      <li>A decision in minutes, not weeks</li>
    </div>
    <div class="col gov">
      <h2>For the government</h2>
      <li>Informal businesses become formal, visible</li>
      <li>Real uptake data for MUDRA &amp; schemes</li>
      <li>Delivery that can be targeted</li>
      <li>Far less leakage along the way</li>
      <li>A measurable national credit footprint</li>
    </div>
  </div>
 """,
 "impact1": """
  <div class="brand center" style="align-self:center">SaralcreditAI</div>
  <h1 style="text-align:center">When the <span class="g">friction</span> falls</h1>
  <div class="pills">
    <div class="pill gone"><s>33 days per application</s></div>
    <div class="pill gone"><s>Rs 8,000-25,000 agent fee</s></div>
    <div class="pill gone"><s>English-only forms</s></div>
  </div>
  <div class="flow">Schemes matched automatically, in her own language.<br>
    Formal credit flows &mdash; and she can finally<br>
    <span class="g">buy new machines &middot; launch new products &middot; try new designs &middot; reach new markets</span></div>
 """,
 "impact2": """
  <div class="brand center" style="align-self:center">SaralcreditAI</div>
  <h1 style="text-align:center">The <span class="g">multiplier</span></h1>
  <div class="stats">
    <div class="stat"><div class="n">63M</div><div class="l">small businesses</div></div>
    <div class="stat"><div class="n">30%</div><div class="l">of India&rsquo;s GDP</div></div>
    <div class="stat"><div class="n">110M</div><div class="l">jobs</div></div>
  </div>
  <div class="flow">Every loan that clears funds a hire, a machine, a new line &mdash;<br>
    and pulls one more business into the <span class="g">formal economy</span><br>
    the government can see, support, and grow.</div>
 """,
}

def main():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        pg = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=1).new_page()
        for name, body in CARDS_HTML.items():
            cls = "center" if name != "bankeval" else ""
            pg.set_content(BASE.replace("@BODY@", body).replace("@CLS@", cls))
            pg.wait_for_timeout(350)
            out = CARDS / f"{name}.png"
            pg.screenshot(path=str(out))
            print("card ->", out, out.exists())
        b.close()

if __name__ == "__main__":
    main()
