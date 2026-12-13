"""
Voice-over for the clubbed launch film (demo + concept interleaved).

One mp3 per shot so Remotion/moviepy can time cuts to narration rather than the
other way round. Writes assets/vo/v2/<id>.mp3 plus voTimings_v2.json carrying the
measured duration of each line.

Run:  python scripts/generate_vo_v2.py
"""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts
import imageio_ffmpeg

VOICE = "en-IN-NeerjaExpressiveNeural"
RATE = "-4%"          # a touch slower than default; the numbers need room
BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "assets" / "vo" / "v2"
TIMINGS = BASE / "assets" / "vo" / "voTimings_v2.json"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

# (id, text) — ids match the clubbed master timeline in the assembler
LINES: list[tuple[str, str]] = [
    # ---------------- ACT 1 · the invisible economy ----------------
    ("a1_01", "If you build a startup, there are angel investors. "
              "If you grow a corporation, there is an I-P-O."),
    ("a1_02", "But if you are one of India's sixty-three million small businesses, "
              "nobody is coming."),
    ("a1_03", "Sixty-three million businesses. Thirty percent of India's G-D-P. "
              "One hundred and ten million jobs. And almost no way to raise money to grow."),
    ("a1_04", "The average owner spends thirty-three days chasing a single loan. "
              "Many pay an agent eight to twenty-five thousand rupees to fill forms they cannot read."),
    ("a1_05", "Seventy-three percent are rejected. Forty-five percent never apply at all, "
              "because they already know the system was not built for them."),
    ("a1_06", "It is not that the money does not exist. MUDRA alone has sanctioned "
              "twenty-seven lakh crore rupees. The problem is five walls between the owner and the bank."),
    ("a1_07", "She does not know which schemes exist. She cannot prepare the documents. "
              "The system speaks English, and she thinks in Kannada. "
              "Nobody checks her books until the bank does. "
              "And even when she qualifies, nobody tells her."),
    ("a1_08", "Digital lenders gave loans, not understanding, at twenty-four to thirty-six percent. "
              "Neobanks served the top five percent. Government portals put two hundred schemes "
              "behind two hundred forms. None of them ever sat down with Kavitha."),
    ("a1_09", "Startups have venture capital. Corporations have the stock market. "
              "What do sixty-three million small businesses have?"),

    # ---------------- ACT 2 · the bridge, feature by feature ----------------
    ("a2_01", "SaralcreditAI. Six models running on our own hardware, fifteen hosted agents, "
              "and one rule: the A-I proposes, the code verifies."),
    ("a2_02", "Kavitha speaks Kannada. So does her app. She photographs a bill, and the model reads it "
              "three times, keeping only what all three reads agree on."),
    ("a2_03", "She asks about MUDRA. The answer arrives naming the exact clause it rests on."),
    ("a2_04", "One thousand two hundred and eighty-three scheme clauses. Fifteen schemes. One source of truth."),
    ("a2_05", "If she has nothing to pledge, the guarantee cover is surfaced automatically — "
              "eighty-five percent of the bank's exposure, carried by C-G-T-M-S-E."),
    ("a2_06", "An artisan asks in Hindi. The app answers in Hindi — not translated afterwards, "
              "but understood in the language he thinks in."),
    ("a2_07", "Women own a fifth of India's small businesses, and receive a fourteenth of its credit. "
              "We close that gap in language first."),
    ("a2_08", "She asks what applies to her. Two hundred schemes narrow to fifteen, then three, then one."),
    ("a2_09", "A project report, drafted from her own books, in a single dialog."),
    ("a2_10", "Ten kinds of document. Every figure computed in code. The model writes sentences, never numbers."),
    ("a2_11", "Close the month the way a chartered accountant would. The auditor finds the duplicates, "
              "the missing invoices, the tax mismatches. But it never approves — that is the owner's job, "
              "with a one-time code."),
    ("a2_12", "Shannon entropy on her customer mix. Bootstrap confidence intervals on her margins. "
              "Benford's Law on her books. The mathematics used to measure risk on Wall Street, "
              "applied to a tailor's ledger."),
    ("a2_13", "Every page is sealed. The bank scans the code, compares the hash, "
              "and knows nothing was changed after she signed."),
    ("a2_14", "Profile. Cashflow. G-S-T. Scheme fit. Seal. Every section earns its place "
              "before the file reaches the counter."),
    ("a2_15", "The same question. The same citations. The same verifier. Only the tongue changes."),

    # ---------------- ACT 3 · what changes ----------------
    ("a3_01", "On a five lakh rupee MUDRA Kishor file, the bank's pre-sanction cost falls "
              "from twelve thousand rupees to two thousand. Thirty-three days become five."),
    ("a3_02", "We do not ask banks to lend differently. We send them files they can say yes to."),
    ("a3_03", "From five pilot states to one crore owners in twenty-four months — through the agents, "
              "the N-B-F-Cs and the public-sector banks that already reach them."),
    ("a3_04", "If even one percent cross this bridge, two lakh crore rupees of fresh working capital "
              "enter the real economy in year one. Two crore jobs. Twenty-two languages. "
              "And the M-S-M-E share of G-D-P moving from thirty percent toward fifty."),
    ("a3_05", "U-P-I did not create payments. It removed the friction, and the volume came. "
              "Credit is the next friction."),
    ("a3_06", "Not a lender. A translator. Mathematics, in a mother tongue."),
]


def duration_s(path: Path) -> float:
    """Measure an mp3 with the bundled ffmpeg (no ffprobe on this machine)."""
    out = subprocess.run(
        [FFMPEG, "-i", str(path), "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    # ffmpeg prints: "time=00:00:04.32" on the final progress line
    best = 0.0
    for tok in out.split("time="):
        head = tok[:11]
        try:
            hh, mm, ss = head.split(":")
            best = max(best, int(hh) * 3600 + int(mm) * 60 + float(ss))
        except ValueError:
            continue
    return round(best, 3)


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    timings: dict[str, float] = {}
    for vid, text in LINES:
        dst = OUT / f"{vid}.mp3"
        await edge_tts.Communicate(text, VOICE, rate=RATE).save(str(dst))
        timings[vid] = duration_s(dst)
        print(f"  {vid}  {timings[vid]:>6.2f}s  {text[:58]}...")
    TIMINGS.write_text(json.dumps(timings, indent=2), encoding="utf-8")
    total = sum(timings.values())
    print(f"\n{len(LINES)} lines · {total:.1f}s of narration ({total/60:.1f} min)")
    print(f"timings → {TIMINGS}")


if __name__ == "__main__":
    asyncio.run(main())
