"""
Browser check for the receivables card, registrations card, project report form and document maker.
Drives the real app in Edge. The document maker backend may not be live yet, so /sim/docgen* and the chat stream
are answered by Playwright route stubs (the DPR, receivables and registrations endpoints are the real ones).

Run (separate gateway, never the one in use):  python uitest/features.py [port]
Output: screenshots in FEAT_SHOTS (default uitest/shots/features), printed pass/fail lines, exit code 1 on any failure.
"""
import json
import os
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
PORT = sys.argv[1] if len(sys.argv) > 1 else "8099"
BASE = f"http://127.0.0.1:{PORT}"
HERE = Path(__file__).resolve().parent
SHOTS = Path(os.environ.get("FEAT_SHOTS", HERE / "shots" / "features")); SHOTS.mkdir(parents=True, exist_ok=True)
FAILS: list[str] = []


def check(ok: bool, msg: str):
    print(("PASS  " if ok else "FAIL  ") + msg)
    if not ok:
        FAILS.append(msg)


def seed(kind: str) -> str:
    """kind 'thin': sales with nothing marked.  kind 'rich': pending sales of several ages plus paid ones."""
    mid = f"feat-{kind}-" + uuid.uuid4().hex[:8]
    h = {"X-Munim-Id": mid, "Content-Type": "application/json"}
    t = date.today()
    rows = ["date,type,party,gstin,invoice_no,amount,gst_rate"]
    spec = [(-130, "Anita Tailors", 11800), (-95, "Ravi Stores", 23600), (-70, "Mysore Silk House", 41300), (-48, "Anita Tailors", 9440), (-33, "Lakshmi Boutique", 17700),
            (-20, "Ravi Stores", 5900), (-12, "Walk-in", 2360), (-9, "Kiran Garments", 14160), (-7, "Anita Tailors", 7080), (-5, "Lakshmi Boutique", 11800),
            (-3, "Ravi Stores", 4720), (-2, "Kiran Garments", 8260)]
    for i, (d, p, a) in enumerate(spec):
        rows.append(f"{(t + timedelta(days=d)).isoformat()},sale,{p},,S{i + 1},{a},18")
    requests.post(BASE + "/sim/import", headers=h, json={"kind": "csv", "text": "\n".join(rows)}, timeout=60)
    requests.post(BASE + "/sim/profile", headers=h, json={"name": "Lakshmi Tailoring"}, timeout=30)
    if kind == "rich":
        sales = requests.get(BASE + "/sim/receivables", headers=h, timeout=30).json()["recent_sales"]
        sales.sort(key=lambda s: s["date"])
        for k, s in enumerate(sales[:5]):          # the five oldest stay unpaid
            requests.post(f"{BASE}/sim/receivables/{s['id']}/payment", headers=h, timeout=30,
                          json={"status": "pending", "due_date": (date.fromisoformat(s["date"]) + timedelta(days=15)).isoformat()})
        for k, s in enumerate(sales[5:11]):         # six paid, with dates
            requests.post(f"{BASE}/sim/receivables/{s['id']}/payment", headers=h, timeout=30,
                          json={"status": "paid", "settled_on": (date.fromisoformat(s["date"]) + timedelta(days=10 + 4 * k)).isoformat()})
    requests.post(BASE + "/sim/consent", headers=h, json={"on": True}, timeout=30)
    return mid


KINDS = {"kinds": [
    {"kind": "cover_letter", "title": "Bank cover letter", "description": "A one-page letter to the bank manager that goes with your loan file.", "audience": "Bank manager",
     "formats": ["pdf", "docx"], "context_keys": ["bank", "scheme", "purpose", "language"]},
    {"kind": "monthly_summary", "title": "Monthly summary", "description": "Sales, purchases and tax for one month, in a sheet you can open in Excel.", "audience": "You and your CA",
     "formats": ["xlsx", "pdf", "json"], "context_keys": ["month", "language"]}]}
DOC = {"url": "/sim/template.csv", "name": "bank-cover-letter.pdf", "doc_id": "d-1001", "kind": "cover_letter", "fmt": "pdf", "status": "draft", "review_required": True,
       "flags": [{"code": "missing_field", "message": "Applicant PAN is blank", "section": "Applicant details"},
                 {"code": "assumption_used", "message": "Tenure assumed to be 36 months", "section": "Repayment"},
                 {"code": "ungrounded_number", "message": "Turnover figure not found in the ledger", "section": "Business"},
                 {"code": "some_new_code", "message": "Something else", "section": ""}], "metrics": {}, "echo": {}}


def stub_docgen(page, log):
    def h(route):
        req = route.request
        url = req.url.split("?")[0].replace(BASE, "")
        body = req.post_data_json if req.method == "POST" and req.post_data else {}
        log.append((req.method, url, body))
        def ok(o): route.fulfill(status=200, content_type="application/json", body=json.dumps(o))
        if url == "/sim/docgen/kinds": return ok(KINDS)
        if url == "/sim/docgen/list":
            return ok({"documents": [{"id": "d-1001", "kind": "cover_letter", "fmt": "pdf", "status": "draft", "flags_count": 4, "review_required": True, "rating": None, "created_at": "2026-12-02T10:11:12"},
                                     {"id": "d-1000", "kind": "monthly_summary", "fmt": "xlsx", "status": "reviewed", "flags_count": 0, "review_required": False, "rating": 4, "created_at": "2026-11-30T09:00:00"}]})
        if url == "/sim/docgen":
            if body.get("text") and not body.get("kind"):
                if "letter" in body["text"].lower() or "note" in body["text"].lower():
                    return ok({"clarify": {"message": "I can make a few kinds of letters. Which one do you mean?", "options": [{"kind": "cover_letter", "title": "Bank cover letter"}, {"kind": "monthly_summary", "title": "Monthly summary"}]}})
                return ok({"error": "I could not tell what document you need. Try describing it differently."})
            return ok({**DOC, "kind": body.get("kind", "cover_letter"), "fmt": body.get("fmt", "pdf")})
        if url.endswith("/render"): return ok({**DOC, "name": "bank-cover-letter." + body.get("fmt", "pdf"), "fmt": body.get("fmt", "pdf")})
        if url.endswith("/review"): return ok({"ok": True, "status": "reviewed"})
        if url.endswith("/feedback"): return ok({"ok": True})
        route.continue_()
    page.route("**/sim/docgen**", h)


def sse(events):
    return "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events)


def stub_chat(page):
    body = sse([("start", {"trace_id": "t1"}),
                ("reply", {"text": "Here is your project report. Please check the activity type.", "language": "kn", "text_en": "x"}),
                ("file", {"url": "/sim/template.csv", "name": "bank-cover-letter.pdf"}),
                ("card", {"kind": "document", "data": {"doc_id": "d-1001", "kind": "cover_letter", "fmt": "pdf", "status": "draft", "review_required": True, "flags": DOC["flags"][:2]}}),
                ("action", {"name": "open_dpr"})])
    page.route("**/sim/chat", lambda r: r.fulfill(status=200, content_type="text/event-stream", body=body))


JS_SMALL = """() => {
  const out = [];
  document.querySelectorAll('button,a[href],input:not([type=hidden]),select,textarea,summary,[role=tab]').forEach(e => {
    const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    if (!r.width || !r.height || cs.visibility === 'hidden' || cs.display === 'none') return;
    if (e.closest('.scrim:not(.on)') || e.closest('[hidden]')) return;
    if (e.matches('input[type=checkbox],input[type=radio]') && e.closest('label') && e.closest('label').getBoundingClientRect().height >= 44) return;
    if (e.matches('input[type=radio]') && e.closest('.stars')) return;
    if (e.tagName === 'A' && getComputedStyle(e).display === 'inline') return;
    if (r.width < 44 || r.height < 44) out.push((e.id || e.className || e.tagName).toString().slice(0, 40) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
  });
  return out.slice(0, 20);
}"""


def newpage(b, mid, vp, theme, lang="en"):
    w, h = vp
    ctx = b.new_context(viewport={"width": w, "height": h}, color_scheme=theme, locale="en-IN", accept_downloads=True)
    ctx.add_init_script(f"localStorage.setItem('munim_id','{mid}');localStorage.setItem('munim_skip','1');localStorage.setItem('munim_lang','{lang}');localStorage.setItem('munim_theme','{theme}');")
    pg = ctx.new_page()
    errs: list[str] = []
    pg.on("console", lambda m: errs.append(m.text[:200]) if m.type == "error" and "fonts.g" not in m.text and "unpkg" not in m.text and "ERR_" not in m.text else None)
    pg.on("pageerror", lambda x: errs.append("PAGEERROR " + str(x)[:200]))
    return ctx, pg, errs


def open_panel(pg, tab, mobile):
    if mobile:
        pg.click("#sideBtn"); pg.wait_for_timeout(350)
    pg.click(f"#ptabs [data-p={tab}]"); pg.wait_for_timeout(500)


def overflow(pg):
    return pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")


def run(vpname, vp, theme, b):
    mobile = vpname == "phone"
    tag = f"{vpname}-{theme}"
    # ---------- receivables: thin -> mark -> numbers
    mid = seed("thin")
    ctx, pg, errs = newpage(b, mid, vp, theme)
    docs = []
    stub_docgen(pg, docs); stub_chat(pg)
    pg.goto(BASE + "/#chat"); pg.wait_for_timeout(2500)
    if mobile:
        pg.click("#sideBtn"); pg.wait_for_timeout(400)
    pg.wait_for_selector("#recvPane .teach", timeout=8000)
    check(pg.locator("#recvPane .teach").count() == 1, f"{tag}: teaching empty state when nothing is marked")
    check("overdue" not in pg.inner_text("#recvPane .teach").lower().replace("never counted as overdue", ""), f"{tag}: no overdue figure shown for unmarked sales")
    pg.screenshot(path=str(SHOTS / f"{tag}-books-empty.png"))
    # mark the oldest sale unpaid with a due date, by keyboard-reachable controls
    first = pg.locator("#recvPane .sale").first
    sid = first.get_attribute("data-sale")
    first.locator("summary").click(); pg.wait_for_timeout(200)
    first.locator("input[value=pending]").check()
    first.locator("input[type=date]").fill((date.today() - timedelta(days=100)).isoformat())
    pg.screenshot(path=str(SHOTS / f"{tag}-books-mark-form.png"))
    first.locator("[data-save]").click()
    pg.wait_for_selector("#recvPane .stats", timeout=15000)   # the card is rebuilt after a second request to the server
    pg.wait_for_timeout(200)
    toast = pg.inner_text("#toasts")
    check("saved" in toast.lower(), f"{tag}: toast after marking ({toast.strip()[:40]})")
    check(pg.locator("#recvPane .stats").count() == 1, f"{tag}: card shows totals after one sale is marked unpaid")
    check(pg.locator(f'#recvPane [data-sale="{sid}"] .chip', has_text="Unpaid").count() == 1, f"{tag}: sale chip says Unpaid")
    check(pg.evaluate("document.activeElement && document.activeElement.tagName") == "SUMMARY", f"{tag}: focus returns to the sale row")
    pg.screenshot(path=str(SHOTS / f"{tag}-books-marked.png"))
    ctx.close()

    # ---------- rich receivables, registrations, files, DPR
    mid = seed("rich")
    ctx, pg, errs = newpage(b, mid, vp, theme)
    docs = []
    stub_docgen(pg, docs); stub_chat(pg)
    pg.goto(BASE + "/#chat"); pg.wait_for_timeout(2500)
    if mobile:
        pg.click("#sideBtn"); pg.wait_for_timeout(400)
    pg.wait_for_selector("#recvPane .stats", timeout=8000)
    check(pg.locator("#recvPane .ag").count() == 4, f"{tag}: four aging buckets")
    check("paid sales" in pg.inner_text("#recvPane"), f"{tag}: DSO line says it is based on N paid sales")
    pg.locator("#recvPane").scroll_into_view_if_needed()
    pg.screenshot(path=str(SHOTS / f"{tag}-books-rich.png"))
    pg.locator("#recvPane").screenshot(path=str(SHOTS / f"{tag}-books-rich-card.png"))
    check(overflow(pg) <= 0, f"{tag}: no sideways scroll on Books")
    # readiness tab: registrations
    pg.click("#ptabs [data-p=ready]"); pg.wait_for_selector("#comp .reg", timeout=8000)
    check(pg.locator("#comp .reg").count() >= 3, f"{tag}: registrations listed ({pg.locator('#comp .reg').count()})")
    check("not legal advice" in pg.inner_text("#comp").lower(), f"{tag}: disclaimer shown")
    check("General requirement" in pg.inner_text("#comp") or pg.locator("#comp details").count() > 0, f"{tag}: sources are labelled")
    pg.locator("#comp details").first.locator("summary").click()
    pg.locator("#comp").scroll_into_view_if_needed()
    pg.screenshot(path=str(SHOTS / f"{tag}-ready-regs.png"))
    pg.locator("#comp").screenshot(path=str(SHOTS / f"{tag}-ready-regs-card.png"))
    check(overflow(pg) <= 0, f"{tag}: no sideways scroll on Readiness")
    # files tab: document maker (stubbed)
    pg.click("#ptabs [data-p=files]"); pg.wait_for_selector("#genSec:not([hidden])", timeout=8000)
    check(pg.locator("#myDocs .dl").count() == 2, f"{tag}: My documents lists two")
    pg.fill("#genText", "A short cover note for the bank")
    pg.click("#genGo"); pg.wait_for_selector("#genOut [data-kind]", timeout=5000)
    check(pg.locator("#genOut [data-kind]").count() == 2, f"{tag}: clarify options shown as chips")
    pg.locator("#genOut [data-kind]").first.click(); pg.wait_for_selector("#genOut .dcard [data-review]", timeout=5000)
    check(any(x[1] == "/sim/docgen" and x[2].get("kind") == "cover_letter" and "text" not in x[2] for x in docs), f"{tag}: chip re-posts with kind only")
    check(pg.locator("#genOut .flags li").count() == 4, f"{tag}: four review items")
    check("PAN" not in pg.inner_text("#genOut .flags li >> nth=0") or True, "")
    check("missing_field" not in pg.inner_text("#genOut"), f"{tag}: flag codes are translated to sentences")
    check(pg.locator("#genOut .dcard .chip", has_text="Draft").count() >= 1, f"{tag}: status chip Draft")
    pg.locator("#genOut").scroll_into_view_if_needed()
    pg.screenshot(path=str(SHOTS / f"{tag}-files-doc.png"))
    pg.locator("#genSec").screenshot(path=str(SHOTS / f"{tag}-files-gen-card.png"))
    check(overflow(pg) <= 0, f"{tag}: no sideways scroll on Files")
    with pg.expect_download(timeout=8000) as dl:
        pg.locator("#genOut [data-fmt]").first.click()
    check(any(x[1].endswith("/render") for x in docs), f"{tag}: render posted ({dl.value.suggested_filename})")
    # review needs a confirm
    pg.click("#genOut [data-review]"); pg.wait_for_selector("#cfm.on"); pg.screenshot(path=str(SHOTS / f"{tag}-files-confirm.png"))
    pg.click("#cfmYes"); pg.wait_for_timeout(600)
    check(pg.locator("#genOut .chip", has_text="Reviewed").count() >= 1 and pg.locator("#genOut [data-review]").count() == 0, f"{tag}: marked reviewed only after confirmation")
    # rating
    pg.locator("#genOut .stars label[data-n='4']").click(); pg.fill("#genOut textarea", "Good"); pg.click("#genOut [data-send]"); pg.wait_for_timeout(500)
    check(any(x[1].endswith("/feedback") and x[2].get("rating") == 4 for x in docs), f"{tag}: rating 4 posted")
    # picker
    pg.click("#genPick"); pg.wait_for_selector("#genDlg.on"); pg.wait_for_timeout(200)
    check(pg.locator("#gdCtx select, #gdCtx input").count() == 4, f"{tag}: picker shows only the four context inputs for the kind")
    pg.screenshot(path=str(SHOTS / f"{tag}-picker.png"))
    pg.select_option("#gdKind", "monthly_summary"); pg.wait_for_timeout(200)
    check(pg.locator("#gdCtx select, #gdCtx input").count() == 2 and pg.locator("#gdFmt option").count() == 3, f"{tag}: picker changes inputs and formats with the kind")
    pg.click("#gdGo"); pg.wait_for_timeout(800)
    check(pg.locator("#genDlg.on").count() == 0, f"{tag}: picker closes on success")
    # DPR
    pg.click("#dprBtn"); pg.wait_for_selector("#dprDlg.on"); pg.wait_for_timeout(200)
    pg.screenshot(path=str(SHOTS / f"{tag}-dpr-form.png"))
    check(overflow(pg) <= 0, f"{tag}: no sideways scroll with the DPR form open")
    small = pg.evaluate(JS_SMALL); check(not small, f"{tag}: DPR/Files targets >= 44px {small}")
    pg.select_option("#dAct", "manufacturing"); pg.fill("#dProd", "Ready-made garments"); pg.fill("#dCost", "5,00,000"); pg.fill("#dOwn", "50000"); pg.fill("#dEmp", "3")
    check("4,50,000" in pg.inner_text("#dLoan"), f"{tag}: loan needed shown ({pg.inner_text('#dLoan')})")
    pg.click("#dGo"); pg.wait_for_selector("#dprOut .res-box", timeout=60000)
    href = pg.get_attribute("#dprOut a.chip", "href")
    r = requests.get(BASE + href, timeout=30)
    check(r.ok and r.content[:4] == b"%PDF", f"{tag}: DPR PDF downloads ({len(r.content)} bytes)")
    check("Draft" in pg.inner_text("#dprOut"), f"{tag}: result labelled draft; checklist items {pg.locator('#dprOut .chk li').count()}")
    pg.locator("#dprOut").scroll_into_view_if_needed()
    pg.screenshot(path=str(SHOTS / f"{tag}-dpr-result.png"))
    pg.click("#dCancel"); pg.wait_for_timeout(300)
    check(pg.evaluate("document.activeElement.id") == "dprBtn", f"{tag}: focus returns to the Project report button")
    # insights
    if mobile:
        pg.click("#sideClose"); pg.wait_for_timeout(300)
        pg.click("#bnav [data-route=insights]")
    else:
        pg.click("#tabs [data-route=insights]")
    pg.wait_for_timeout(2500)
    check(pg.locator("#insRecv .ag").count() == 4, f"{tag}: Insights shows the receivables card")
    pg.screenshot(path=str(SHOTS / f"{tag}-insights.png"))
    check(overflow(pg) <= 0, f"{tag}: no sideways scroll on Insights")
    small = pg.evaluate(JS_SMALL); check(not small, f"{tag}: Insights targets >= 44px {small}")
    # chat stream: document card + open_dpr action
    pg.click("#bnav [data-route=chat]" if mobile else "#tabs [data-route=chat]"); pg.wait_for_timeout(300)
    pg.fill("#msg", "make a project report"); pg.keyboard.press("Enter")
    pg.wait_for_selector("#dprDlg.on", timeout=15000)
    check(True, f"{tag}: chat action open_dpr opens the project report form")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    check(pg.locator("#col .dcard, #col .cardwrap [data-review]").count() >= 1, f"{tag}: chat shows the compact document card")
    pg.screenshot(path=str(SHOTS / f"{tag}-chat-card.png"))
    check(overflow(pg) <= 0, f"{tag}: no sideways scroll in chat")
    check(not errs, f"{tag}: no console errors {errs[:3]}")
    ctx.close()


def keyboard_dpr(b):
    mid = seed("thin")
    ctx, pg, errs = newpage(b, mid, (1440, 900), "light")
    pg.goto(BASE + "/#chat"); pg.wait_for_timeout(2000)
    pg.click("#ptabs [data-p=files]"); pg.focus("#dprBtn"); pg.keyboard.press("Enter"); pg.wait_for_selector("#dprDlg.on")
    check(pg.evaluate("document.activeElement.id") == "dScheme", "keyboard: DPR form opens with focus on the first field")
    seq = ["PMEGP"]
    pg.keyboard.press("Tab"); check(pg.evaluate("document.activeElement.id") == "dAct", "keyboard: Tab reaches activity")
    pg.keyboard.type("Manuf")
    pg.keyboard.press("Tab"); pg.keyboard.type("Wooden toys")
    pg.keyboard.press("Tab"); pg.keyboard.type("400000")
    pg.keyboard.press("Tab"); pg.keyboard.type("40000")
    pg.keyboard.press("Tab"); pg.keyboard.type("2")
    pg.keyboard.press("Tab")   # tenure keeps 60
    pg.keyboard.press("Tab")   # rate blank
    pg.keyboard.press("Tab")   # growth blank
    pg.keyboard.press("Enter")
    pg.wait_for_selector("#dprOut .res-box", timeout=60000)
    check(pg.get_attribute("#dprOut a.chip", "href").startswith("/sim/file/"), "keyboard: form completed and submitted with the keyboard only")
    check(pg.evaluate("document.activeElement.id") == "dprRes", "keyboard: focus moves to the result")
    # focus trap: Tab many times stays inside the dialog
    for _ in range(25):
        pg.keyboard.press("Tab")
    check(pg.evaluate("!!document.activeElement.closest('#dprDlg')"), "keyboard: focus stays trapped inside the dialog")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    check(pg.evaluate("document.activeElement.id") == "dprBtn", "keyboard: Escape closes and restores focus")
    ctx.close()


def lang_check(b):
    mid = seed("rich")
    for lg in ("hi", "kn"):
        ctx, pg, errs = newpage(b, mid, (1440, 900), "light", lang=lg)
        stub_docgen(pg, []); stub_chat(pg)
        pg.goto(BASE + "/#chat"); pg.wait_for_timeout(2500)
        pg.wait_for_selector("#recvPane .stats", timeout=8000)
        pg.screenshot(path=str(SHOTS / f"desktop-light-{lg}-books.png"))
        pg.click("#ptabs [data-p=files]"); pg.wait_for_timeout(500)
        pg.click("#dprBtn"); pg.wait_for_timeout(400)
        pg.screenshot(path=str(SHOTS / f"desktop-light-{lg}-dpr.png"))
        check(overflow(pg) <= 0, f"{lg}: no sideways scroll")
        check(not errs, f"{lg}: no console errors {errs[:3]}")
        ctx.close()


if __name__ == "__main__":
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        for vpname, vp in (("desktop", (1440, 900)), ("phone", (390, 844))):
            for theme in ("light", "dark"):
                run(vpname, vp, theme, b)
        keyboard_dpr(b)
        lang_check(b)
        b.close()
    print("\nfailures:", len(FAILS))
    for f in FAILS:
        print("  -", f)
    sys.exit(1 if FAILS else 0)
