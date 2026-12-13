"""
Assemble the launch film from cards + per-act footage + VO, VO-driven.

Timeline (audio drives each app/card act's length; dividers are short silent stingers):
  intro(card, open VO) -> bridge -> [div owner] -> owner -> seal
  -> [div bank] -> bank -> portfolio -> [div chat] -> chat -> outro(card, close VO)

Output: demo_video/launch/saralcreditai-launch.mp4  (1920x1080, H.264/AAC)
"""
import json, os, subprocess, re
import imageio_ffmpeg

ROOT = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(ROOT, "raw")
VO = os.path.join(ROOT, "vo")
SEG = os.path.join(ROOT, "seg")
os.makedirs(SEG, exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()
VW, VH, FPS = 1920, 1080, 30

timing = json.load(open(os.path.join(ROOT, "vo_timing.json"), encoding="utf-8"))
script = json.load(open(os.path.join(ROOT, "script.json"), encoding="utf-8"))
GAP = 0.32  # silence between narration lines


def run(args):
    r = subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error"] + args,
                       capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


def dur(path):
    out = subprocess.run([FF, "-i", path], capture_output=True, text=True, encoding="utf-8", errors="ignore").stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", out)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def lines_of(act):
    return [l for l in script["lines"] if l["act"] == act]


def make_silence(path, seconds):
    run(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{seconds:.3f}",
         "-c:a", "aac", "-b:a", "160k", path])


def act_audio(act):
    """Concat the act's VO lines with small gaps -> one aac file. Returns (path, duration)."""
    ls = lines_of(act)
    sil = os.path.join(SEG, "_gap.m4a")
    if not os.path.exists(sil):
        make_silence(sil, GAP)
    # normalise each mp3 to aac first (consistent concat)
    parts = []
    for l in ls:
        a = os.path.join(SEG, f"a_{l['id']}.m4a")
        run(["-i", os.path.join(VO, f"{l['id']}.mp3"), "-ar", "48000", "-ac", "2",
             "-c:a", "aac", "-b:a", "160k", a])
        parts.append(a)
    listfile = os.path.join(SEG, f"al_{act}.txt")
    with open(listfile, "w", encoding="utf-8") as f:
        for i, a in enumerate(parts):
            f.write(f"file '{a.replace(os.sep, '/')}'\n")
            if i != len(parts) - 1:
                f.write(f"file '{sil.replace(os.sep, '/')}'\n")
    out = os.path.join(SEG, f"audio_{act}.m4a")
    run(["-f", "concat", "-safe", "0", "-i", listfile, "-c", "copy", out])
    return out, dur(out)


def seg_from_card(name, audio, length, out, fade=True):
    """Still card -> gentle zoom for `length`, with the given audio (or silent)."""
    png = os.path.join(RAW, f"card_{name}.png")
    frames = int(length * FPS)
    vf = (f"scale={VW*1.1:.0f}:-1,zoompan=z='min(zoom+0.00035,1.09)':d={frames}:"
          f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={VW}x{VH}:fps={FPS},format=yuv420p")
    if fade:
        vf += f",fade=t=in:st=0:d=0.5,fade=t=out:st={max(0,length-0.5):.2f}:d=0.5"
    args = ["-loop", "1", "-i", png]
    if audio:
        args += ["-i", audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "160k"]
    else:
        args += ["-f", "lavfi", "-t", f"{length:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
                 "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "160k"]
    args += ["-t", f"{length:.3f}", "-vf", vf, "-r", str(FPS), "-c:v", "libx264",
             "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "20", out]
    run(args)


def seg_from_webm(name, audio, length, out):
    """App footage -> scaled, frozen-tail-padded, cut to exactly `length`, with audio."""
    webm = os.path.join(RAW, f"act_{name}.webm")
    vf = (f"scale={VW}:{VH}:force_original_aspect_ratio=decrease,"
          f"pad={VW}:{VH}:(ow-iw)/2:(oh-ih)/2:color=0x09201e,"
          f"tpad=stop_mode=clone:stop_duration=8,format=yuv420p,"
          f"fade=t=in:st=0:d=0.4,fade=t=out:st={max(0,length-0.5):.2f}:d=0.5")
    run(["-i", webm, "-i", audio, "-map", "0:v", "-map", "1:a",
         "-t", f"{length:.3f}", "-vf", vf, "-r", str(FPS),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "20",
         "-c:a", "aac", "-b:a", "160k", out])


def main():
    segs = []

    # 1. open (intro card + open VO)
    a, d = act_audio("open"); o = os.path.join(SEG, "01_open.mp4")
    seg_from_card("intro", a, d + 0.6, o); segs.append(o)

    # 2. bridge (role gate)
    a, d = act_audio("bridge"); o = os.path.join(SEG, "02_bridge.mp4")
    seg_from_webm("bridge", a, d + 0.4, o); segs.append(o)

    # 3. divider owner
    o = os.path.join(SEG, "03_divowner.mp4"); seg_from_card("div_owner", None, 1.8, o); segs.append(o)

    # 4. owner
    a, d = act_audio("owner"); o = os.path.join(SEG, "04_owner.mp4")
    seg_from_webm("owner", a, d + 0.4, o); segs.append(o)

    # 5. seal
    a, d = act_audio("seal"); o = os.path.join(SEG, "05_seal.mp4")
    seg_from_webm("seal", a, d + 0.4, o); segs.append(o)

    # 6. divider bank
    o = os.path.join(SEG, "06_divbank.mp4"); seg_from_card("div_bank", None, 1.8, o); segs.append(o)

    # 7. bank
    a, d = act_audio("bank"); o = os.path.join(SEG, "07_bank.mp4")
    seg_from_webm("bank", a, d + 0.4, o); segs.append(o)

    # 8. portfolio
    a, d = act_audio("portfolio"); o = os.path.join(SEG, "08_portfolio.mp4")
    seg_from_webm("portfolio", a, d + 0.4, o); segs.append(o)

    # 9. divider chat
    o = os.path.join(SEG, "09_divchat.mp4"); seg_from_card("div_chat", None, 1.8, o); segs.append(o)

    # 10. chat
    a, d = act_audio("chat"); o = os.path.join(SEG, "10_chat.mp4")
    seg_from_webm("chat", a, d + 0.4, o); segs.append(o)

    # 11. close (outro card + close VO)
    a, d = act_audio("close"); o = os.path.join(SEG, "11_close.mp4")
    seg_from_card("outro", a, d + 0.8, o); segs.append(o)

    # concat
    listfile = os.path.join(SEG, "final_list.txt")
    with open(listfile, "w", encoding="utf-8") as f:
        for s in segs:
            f.write(f"file '{s.replace(os.sep, '/')}'\n")
    out = os.path.join(ROOT, "saralcreditai-launch.mp4")
    run(["-f", "concat", "-safe", "0", "-i", listfile, "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out])
    print("FINAL:", out, f"{os.path.getsize(out)//1024} KB, {dur(out):.1f}s")


if __name__ == "__main__":
    main()
