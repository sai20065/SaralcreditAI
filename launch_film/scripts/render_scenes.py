"""
Render each HTML scene to PNG stills and MP4 clips using Playwright.
Run:  python -I scripts/render_scenes.py
From:  D:\param shavak\project KS\launch_film
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

SCENES_DIR = Path(__file__).resolve().parent.parent / "scenes"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
STILLS_DIR = OUTPUT_DIR / "stills"
CLIPS_DIR = OUTPUT_DIR / "clips"

VIEWPORT = {"width": 1920, "height": 1080}

# (filename, wait_before_screenshot_ms, record_duration_s)
SCENE_LIST = [
    # Act 1 — The Problem
    ("act1_scene1_cold_open.html",       2500, 4),
    ("act1_scene3_cost_cards.html",       4500, 6),
    ("act1_scene4_five_walls.html",       6000, 7),
    ("act1_scene5_what_failed.html",      5500, 7),
    ("act1_scene6_question.html",         6000, 7),
    ("act1_scene7_logo_reveal.html",      5000, 6),
    # Act 2 — The Product
    ("act2_scene1_architecture.html",     4000, 5),
    ("act2_scene2_speak_snap.html",       5500, 7),
    ("act2_scene3_scheme_discovery.html", 4000, 5),
    ("act2_scene4_documents.html",        4000, 5),
    ("act2_scene5_virtual_ca.html",       5000, 6),
    ("act2_scene6_intelligence.html",     3000, 4),
    ("act2_scene7_bank_view.html",        5000, 6),
    ("act2_scene8_bank_file_encryption.html", 11000, 12),
    ("act2_scene9_bank_ready_anatomy.html",   14500, 16),
    ("act2_scene8_numbers.html",          3500, 5),
    # Act 3 — The Story
    ("act3_scene2_gtm_ladder.html",       6600, 8),
    ("act3_scene3_viksit_bharat.html",    8300, 10),
    ("act3_scene4_india_map.html",        5000, 6),
    ("act3_scene5_translator.html",       14000, 15),
]


def render_still(page, html_path: Path, out_path: Path, wait_ms: int):
    page.goto(f"file:///{html_path.as_posix()}")
    page.wait_for_timeout(wait_ms)
    page.screenshot(path=str(out_path), type="png")
    print(f"  still: {out_path.name}")


def render_clip(page, context, html_path: Path, out_path: Path, duration_s: int):
    """Record the animation as a webm clip via Playwright's video recording."""
    # Playwright records to webm; we convert to mp4 later with moviepy
    video_dir = CLIPS_DIR / "raw"
    video_dir.mkdir(parents=True, exist_ok=True)

    # Create a new context with video recording
    rec_context = context.browser.new_context(
        viewport=VIEWPORT,
        record_video_dir=str(video_dir),
        record_video_size=VIEWPORT,
    )
    rec_page = rec_context.new_page()
    rec_page.goto(f"file:///{html_path.as_posix()}")
    rec_page.wait_for_timeout(duration_s * 1000)
    rec_page.close()
    rec_context.close()

    # Find the latest webm in the video dir
    webms = sorted(video_dir.glob("*.webm"), key=lambda f: f.stat().st_mtime, reverse=True)
    if webms:
        target = out_path.with_suffix(".webm")
        webms[0].rename(target)
        print(f"  clip:  {target.name} ({duration_s}s)")
    else:
        print(f"  clip:  FAILED for {html_path.name}")


def main():
    STILLS_DIR.mkdir(parents=True, exist_ok=True)
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)

    stills_only = "--stills-only" in sys.argv
    clips_only = "--clips-only" in sys.argv
    single = None
    for arg in sys.argv[1:]:
        if not arg.startswith("--"):
            single = arg

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport=VIEWPORT)
        page = context.new_page()

        for filename, wait_ms, duration_s in SCENE_LIST:
            if single and single not in filename:
                continue

            html_path = SCENES_DIR / filename
            if not html_path.exists():
                print(f"SKIP {filename} (not found)")
                continue

            stem = html_path.stem
            print(f"\n--- {filename} ---")

            if not clips_only:
                render_still(page, html_path, STILLS_DIR / f"{stem}.png", wait_ms)

            if not stills_only:
                render_clip(page, context, html_path, CLIPS_DIR / stem, duration_s)

        page.close()
        context.close()
        browser.close()

    print(f"\nDone. Stills in {STILLS_DIR}, clips in {CLIPS_DIR}")


if __name__ == "__main__":
    main()
