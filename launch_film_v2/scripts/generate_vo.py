"""
Scratch voiceover via edge-tts (labelled SCRATCH). Spec §3 phase 3.
Voices: en-IN-NeerjaExpressiveNeural (English), kn-IN-SapnaNeural (Kannada),
hi-IN-SwaraNeural (Hindi). ~130 wpm, warm. Files -> audio/vo/.
Run: python launch_film_v2/scripts/generate_vo.py [style|all]
"""
import sys, json, asyncio, subprocess
from pathlib import Path
import edge_tts

BASE = Path(__file__).resolve().parent.parent
VO = BASE / "audio" / "vo"
VO.mkdir(parents=True, exist_ok=True)
FFMPEG = r"C:\Users\saivikas\AppData\Roaming\Python\Python314\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"
EN = "en-IN-NeerjaExpressiveNeural"

# Full set VO (English). id -> text. Set/scene mapping in RECORDING_LIST.
LINES = {
    # Style-test slice
    "style_s1": ("A startup raises money on a pitch deck. A company raises money on a prospectus.", EN),
    "style_s2": ("Kavitha asks in Kannada. She photographs a bill, and it lands in her books. The arithmetic is done in code, never guessed.", EN),
    # Set 1
    "s1_01": ("A startup raises money on a pitch deck. A company raises money on a prospectus.", EN),
    "s1_02": ("Kavitha runs a tailoring unit in Hubli. Her business runs on a shoebox of bills.", EN),
    "s1_03": ("She has more orders than she can take. Two more machines would let her hire three women from her street. She needs three and a half lakh rupees.", EN),
    "s1_04": ("She is one of more than eight crore registered small businesses, nearly a third of India's economy. No investor is coming for them. Their growth capital is a bank loan.", EN),
    "s1_05": ("Getting one costs her weeks away from the shop.", EN),
    "s1_06": ("Fees to agents who fill forms she can't read. Or moneylenders who take the profit.", EN),
    "s1_07": ("And when the answer is no, nobody tells her why.", EN),
    "s1_08": ("Digital lenders lend fast, but expensive. Finance apps were built for salaried city customers. Government portals list hundreds of schemes, and never tell her which one fits.", EN),
    "s1_09": ("The money exists. What she has never had is a file a bank can trust.", EN),
    # Set 2
    "s2_01": ("This is SaralcreditAI.", EN),
    "s2_02": ("A team of small AI agents, each with one job. A strict auditor checks their work. And the owner makes every decision.", EN),
    "s2_03": ("Kavitha asks in Kannada. She photographs a bill, and it lands in her books. The arithmetic is done in code, never guessed.", EN),
    "s2_04": ("At month end, the auditor flags duplicates, missing invoices and tax mismatches. It never approves. She does, with a one-time code.", EN),
    "s2_05": ("It scores how ready her books are for a loan, finds the government schemes she fits, and shows the official rule behind every answer. If there is no rule, the answer is blocked.", EN),
    "s2_06": ("It shows her margins and trends, and is honest about what it doesn't know.", EN),
    "s2_07": ("Then it builds the bank file. Every number traced to its source. Sealed. The bank scans one code and knows nothing was changed. Change one digit, and the seal breaks.", EN),
    # Set 3
    "s3_01": ("Kavitha walks into her bank with a file the officer can check in one scan. Not a story about her business. Proof of it.", EN),
    "s3_02": ("When something was missing, it told her exactly what, where to get it, and how to fill the form.", EN),
    "s3_03": ("Two more machines. Three women from her street, earning. This is what growth looks like for a small business: one file at a time.", EN),
    "s3_04": ("Startups have venture capital. Companies have the stock market. For eight crore small businesses, growth runs through a bank. We make that road open.", EN),
    "s3_05": ("We start with a pilot of one hundred businesses in Karnataka.", EN),
    "s3_06": ("Every business deserves a file a bank can trust.", EN),
}

def dur(path):
    r = subprocess.run([FFMPEG, "-i", str(path)], capture_output=True, text=True)
    for l in r.stderr.split("\n"):
        if "Duration" in l:
            h, m, s = l.split("Duration:")[1].split(",")[0].strip().split(":")
            return round(int(h) * 3600 + int(m) * 60 + float(s), 2)
    return 0.0

async def gen(key, text, voice):
    out = VO / f"{key}.SCRATCH.mp3"
    c = edge_tts.Communicate(text, voice, rate="-4%")
    await c.save(str(out))
    return out

async def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "style"
    keys = [k for k in LINES if k.startswith("style")] if which == "style" else list(LINES)
    timings = {}
    for k in keys:
        text, voice = LINES[k]
        out = await gen(k, text, voice)
        d = dur(out)
        frames60 = round(d * 60)
        timings[k] = {"file": out.name, "duration": d, "frames60": frames60, "text": text}
        print(f"{k}: {d}s / {frames60}f")
    (VO / "voTimings.json").write_text(json.dumps(timings, indent=2))
    print("total:", round(sum(t["duration"] for t in timings.values()), 1), "s")

if __name__ == "__main__":
    asyncio.run(main())
