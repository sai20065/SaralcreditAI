#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render real generated PDFs into slow vertical-pan 1920x1080 clips so the
viewer can read every page (brief Phase 4: open the PDF and scroll slowly)."""
import sys, subprocess
from pathlib import Path
import pymupdf, imageio_ffmpeg
from PIL import Image

PDFS = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/13_Generated_PDF_Reports")
CLIPS = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/14_Demo_Recording/clips")
TMP = Path(r"d:/param shavak/project KS/DEMO_COMPANY_DOCUMENTATION/14_Demo_Recording/_pdftmp")
CLIPS.mkdir(parents=True, exist_ok=True); TMP.mkdir(parents=True, exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()
W, H = 1920, 1080
BG = (10, 26, 31)      # app paper dark
PAGE_W = 900
GAP = 36
FPS = 30

def build(pdf_name, out_name, seconds):
    doc = pymupdf.open(PDFS / pdf_name)
    imgs = []
    for pg in doc:
        zoom = PAGE_W / pg.rect.width
        pm = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        im = Image.frombytes("RGB", (pm.width, pm.height), pm.samples)
        imgs.append(im)
    doc.close()
    total_h = sum(i.height for i in imgs) + GAP*(len(imgs)+1)
    canvas = Image.new("RGB", (W, max(total_h, H)), BG)
    y = GAP
    for im in imgs:
        # subtle white page with shadow feel: paste centered
        x = (W - im.width)//2
        canvas.paste(im, (x, y))
        y += im.height + GAP
    strip = TMP / f"{out_name}.png"
    canvas.save(strip)
    pan = max(canvas.height - H, 1)
    # ffmpeg: animate crop y from 0..pan over `seconds`, hold if short
    n = int(seconds*FPS)
    vf = (f"crop={W}:{H}:0:'min({pan}\\,(t/{seconds})*{pan})',format=yuv420p")
    out = CLIPS / f"{out_name}.mp4"
    cmd = [FF, "-y", "-loop", "1", "-i", str(strip), "-t", f"{seconds}",
           "-vf", vf, "-r", str(FPS), "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-crf", "20", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    ok = out.exists() and out.stat().st_size > 0
    print(f"{out_name}: pages={len(imgs)} strip_h={canvas.height} -> {'OK' if ok else 'FAIL'} ({seconds}s)")
    if not ok: print(r.stderr[-600:])
    return out

if __name__ == "__main__":
    build("business_profile.pdf", "pdf_business_profile", 10.0)
    build("bank_ready_pack.pdf",  "pdf_bank_file", 12.0)
    build("credit_summary.pdf",   "pdf_credit_summary", 9.0)
    build("gst_summary.pdf",      "pdf_gst_summary", 9.0)
    build("monthly_report.pdf",   "pdf_monthly_report", 9.0)
    print("done")
