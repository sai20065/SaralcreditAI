"""Generate launch-film voice-over lines with edge-tts and write voTimings.json."""
import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path

import edge_tts

VOICE = "en-IN-NeerjaExpressiveNeural"
FPS = 30
FFMPEG = r"C:\Users\saivikas\AppData\Roaming\Python\Python314\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"
OUT_DIR = Path(r"D:\param shavak\project KS\launch_film\assets\vo")
TIMINGS = OUT_DIR / "voTimings.json"

PAUSE = object()  # marker: ("pause", seconds)


def pause(sec):
    return ("pause", sec)


# (seq, shot, text-or-pause)
LINES = [
    # Part 1
    (1, 1, "If you build a startup, there are angel investors. If you grow a corporation, there's an IPO."),
    (1, 2, "But if you are one of India's sixty-three million small businesses..."),
    (2, 1, "Nobody is coming. No venture capitalist. No angel. No IPO. Just a loan application, and a prayer. "
           "Sixty-three million businesses. Thirty percent of India's GDP. One hundred and ten million jobs. "
           "And almost no way to raise money to grow."),
    (3, 1, "The average small business spends thirty-three days chasing a single loan. Thirty-three days away from the shop."),
    (3, 2, "Many pay an agent eight to twenty-five thousand rupees to fill forms they cannot read."),
    (3, 3, "Seventy-three percent are rejected. And forty-five percent never apply at all, because they already know the system was not built for them."),
    (3, 4, "This is not a paperwork problem. The loan Kavitha did not get was for two more machines, and three more jobs that were never created."),
    (4, 1, "It is not that the money doesn't exist. MUDRA alone has sanctioned twenty-seven lakh crore rupees. The problem is five walls between the owner and the bank."),
    (5, 1, "Digital lenders gave loans, not understanding, at twenty-four to thirty-six percent. Neobanks served the top five percent. "
           "English only, urban, salaried. Government portals put two hundred schemes behind two hundred forms. In English."),
    (5, 2, "None of them ever sat down with Kavitha."),
    (6, 1, "Startups have venture capital."),
    (6, 2, pause(2)),
    (6, 3, "Corporations have the stock market."),
    (6, 4, pause(2)),
    (6, 5, "What do sixty-three million small businesses have?"),
    # Part 2
    (7, 1, "SaralcreditAI is thirty-six agents, four AI models, and one rule: the AI proposes, code verifies. "
           "No number is invented. No claim ships without a cited clause."),
    (8, 1, "Kavitha speaks Kannada. So does her app. She photographs a bill, and the model reads it, not once, but three times. "
           "It keeps only what all three reads agree on, and flags what they don't."),
    (9, 1, "Four hundred and ninety-two scheme clauses from fifteen government schemes. Every answer names the official clause it rests on. "
           "And when the model tries to answer without one, watch."),
    (10, 1, "Ten kinds of document. Every figure computed in code, never written by the model. Each one sealed with a cryptographic hash. "
            "The bank scans the code and knows nothing was changed."),
    (11, 1, "Close the month the way a chartered accountant would. The auditor finds duplicates, missing invoices, tax mismatches. "
            "But it never approves. That is the owner's job, with a one-time code. And nothing is filed for real."),
    (12, 1, "Shannon entropy on her customer mix. Bootstrap confidence intervals on her margins. Benford's Law on her books. "
            "The same mathematics used to measure risk on Wall Street, applied to a tailor's ledger, with every uncertainty shown."),
    (13, 1, "The bank gets a sealed file where every number says where it came from. The owner gets a guide that reads the portal page "
            "and tells her what to do next, without ever touching a password. Five walls. One bridge."),
    (14, 1, "We didn't build a lender."),
    (14, 2, pause(2)),
    (14, 3, "We built a translator."),
]


def probe_duration(path: Path) -> float:
    """Decode fully with ffmpeg and read the final time= stamp (accurate for VBR mp3)."""
    r = subprocess.run(
        [FFMPEG, "-hide_banner", "-i", str(path), "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    times = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if times:
        h, m, s = times[-1]
        return int(h) * 3600 + int(m) * 60 + float(s)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if m:
        return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    raise RuntimeError("could not probe duration: " + r.stderr[-300:])


def make_silence(path: Path, seconds: float):
    subprocess.run(
        [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", "anullsrc=r=24000:cl=mono", "-t", str(seconds),
         "-codec:a", "libmp3lame", "-b:a", "48k", str(path)],
        check=True,
    )


async def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    timings = {}
    failed = []
    for seq, shot, content in LINES:
        key = f"seq{seq:02d}_shot{shot:02d}"
        path = OUT_DIR / f"{key}.mp3"
        try:
            if isinstance(content, tuple):
                text = f"[pause {content[1]}s]"
                make_silence(path, content[1])
            else:
                text = content
                await edge_tts.Communicate(text, VOICE).save(str(path))
            dur = probe_duration(path)
            timings[key] = {
                "file": path.name,
                "duration": round(dur, 3),
                "durationFrames": round(dur * FPS),
                "text": text,
            }
            print(f"OK   {key}: {dur:.2f}s ({round(dur * FPS)}f)")
        except Exception as e:  # keep going
            failed.append(key)
            print(f"FAIL {key}: {e}", file=sys.stderr)

    TIMINGS.write_text(json.dumps(timings, indent=2, ensure_ascii=False), encoding="utf-8")
    total = sum(t["duration"] for t in timings.values())
    print(f"\n{len(timings)}/{len(LINES)} files, total {total:.2f}s; failed: {failed or 'none'}")
    print(f"Wrote {TIMINGS}")


if __name__ == "__main__":
    asyncio.run(main())
