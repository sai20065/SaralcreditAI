#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate Indian-English narration per scene with edge-tts (free, no key),
then probe durations and write voiceover.json + a subtitles .srt.
Covers every feature of the app (one line per scene)."""
import asyncio, json, subprocess
from pathlib import Path
import edge_tts, imageio_ffmpeg

OUT = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/14_Demo_Recording")
VO = OUT / "vo"; VO.mkdir(parents=True, exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()
VOICE = "en-IN-NeerjaExpressiveNeural"

SCRIPT = [
 ("S1",  "This is Saral Credit A I — credit access that speaks your language. Here is the whole product, feature by feature."),
 ("S2",  "Meet Kavitha Garments, a small garment unit in Hubballi. The app speaks Kannada, Hindi and English, in light or dark — her choice."),
 ("S3",  "Twelve months of her books are already loaded. Every sale and purchase is read, categorised, and tagged with its G S T rate."),
 ("S4",  "She adds new paperwork just by photographing it. A supplier bill, a sales invoice — the model reads each one and turns it into a clean book entry."),
 ("S5",  "She simply talks to it, in whichever language is easiest. In Kannada, she asks whether she qualifies for a MUDRA loan — and it replies in Kannada, citing the exact government clause. Then, switching to Hindi, she asks who still owes her money, and it answers straight from her own books."),
 ("S6",  "In English, she asks which schemes she is eligible for — and every claim is tied to an official clause. No clause, no claim. Then, back in Hindi, she asks how much G S T she owes this month, and the figure comes back reconciled, not guessed."),
 ("S6B", "In English, she asks, in plain words, for a bank-ready file to submit for a loan — and the app assembles it for her in the Documents tab. Finally, in Kannada again, she asks the question that really matters: am I ready to borrow for two more machines?"),
 ("S7",  "Close the month the way a chartered accountant would. It prepares the books, audits them, and finds duplicates and mismatches."),
 ("S8",  "But it never approves on its own. The owner signs off with a one time code — and even then, nothing is filed for real. It is a safe simulation."),
 ("S9",  "Insights show her cash position, and exactly who owes her money, and for how long."),
 ("S10", "The intelligence view brings Wall Street mathematics to a tailor's ledger — Benford's Law, entropy, confidence intervals, with every uncertainty shown."),
 ("S11", "It checks which schemes she is ready for, her document readiness, and her consent. She stays in control of her own data."),
 ("S12", "And every answer is traceable: a plan of what to do next, a full trace of every agent step, and a memory of what matters to her business."),
 ("S13", "From here she creates lender-ready documents — a bank file, a loan application pack, even a detailed project report. Watch each one being generated, for real."),
 ("SBANKEVAL", "So what happens when this file reaches the bank? The loan officer does not re-enter a single number. Every figure arrives verified, with its source attached. The G S T and the bank statement already reconcile. Five security checks and a scan code prove nothing was changed, so a decision that once took weeks can be made in minutes. And there is a second winner — the government. Each sealed file turns an informal business into a visible, formal one: real data on who is using MUDRA and other schemes, delivery that can be targeted, and far less leakage along the way."),
 ("S14", "Take the business profile the bank receives. Several pages — identity, books and ratios — and every figure is computed in code, never written by the model. Let us read through it slowly."),
 ("S15", "The credit summary gives the officer a clean cash-flow view, with the reason behind every number set out right beside it."),
 ("S16", "A G S T summary, fully reconciled — output tax, input credit, and the exact net payable."),
 ("S17", "The monthly report puts the whole month on a single page — sales, purchases, tax and cash, at a glance."),
 ("S18", "And this is the one that matters most — the sealed, bank-ready file. This is what lets a bank lend with confidence. Page by page, it shows the officer a verified record of income and expenses, so repayment capacity is real, not merely claimed. It shows G S T and bank balances that reconcile, proof that the business is genuinely trading. Every figure is labelled with where it came from — computed, taken from a document, or stated by the owner — so nothing has to be taken on trust. Five independent checks and a scan code guarantee the file was never edited after it was sealed. With this in hand, a loan officer can size the loan, price the risk fairly, and approve it quickly — even for an owner who has never had a formal credit score before. That is how a photographed bill in Hubballi becomes a loan the bank is glad to give."),
 ("S19", "The bank opens a short code, and the file verifies as genuine and unchanged. Trust, built in."),
 ("SIMPACT1", "Now imagine this across the country. The friction simply falls away. No thirty-three days lost to a single application. No agent fee of eight to twenty-five thousand rupees. Schemes matched automatically, in the owner's own language. And when formal credit finally flows, a small business can do what it never could before — buy new machines, launch new products, try new designs, and reach markets far beyond its own street."),
 ("SIMPACT2", "This is the multiplier. Sixty-three million small businesses. Thirty percent of India's G D P. A hundred and ten million jobs. Every loan that clears funds a hire, a machine, a new line — and pulls one more business into the formal economy the government can finally see, support, and grow."),
 ("S20", "One app. Every step, from a photographed bill to a sealed bank file, in the language she speaks. A bridge between India's smallest businesses and the market they have always deserved. This is Saral Credit A I."),
]

def dur(path):
    out = subprocess.run([FF, "-i", str(path)], capture_output=True, text=True).stderr
    for ln in out.splitlines():
        if "Duration:" in ln:
            hms = ln.split("Duration:")[1].split(",")[0].strip()
            h, m, s = hms.split(":"); return int(h)*3600+int(m)*60+float(s)
    return 0.0

def srt_ts(t):
    h=int(t//3600); m=int(t%3600//60); s=int(t%60); ms=int((t-int(t))*1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

async def main():
    meta=[]; t=0.0; srt=[]
    for i,(sid,text) in enumerate(SCRIPT,1):
        mp3 = VO / f"{sid}.mp3"
        await edge_tts.Communicate(text, VOICE, rate="-4%").save(str(mp3))
        d = dur(mp3)
        meta.append({"scene":sid,"text":text,"file":mp3.name,"dur":round(d,2)})
        srt.append(f"{i}\n{srt_ts(t)} --> {srt_ts(t+d)}\n{text}\n")
        t += d + 0.5
        print(f"{sid}: {d:5.2f}s  {text[:52]}...")
    (OUT/"voiceover.json").write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding="utf-8")
    (OUT/"subtitles.srt").write_text("\n".join(srt),encoding="utf-8")
    print(f"\ntotal narration ~{t:.1f}s across {len(meta)} scenes")

asyncio.run(main())
