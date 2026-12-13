#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_demo.py -- cut the real app recording + PDF clips + cards to the
narration, and produce the edited demo (with and without voice-over) + subtitles.

Every scene's length is driven by its VO clip (A/V sync, per project rule)."""
import json, subprocess, shutil
from pathlib import Path
import imageio_ffmpeg
import pymupdf
from PIL import Image

ROOT = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/14_Demo_Recording")
FINAL = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/15_Final_Video")
PDFS = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/13_Generated_PDF_Reports")
BUILD = ROOT / "_build";
for d in (FINAL, BUILD): d.mkdir(parents=True, exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()
APP = ROOT / "video" / "app_tour.mp4"
CARDS = ROOT / "cards"; CLIPS = ROOT / "clips"; VO = ROOT / "vo"
FONT = "C\\:/Windows/Fonts/arialbd.ttf"
OFFSET = 3.75     # webm time at first scene mark
W, H, FPS = 1920, 1080, 30
PDF_PAGE_W, PDF_GAP, PDF_BG = 900, 36, (10, 26, 31)

# Render a PDF into a tall strip (cached), then a slow vertical pan that completes
# over exactly `dur` seconds, so the whole document scrolls slowly and is readable.
_STRIP_CACHE = {}
def _pdf_strip(pdf_name):
    if pdf_name in _STRIP_CACHE: return _STRIP_CACHE[pdf_name]
    doc = pymupdf.open(PDFS / pdf_name); imgs = []
    for pg in doc:
        z = PDF_PAGE_W / pg.rect.width
        pm = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
        imgs.append(Image.frombytes("RGB", (pm.width, pm.height), pm.samples))
    doc.close()
    total_h = sum(i.height for i in imgs) + PDF_GAP*(len(imgs)+1)
    canvas = Image.new("RGB", (W, max(total_h, H)), PDF_BG); y = PDF_GAP
    for im in imgs:
        canvas.paste(im, ((W-im.width)//2, y)); y += im.height + PDF_GAP
    strip = BUILD / f"strip_{Path(pdf_name).stem}.png"; canvas.save(strip)
    _STRIP_CACHE[pdf_name] = (strip, canvas.height)
    return _STRIP_CACHE[pdf_name]

vo = {v["scene"]: v for v in json.load(open(ROOT/"voiceover.json", encoding="utf-8"))}
def vd(s): return vo[s]["dur"]

# scene plan: (id, label, source_spec, lead, tail)
# source_spec: ("card",png) | ("still",png) | ("pdf",clip,maxlen) | ("app",start,segend,"start|tail")
def _dur_of(path):
    out = subprocess.run([FF,"-i",str(path)], capture_output=True, text=True).stderr
    for ln in out.splitlines():
        if "Duration:" in ln:
            h,m,s = ln.split("Duration:")[1].split(",")[0].strip().split(":")
            return int(h)*3600+int(m)*60+float(s)
    return 0.0

# Auto-derive the webm time of each scene mark from scene_timings.json.
# The recording's marks are relative to a T0 set a few seconds after capture
# began; OFFSET recovers that preamble from the known video duration.
_marks = {m["scene"]: m["t"] for m in json.load(open(ROOT/"scene_timings.json", encoding="utf-8"))}
_appdur = _dur_of(APP)
OFFSET = round(_appdur - (_marks["END"] + 1.5), 2)   # 1.5s = final hold after END mark
APPSEG = {k: round(v + OFFSET, 2) for k, v in _marks.items()}
print(f"app duration {_appdur:.2f}s  OFFSET {OFFSET:.2f}s  marks: {sorted(_marks)}")

PLAN = [
 ("S1","",                          ("card", CARDS/"title.png"), 0.6, 0.9),
 ("S2","Identity · 3 languages",    ("app", APPSEG["S2"], APPSEG["S3"], "start"), 0.5, 0.8),
 ("S3","Books, read automatically", ("app", APPSEG["S3"], APPSEG["S4"], "start"), 0.5, 0.8),
 ("S4","Photograph bills & invoices",("app", APPSEG["S4"], APPSEG["S5"], "tail"), 0.5, 0.8),
 ("S5","Ask in your language, cited",("app", APPSEG["S5"], APPSEG["S6"], "tail"), 0.5, 0.8),
 ("S6","Schemes & GST, reconciled", ("app", APPSEG["S6"], APPSEG["S6B"], "tail"), 0.5, 0.8),
 ("S6B","Ask for your bank file",   ("app", APPSEG["S6B"], APPSEG["S7"], "tail"), 0.5, 0.8),
 ("S7","Close the month — audit",   ("app", APPSEG["S7"], APPSEG["S8"], "start"), 0.5, 0.8),
 ("S8","One-time code · simulated", ("app", APPSEG["S8"], APPSEG["S9"], "tail"), 0.5, 0.8),
 ("S9","Insights",                  ("app", APPSEG["S9"], APPSEG["S10"], "start"), 0.5, 0.8),
 ("S10","Intelligence: the maths",  ("app", APPSEG["S10"], APPSEG["S11"], "start"), 0.5, 0.8),
 ("S11","Scheme fit & readiness",   ("app", APPSEG["S11"], APPSEG["S12"], "tail"), 0.5, 0.8),
 ("S12","Plan, trace & memory",     ("app", APPSEG["S12"], APPSEG["S13"], "start"), 0.5, 0.8),
 ("S13","Documents generated, for real", ("app", APPSEG["S13"], APPSEG["END"], "start"), 0.5, 0.8),
 ("SBANKEVAL","How the bank evaluates · what the nation gains", ("card", CARDS/"bankeval.png"), 0.6, 1.0),
 ("S14","Business profile (PDF)",   ("pdf", "business_profile.pdf"), 0.5, 0.8),
 ("S15","Credit summary (PDF)",     ("pdf", "credit_summary.pdf"), 0.5, 0.8),
 ("S16","GST summary (PDF)",        ("pdf", "gst_summary.pdf"), 0.5, 0.8),
 ("S17","Monthly report (PDF)",     ("pdf", "monthly_report.pdf"), 0.5, 0.8),
 ("S18","The sealed bank file — how a bank lends", ("pdf", "bank_ready_pack.pdf"), 0.5, 0.8),
 ("S19","Verified & unchanged",     ("still", CARDS/"verify.png"), 0.5, 0.9),
 ("SIMPACT1","When the friction falls", ("card", CARDS/"impact1.png"), 0.6, 1.0),
 ("SIMPACT2","The multiplier",      ("card", CARDS/"impact2.png"), 0.6, 1.0),
 ("S20","",                         ("card", CARDS/"closing.png"), 0.6, 1.2),
]

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("FFMPEG ERR:", " ".join(str(c) for c in cmd)[:160]); print(r.stderr[-800:])
    return r.returncode == 0

def esc(t):  # drawtext escaping
    return t.replace("\\","\\\\").replace(":","\\:").replace("'","\u2019").replace(",","\\,")

vids, auds, srt, tline = [], [], [], 0.0
def ts(t):
    h=int(t//3600);m=int(t%3600//60);s=int(t%60);ms=int(round((t-int(t))*1000));return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

for i,(sid,label,src,lead,tail) in enumerate(PLAN):
    dur = round(lead + vd(sid) + tail, 2)
    vout = BUILD/f"v{i:02d}.mp4"
    kind = src[0]
    # --- video ---
    fade = f"fade=t=in:st=0:d=0.4,fade=t=out:st={dur-0.4}:d=0.4"
    draw = ""
    if label:
        draw = (f",drawtext=fontfile='{FONT}':text='{esc(label)}':x=72:y=H-250:fontsize=34:"
                f"fontcolor=white:box=1:boxcolor=0x0b6b66dd:boxborderw=18:"
                f"enable='between(t,0.5,{dur-0.6})'")
    if kind == "card" or kind == "still":
        png = src[1]
        # gentle push-in via zoompan
        vf = (f"scale={W*1.08:.0f}:-1,zoompan=z='min(zoom+0.0006,1.08)':d={int(dur*FPS)}:"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS},{fade}{draw}")
        ok = run([FF,"-y","-loop","1","-i",str(png),"-t",f"{dur}","-vf",vf,
                  "-c:v","libx264","-pix_fmt","yuv420p","-crf","20","-r",str(FPS),str(vout)])
    elif kind == "pdf":
        pdf_name = src[1]
        strip, strip_h = _pdf_strip(pdf_name)
        pan = max(strip_h - H, 1)
        # crop y animates 0..pan over the WHOLE scene -> slow, readable, completes at end
        vf = (f"crop={W}:{H}:0:'min({pan}\\,(t/{dur})*{pan})',format=yuv420p,{fade}{draw}")
        ok = run([FF,"-y","-loop","1","-i",str(strip),"-t",f"{dur:.2f}","-vf",vf,
                  "-c:v","libx264","-pix_fmt","yuv420p","-crf","20","-r",str(FPS),str(vout)])
    else:  # app
        start, segend, mode = src[1], src[2], src[3]
        avail = max(segend - start, 0.5)
        if mode == "tail":
            start = max(segend - dur, start) if (segend - start) > dur else start
        take = min(dur, segend - start)
        vf = f"scale={W}:{H},{fade}{draw}"
        extra = dur - take
        tp = f",tpad=stop_mode=clone:stop_duration={extra:.2f}" if extra > 0.05 else ""
        # -ss/-t BEFORE -i trim the input; tpad then clones the last frame to fill;
        # output -t dur caps to the exact scene length so A/V/subtitles stay in sync.
        ok = run([FF,"-y","-ss",f"{start:.2f}","-t",f"{take:.2f}","-i",str(APP),"-vf",vf+tp,
                  "-t",f"{dur:.2f}","-c:v","libx264","-pix_fmt","yuv420p","-crf","20","-r",str(FPS),str(vout)])
    vids.append(vout)
    # --- audio: lead silence + VO + tail silence = dur ---
    aout = BUILD/f"a{i:02d}.m4a"
    run([FF,"-y","-i",str(VO/vo[sid]["file"]),
         "-af",f"adelay={int(lead*1000)}|{int(lead*1000)},apad=whole_dur={dur}",
         "-c:a","aac","-b:a","160k",str(aout)])
    auds.append(aout)
    # subtitles aligned to final timeline
    srt.append(f"{i+1}\n{ts(tline+lead)} --> {ts(tline+lead+vd(sid))}\n{vo[sid]['text']}\n")
    tline += dur

# concat video and audio
(BUILD/"vlist.txt").write_text("".join(f"file '{v.as_posix()}'\n" for v in vids), encoding="utf-8")
(BUILD/"alist.txt").write_text("".join(f"file '{a.as_posix()}'\n" for a in auds), encoding="utf-8")
raw = FINAL/"demo_raw_no_narration.mp4"
voaud = BUILD/"vo_track.m4a"
run([FF,"-y","-f","concat","-safe","0","-i",str(BUILD/"vlist.txt"),"-c","copy",str(raw)])
run([FF,"-y","-f","concat","-safe","0","-i",str(BUILD/"alist.txt"),"-c","copy",str(voaud)])

# soft music bed (gentle low pad), total length = tline
music = BUILD/"bed.m4a"
run([FF,"-y","-f","lavfi","-i",f"sine=frequency=110:duration={tline:.1f}",
     "-f","lavfi","-i",f"sine=frequency=165:duration={tline:.1f}",
     "-filter_complex","[0:a]volume=0.5[a];[1:a]volume=0.32[b];[a][b]amix=inputs=2,"
     "tremolo=f=0.18:d=0.4,lowpass=f=320,volume=0.10[m]","-map","[m]","-c:a","aac","-b:a","128k",str(music)])

# mix VO + music
mix = BUILD/"mix.m4a"
run([FF,"-y","-i",str(voaud),"-i",str(music),
     "-filter_complex","[0:a]volume=1.0[v];[1:a]volume=0.22[m];[v][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
     "-map","[a]","-c:a","aac","-b:a","192k",str(mix)])

# burn subtitles. Write a real .ass with explicit PlayRes so the font size is
# deterministic at 1080p (an .srt is scaled against a 384x288 default and comes out huge).
srt_path = BUILD/"final.srt"; srt_path.write_text("\n".join(srt), encoding="utf-8")

def ass_ts(t):
    h=int(t//3600);m=int(t%3600//60);s=int(t%60);cs=int(round((t-int(t))*100))
    if cs==100: cs=0; s+=1
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"

ass = ["[Script Info]","ScriptType: v4.00+","PlayResX: 1920","PlayResY: 1080","WrapStyle: 0","ScaledBorderAndShadow: yes","",
       "[V4+ Styles]",
       "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
       "Style: Main,Arial,42,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,3,3,0,2,220,220,56,1","",
       "[Events]","Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"]
_t = 0.0
for (sid,label,src,lead,tail) in PLAN:
    _d = round(lead + vd(sid) + tail, 2)
    txt = vo[sid]["text"].replace("\n"," ")
    ass.append(f"Dialogue: 0,{ass_ts(_t+lead)},{ass_ts(_t+lead+vd(sid))},Main,,0,0,0,,{txt}")
    _t += _d
(BUILD/"subs.ass").write_text("\n".join(ass), encoding="utf-8")

final = FINAL/"SaralcreditAI_Demo.mp4"
# No burned subtitles (per request): copy the edited video and attach the mixed audio.
ok = subprocess.run([FF,"-y","-i",str(raw.resolve()),"-i",str(mix.resolve()),
     "-map","0:v","-map","1:a","-c:v","copy","-c:a","aac","-b:a","192k",
     "-shortest",str(final.resolve())], capture_output=True, text=True)
if ok.returncode!=0: print("FINAL ERR:\n", ok.stderr[-1000:])

# remove any previously-delivered sidecar subtitle file so the deliverable has none
old_srt = FINAL/"SaralcreditAI_Demo.srt"
if old_srt.exists(): old_srt.unlink()
print(f"\ntimeline total ~{tline:.1f}s")
print("raw   ->", raw, raw.exists())
print("final ->", final, final.exists(), (final.stat().st_size if final.exists() else 0), "bytes")
