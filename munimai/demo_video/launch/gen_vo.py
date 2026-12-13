"""Generate narration MP3s via edge-tts (free, keyless) and record each clip's duration."""
import asyncio, json, os, subprocess
import edge_tts
import imageio_ffmpeg

ROOT = os.path.dirname(os.path.abspath(__file__))
VO = os.path.join(ROOT, "vo")
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
script = json.load(open(os.path.join(ROOT, "script.json"), encoding="utf-8"))


def dur(path):
    # ffprobe not bundled; use ffmpeg to read duration from stderr
    out = subprocess.run([FFMPEG, "-i", path], capture_output=True, text=True, encoding="utf-8", errors="ignore").stderr
    import re
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", out)
    if not m:
        return 0.0
    h, mm, s = m.groups()
    return int(h) * 3600 + int(mm) * 60 + float(s)


async def one(line):
    voice = script["voice_kn"] if line["lang"] == "kn" else script["voice_en"]
    out = os.path.join(VO, f"{line['id']}.mp3")
    tts = edge_tts.Communicate(line["text"], voice, rate=script["rate"])
    await tts.save(out)
    return out


async def main():
    timing = []
    for line in script["lines"]:
        out = await one(line)
        d = dur(out)
        timing.append({"id": line["id"], "act": line["act"], "lang": line["lang"], "dur": round(d, 2)})
        print(f"  {line['id']} ({line['lang']}) {d:5.2f}s  {line['text'][:60]}")
    json.dump(timing, open(os.path.join(ROOT, "vo_timing.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    total = sum(t["dur"] for t in timing)
    print(f"\nTOTAL narration: {total:.1f}s  ({total/60:.2f} min) across {len(timing)} lines")


asyncio.run(main())
