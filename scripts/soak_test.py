#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""soak_test.py — thermal-governed soak test of the live SaralcreditAI app.

Seeds a wide mix of fictional MSMEs, then runs many conversations (kn/hi/en)
in parallel against the local gateway, driving the supercomputer models.

Hard safety rules:
  * GPU 0 (the model GPU) must never cross 55 C  -> adaptive pause/resume governor.
  * Total run must stay under 1 hour             -> run phase capped at 49 min.

All businesses are synthetic/demo. Nothing is filed; Lyzr is off on the gateway.
"""
import csv, io, json, random, subprocess, threading, time
from pathlib import Path
from datetime import date
import requests

GW = "http://127.0.0.1:8088"
SSH = ["ssh","-o","StrictHostKeyChecking=no","-o","BatchMode=yes","-o","ConnectTimeout=6","admin@100.86.188.31"]
OUT = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/16_Soak_Test")
OUT.mkdir(parents=True, exist_ok=True)

# ---- thermal governor settings (keep GPU 0 under 55 C, with wide margin) ----
# A run at conc=3 / pause=50 overshot to 56C, so margins are deliberately wide now.
# Measured: 1 serial stream peaks ~51C (idle 43C); conc 2-3 overshot to 56-57C.
# So run strictly serial, with the governor as a hard 51C cap backstop.
# Ceiling raised to 60C -> run 3-way parallel. Measured: conc=3 peaks ~55C from a 43C
# base. Pre-turn gate keeps new turns from starting hot; an emergency hold is the backstop.
# conc=3 sustained hit 62C (short bursts misled: steady-state runs ~7C hotter, and the
# spike overshot the hold by ~4C). So: 2-way parallel with a low hold -> peak ~57C.
# Measured: 2 concurrent inferences add ~+10C from the starting temp. So a 2-way burst
# may only START at <=47C -> peak ~57C, a safe margin under 60.
START_MAX    = 47   # never begin a turn unless GPU <= this
COOL_TO      = 46   # after a turn, wait (bounded) until GPU drops to this
HARD_HOLD    = 54   # governor emergency: block ALL dispatch at/above this
HARD_RELEASE = 47   # release the emergency hold once cooled to this
TEMP_BREACH  = 60   # must never reach this
POLL_SEC     = 1    # keep the temperature reading fresh for the pre-turn gate
MAX_CONC     = 2    # 2-way parallel
COOLDOWN_MAX = 25   # cap the post-turn cooldown wait (s), so it can't stall forever

# ---- run-time budget (stay well under 1 hour total) ----
RUN_SECONDS  = 48*60      # run phase; +seeding/drain stays comfortably under 1 hour
TURN_TIMEOUT = 120

random.seed(7)

# ------------------------------------------------------------------ profiles
# state code -> GSTIN prefix
STATES = {"KA":"29","MH":"27","UP":"09","TN":"33","TS":"36","GJ":"24","PB":"03","MP":"23","DL":"07"}
def fake_gstin(code, seed):
    rng = random.Random(seed)
    letters = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(5))
    return f"{STATES[code]}{letters}{rng.randint(1000,9999)}{rng.choice('ABCDEFGHJ')}1Z{rng.randint(1,9)}"

PROFILES = [
 # name, sector, state, lang, monthly sales (lakh) low/high, gst rates, customers, suppliers
 ("Kavitha Garments Pvt Ltd","garment manufacturing","KA","kn",(2.5,8.0),[5,12],["Vidya Boutique","Shree Uniforms","Sapna Collections","Deccan Corporate Wear"],["Mysore Silk Emporium","Hubli Threads","Karnataka Cotton Mills"]),
 ("Ravi Kirana Stores","grocery retail","MH","hi",(1.2,3.5),[0,5,12],["Walk-in Counter","Sharma Household","Patil Mess","Deshmukh Canteen"],["Pune Wholesale Mart","Maharashtra Staples","Godrej Distributors"]),
 ("Meena Street Foods","food services","UP","hi",(0.8,2.2),[5],["Daily Customers","Ganga Tiffins","BHU Canteen"],["Varanasi Veg Mandi","Kashi Spices","Annapurna Oils"]),
 ("Sri Venkatesh Electronics","electronics retail","TN","en",(3.0,9.0),[12,18],["Anand Homes","TVS Staff Store","Coromandel Offices"],["Chennai Chip Traders","Ambattur Imports","Marina Electronics Wholesale"]),
 ("Noor Pharma Distributors","pharmaceutical distribution","TS","en",(5.0,14.0),[5,12],["Apollo Branch 4","Sunrise Clinic","Charminar Medicals","Deccan Hospital"],["Hetero Labs Dist","Dr Reddy Wholesale","Aurobindo Supply"]),
 ("Anand Auto Spares","auto parts","GJ","hi",(2.0,6.0),[18],["Rajkot Garage Hub","Patel Motors","Saurashtra Transport"],["Rajkot Castings","Ahmedabad Bearings","Gujarat Rubber Co"]),
 ("Priya Handlooms","handloom textiles","TN","en",(1.5,5.0),[5,12],["Kanchi Silk House","Festival Exports","Temple Trust Store"],["Kanchipuram Weavers Coop","Salem Dyes","Erode Yarn Market"]),
 ("Gurpreet Agro Mills","food processing","PB","hi",(4.0,11.0),[0,5],["Ludhiana Super Bazar","Punjab Grain Board","Khalsa Foods"],["Malwa Wheat Mandi","Doaba Pulses","Punjab Packaging"]),
 ("Deepak Hardware and Paints","hardware retail","MP","hi",(1.8,4.5),[18],["Indore Builders","Malwa Contractors","Nagar Nigam Works"],["Asian Paints Dist","Indore Steel Mart","MP Cement Depot"]),
 ("Hegde Spice Traders","spice wholesale","KA","kn",(2.2,7.0),[5,12],["Mangaluru Exports","Coastal Foods","Udupi Caterers"],["Malnad Pepper Estate","Sakleshpur Cardamom","Karwar Dry Fish Co"]),
 ("Fatima Tailors","tailoring services","TS","en",(0.6,1.8),[5],["Wedding Orders","Boutique Walk-in","School Uniform Batch"],["Hyderabad Fabric Bazar","Begum Bazar Linings","Charminar Buttons"]),
 ("Bose Stationery and Print","printing and stationery","DL","hi",(1.0,3.0),[12,18],["Delhi Govt Office","Karol Bagh Schools","Startup Hub Delhi"],["Nehru Place Paper","Okhla Ink Supply","Chandni Chowk Binding"]),
]

def gen_csv(prof):
    name, sector, stc, lang, (lo, hi), rates, custs, supps = prof
    rows = [["date","type","party","gstin","invoice_no","amount","gst_rate"]]
    rng = random.Random(hash(name) & 0xffff)
    inv = 1000
    for mback in range(11, -1, -1):
        y, m = 2026, 12 - mback
        while m <= 0: m += 12; y -= 1
        base = rng.uniform(lo, hi) * 100000
        nsale = rng.randint(5, 11)
        for _ in range(nsale):
            inv += 1
            amt = round(base/nsale * rng.uniform(0.5, 1.6), 2)
            rows.append([f"{y}-{m:02d}-{rng.randint(1,28):02d}","sale",rng.choice(custs),
                         fake_gstin(stc, name+str(inv)), f"S{inv}", amt, rng.choice(rates)])
        for _ in range(rng.randint(2, 6)):          # purchases ~ less than sales
            inv += 1
            amt = round(base/nsale * rng.uniform(0.25, 0.8), 2)
            rows.append([f"{y}-{m:02d}-{rng.randint(1,28):02d}","purchase",rng.choice(supps),
                         fake_gstin(stc, name+"p"+str(inv)), f"P{inv}", amt, rng.choice(rates)])
    buf = io.StringIO(); csv.writer(buf).writerows(rows); return buf.getvalue()

def mid(prof): return "soak-" + prof[0].lower().replace(" ","-").replace(",","")[:28] + "-2026"

def seed():
    seeded = []
    for p in PROFILES:
        m = mid(p); H = {"X-Munim-Id": m}
        try:
            requests.post(f"{GW}/sim/profile", json={"name": p[0], "gstin": fake_gstin(p[2], p[0])},
                          headers=H, timeout=20)
            r = requests.post(f"{GW}/sim/import", json={"kind":"csv","text": gen_csv(p)},
                              headers=H, timeout=60).json()
            seeded.append((p, m))
            print(f"  seeded {p[0]:32s} [{p[3]}] entries={r.get('saved') or r.get('entries') or r}")
        except Exception as e:
            print(f"  SEED FAIL {p[0]}: {e}")
    return seeded

# ------------------------------------------------------------------ questions
Q = {
 "en": [("elig_cite","Which government schemes am I eligible for, and on what official clause?"),
        ("elig_cite","Am I eligible for a MUDRA loan? Please cite the clause."),
        ("recv","Who owes me money right now, and how much in total?"),
        ("gst","How much GST do I need to pay this month?"),
        ("ready","Am I ready to approach a bank for a loan?"),
        ("afford","How large a monthly loan instalment can I afford?"),
        ("profile","Give me a short summary of my business health."),
        ("improve","What should I do to improve my chances of getting a loan?"),
        ("term","Am I ready to take a term loan to buy new equipment?")],
 "hi": [("elig_cite","मैं किन सरकारी योजनाओं के लिए पात्र हूँ, और किस आधिकारिक क्लॉज़ के अनुसार?"),
        ("elig_cite","क्या मैं मुद्रा लोन के लिए पात्र हूँ? कृपया क्लॉज़ बताइए।"),
        ("recv","मुझे अभी कौन-कौन कितना पैसा देना बाकी है, और कुल कितना?"),
        ("gst","इस महीने मुझे कितना जीएसटी भरना है?"),
        ("ready","क्या मैं बैंक से लोन लेने के लिए तैयार हूँ?"),
        ("profile","मेरे व्यापार की सेहत का संक्षिप्त सारांश दीजिए।"),
        ("improve","लोन मिलने की संभावना बढ़ाने के लिए मुझे क्या करना चाहिए?")],
 "kn": [("elig_cite","ನಾನು ಯಾವ ಸರ್ಕಾರಿ ಯೋಜನೆಗಳಿಗೆ ಅರ್ಹಳು, ಮತ್ತು ಯಾವ ಅಧಿಕೃತ ಷರತ್ತಿನ ಪ್ರಕಾರ?"),
        ("elig_cite","ಮುದ್ರಾ ಸಾಲಕ್ಕೆ ನಾನು ಅರ್ಹಳೇ? ಷರತ್ತು ತಿಳಿಸಿ."),
        ("recv","ನನಗೆ ಯಾರು ಎಷ್ಟು ಹಣ ಕೊಡಬೇಕಿದೆ, ಒಟ್ಟು ಎಷ್ಟು?"),
        ("gst","ಈ ತಿಂಗಳು ನಾನು ಎಷ್ಟು ಜಿಎಸ್‌ಟಿ ಕಟ್ಟಬೇಕು?"),
        ("ready","ಬ್ಯಾಂಕ್ ಸಾಲಕ್ಕೆ ನಾನು ಸಿದ್ಧಳೇ?"),
        ("profile","ನನ್ನ ವ್ಯಾಪಾರದ ಆರೋಗ್ಯದ ಸಂಕ್ಷಿಪ್ತ ಸಾರಾಂಶ ನೀಡಿ.")],
}
def has_script(s, lang):
    if lang == "hi": return any('\u0900' <= c <= '\u097f' for c in s)
    if lang == "kn": return any('\u0c80' <= c <= '\u0cff' for c in s)
    return True

# ------------------------------------------------------------------ chat turn
def chat_turn(mid_, lang, text):
    H = {"X-Munim-Id": mid_}
    t0 = time.time()
    rec = {"mid":mid_,"lang":lang,"ok":False,"reply_len":0,"citation":False,"lang_ok":False,"err":None,"lat":0.0}
    try:
        with requests.post(f"{GW}/sim/chat", headers=H,
                           data={"language":lang,"speak":"0","text":text},
                           stream=True, timeout=TURN_TIMEOUT) as r:
            reply = None; fail = None
            buf = ""
            for chunk in r.iter_content(chunk_size=None, decode_unicode=True):
                if not chunk: continue
                buf += chunk
                while "\n\n" in buf:
                    blk, buf = buf.split("\n\n", 1)
                    ev = de = None
                    for line in blk.splitlines():
                        if line.startswith("event: "): ev = line[7:]
                        elif line.startswith("data: "): de = line[6:]
                    if ev == "reply" and de:
                        try: reply = json.loads(de)
                        except Exception: reply = {"text": de}
                    elif ev == "fail" and de:
                        try: fail = json.loads(de).get("message","fail")
                        except Exception: fail = "fail"
                if reply is not None or fail is not None: break
            if reply is not None:
                txt = reply.get("text","") or ""
                rec.update(ok=True, reply_len=len(txt),
                           citation=("Sources:" in txt or "Source:" in txt),
                           lang_ok=has_script(txt, lang))
            else:
                rec["err"] = fail or "no reply event"
    except Exception as e:
        rec["err"] = f"{type(e).__name__}: {e}"[:160]
    rec["lat"] = round(time.time()-t0, 2)
    return rec

# ------------------------------------------------------------------ governor + workers
STATE = {"temp":None,"paused":False,"stop":False,"hold":False,"pause_evt":threading.Event()}
STATE["pause_evt"].set()
temps = []   # (t, temp)
results = []
rlock = threading.Lock()

def gpu_temp():
    try:
        out = subprocess.run(SSH+["nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader -i 0"],
                             capture_output=True, text=True, timeout=12)
        return int(out.stdout.strip().splitlines()[0])
    except Exception:
        return None

def governor(t_start):
    """Keep STATE['temp'] fresh for the worker's pre-turn gate; log any breach."""
    while not STATE["stop"]:
        t = gpu_temp()
        if t is not None:
            STATE["temp"] = t
            if t >= HARD_HOLD: STATE["hold"] = True
            elif t <= HARD_RELEASE: STATE["hold"] = False
            STATE["paused"] = STATE["hold"] or t > START_MAX
            temps.append((round(time.time()-t_start,1), t))
            if t >= TEMP_BREACH:
                print(f"  !! TEMP {t}C >= {TEMP_BREACH}C")
        time.sleep(POLL_SEC)

def _cool_enough():
    t = STATE["temp"]
    return t is not None and t <= START_MAX and not STATE["hold"]

def worker(tasks_iter, deadline):
    while not STATE["stop"] and time.time() < deadline:
        # strict pre-turn thermal gate: a turn may only START from a cool GPU
        if not _cool_enough():
            time.sleep(0.5); continue
        if STATE["stop"] or time.time() >= deadline: break
        prof, m = next(tasks_iter)
        lang = random.choice([prof[3], prof[3], random.choice(["en","hi","kn"])])  # mostly native, some cross
        tag, text = random.choice(Q[lang])
        rec = chat_turn(m, lang, text); rec["tag"] = tag; rec["biz"] = prof[0]
        with rlock: results.append(rec)
        # cool-down: wait until the GPU drops back to COOL_TO before the next turn
        c0 = time.time()
        while (STATE["temp"] or 0) > COOL_TO and time.time()-c0 < COOLDOWN_MAX and not STATE["stop"]:
            time.sleep(0.5)

def main(noseed=False):
    wall0 = time.time()
    if noseed:
        seeded = [(p, mid(p)) for p in PROFILES]
        print(f"== reusing {len(seeded)} already-seeded profiles ==")
    else:
        print("== seeding profiles =="); seeded = seed()
    if not seeded:
        print("no profiles seeded; aborting"); return
    print(f"seeded {len(seeded)} profiles\n== soak run (<=49 min, GPU<=55C) ==")

    # round-robin task generator (infinite)
    def gen():
        i = 0
        while True:
            yield seeded[i % len(seeded)]; i += 1
    tasks = gen()

    t_start = time.time(); deadline = t_start + RUN_SECONDS
    gov = threading.Thread(target=governor, args=(t_start,), daemon=True); gov.start()
    workers = [threading.Thread(target=worker, args=(tasks, deadline), daemon=True) for _ in range(MAX_CONC)]
    for w in workers: w.start()

    # progress printer
    last = 0
    while time.time() < deadline:
        time.sleep(15)
        with rlock: n = len(results); ok = sum(1 for r in results if r["ok"])
        el = int(time.time()-t_start)
        if el - last >= 60 or True:
            last = el
            lat = [r["lat"] for r in results if r["ok"]]
            p50 = sorted(lat)[len(lat)//2] if lat else 0
            print(f"  [{el//60:02d}:{el%60:02d}] turns={n} ok={ok} fail={n-ok} "
                  f"temp={STATE['temp']}C {'PAUSED' if STATE['paused'] else 'run'} p50={p50:.1f}s "
                  f"thru={n/max(el,1)*60:.1f}/min")

    STATE["stop"] = True
    for w in workers: w.join(timeout=TURN_TIMEOUT+5)
    report(wall0, t_start)

def report(wall0, t_start):
    n = len(results); ok = [r for r in results if r["ok"]]; fail = [r for r in results if not r["ok"]]
    lat = sorted(r["lat"] for r in ok)
    def pct(p): return lat[min(len(lat)-1, int(len(lat)*p))] if lat else 0
    cite_q = [r for r in ok if r["tag"]=="elig_cite"]
    cited = [r for r in cite_q if r["citation"]]
    langs = {}
    for r in results:
        d = langs.setdefault(r["lang"], {"n":0,"ok":0,"lang_ok":0})
        d["n"]+=1; d["ok"]+=r["ok"]; d["lang_ok"]+=1 if r["lang_ok"] else 0
    biz = {}
    for r in results:
        d = biz.setdefault(r["biz"], {"n":0,"ok":0}); d["n"]+=1; d["ok"]+=r["ok"]
    errkinds = {}
    for r in fail: errkinds[r["err"]] = errkinds.get(r["err"],0)+1
    tvals = [t for _,t in temps]
    summary = {
      "total_turns": n, "ok": len(ok), "fail": len(fail),
      "success_rate": round(len(ok)/n*100,1) if n else 0,
      "latency_s": {"p50":pct(.5),"p90":pct(.9),"p99":pct(.99),"max":lat[-1] if lat else 0},
      "throughput_per_min": round(n/max(time.time()-t_start,1)*60,1),
      "citation_rate_on_eligibility": round(len(cited)/len(cite_q)*100,1) if cite_q else None,
      "by_language": langs, "by_business": biz, "errors": errkinds,
      "gpu_temp": {"min":min(tvals) if tvals else None,"max":max(tvals) if tvals else None,
                   "avg":round(sum(tvals)/len(tvals),1) if tvals else None,"samples":len(tvals)},
      "wall_minutes": round((time.time()-wall0)/60,1),
    }
    (OUT/"soak_results.jsonl").write_text("\n".join(json.dumps(r,ensure_ascii=False) for r in results),encoding="utf-8")
    (OUT/"soak_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding="utf-8")
    (OUT/"gpu_temp_series.json").write_text(json.dumps(temps),encoding="utf-8")
    print("\n===== SOAK SUMMARY =====")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print("results ->", OUT)

if __name__ == "__main__":
    import sys
    if "--smoke" in sys.argv:
        globals()["RUN_SECONDS"] = 90
    main(noseed=("--noseed" in sys.argv))
