"""
Assemble the clubbed SaralcreditAI launch film: product demo with the economic,
Bhashini, bank and Viksit Bharat argument interleaved as consequence cards.

Timing is VO-driven: each beat lasts as long as its narration line (plus a small
tail), never a fixed frame count. Visuals shorter than their line hold on the last
frame rather than looping, so nothing stutters.

Run:  python scripts/assemble_v2.py
Out:  output/saralcreditai_launch_film_v2.mp4
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Windows pipes default to cp1252, which cannot encode the arrows in the progress output.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from moviepy import (AudioFileClip, CompositeAudioClip, VideoFileClip,
                     concatenate_videoclips)

BASE = Path(__file__).resolve().parent.parent
REC = BASE / "assets" / "recordings"
CLIPS = BASE / "output" / "clips"
CARDS = CLIPS / "cards"
VO = BASE / "assets" / "vo" / "v2"
TIMINGS = json.loads((BASE / "assets" / "vo" / "voTimings_v2.json").read_text("utf-8"))
MUSIC = BASE / "assets" / "audio" / "score.wav"
OUT = BASE / "output" / "saralcreditai_launch_film_v2.mp4"

W, H, FPS = 1920, 1080, 30
TAIL = 0.45           # breath after each narration line
CARD_S = 3.0          # consequence-card stinger length
MUSIC_GAIN = 0.16     # score sits under the voice
VO_GAIN = 1.0


# (vo_id | None, source_kind, name)
#   kind "rec"   → assets/recordings/<name>.webm   (real app capture)
#   kind "scene" → output/clips/<name>.webm        (motion-graphics scene)
#   kind "card"  → output/clips/cards/<name>.webm  (consequence stinger, fixed 3s, no VO)
TIMELINE: list[tuple[str | None, str, str]] = [
    # ---- ACT 1 · the invisible economy ----
    ("a1_01", "scene", "act1_scene1_cold_open"),
    ("a1_02", "scene", "act1_scene1_cold_open"),
    ("a1_03", "scene", "act1_scene3_cost_cards"),
    ("a1_04", "scene", "act1_scene3_cost_cards"),
    ("a1_05", "scene", "act1_scene3_cost_cards"),
    ("a1_06", "scene", "act1_scene4_five_walls"),
    ("a1_07", "scene", "act1_scene4_five_walls"),
    ("a1_08", "scene", "act1_scene5_what_failed"),
    ("a1_09", "scene", "act1_scene6_question"),
    (None,    "scene", "act1_scene7_logo_reveal"),

    # ---- ACT 2 · the bridge, demo + consequence clubbed ----
    ("a2_01", "scene", "act2_scene1_architecture"),

    ("a2_02", "rec",   "s03_voice_bill"),
    (None,    "card",  "c01_voice_bhashini"),

    ("a2_03", "rec",   "s04_scheme_mudra"),
    (None,    "card",  "c02_mudra_bank"),

    ("a2_04", "rec",   "s05_scheme_pmegp"),
    (None,    "card",  "c03_pmegp_econ"),

    ("a2_05", "rec",   "s06_scheme_cgtmse"),
    (None,    "card",  "c04_cgtmse_bank"),

    ("a2_06", "rec",   "s07_scheme_vishwakarma"),
    (None,    "card",  "c05_hindi_bhashini"),

    ("a2_07", "rec",   "s08_scheme_standup"),
    (None,    "card",  "c06_women_econ"),

    (None,    "rec",   "s09_scheme_svanidhi"),
    (None,    "card",  "c07_svanidhi_gtm"),

    ("a2_08", "rec",   "s10_fit_checker"),
    (None,    "card",  "c08_fit_bank"),

    ("a2_09", "rec",   "s11_dpr"),
    (None,    "card",  "c09_dpr_bank"),

    (None,    "rec",   "s12_loan_app"),
    (None,    "card",  "c10_loanapp_bank"),

    ("a2_10", "rec",   "s13_pdf_picker"),
    (None,    "card",  "c11_pdfs_econ"),

    ("a2_11", "rec",   "s14_close_month"),
    (None,    "card",  "c12_closemonth_bank"),

    ("a2_12", "rec",   "s16_intelligence"),
    (None,    "card",  "c13_intel_bank"),

    ("a2_13", "scene", "act2_scene8_bank_file_encryption"),
    (None,    "card",  "c14_seal_bank"),

    ("a2_14", "scene", "act2_scene9_bank_ready_anatomy"),
    (None,    "card",  "c15_brp_bank"),

    ("a2_15", "rec",   "s18_trilingual"),
    (None,    "card",  "c16_trilingual_bhashini"),

    # ---- ACT 3 · what changes ----
    ("a3_01", "scene", "act2_scene8_numbers"),
    ("a3_02", "scene", "act3_scene2_gtm_ladder"),
    ("a3_03", "scene", "act3_scene2_gtm_ladder"),
    ("a3_04", "scene", "act3_scene3_viksit_bharat"),
    ("a3_05", "scene", "act3_scene3_viksit_bharat"),
    ("a3_06", "scene", "act3_scene5_translator"),
]

SRC_DIR = {"rec": REC, "scene": CLIPS, "card": CARDS}


def fit(clip: VideoFileClip, want: float):
    """Make a clip exactly `want` seconds: trim if long, hold the last frame if short."""
    if clip.duration >= want:
        return clip.subclipped(0, want)
    hold = clip.to_ImageClip(t=max(0.0, clip.duration - 1.0 / FPS)).with_duration(want - clip.duration)
    return concatenate_videoclips([clip, hold.with_fps(FPS)])


def merge_runs(timeline):
    """Collapse consecutive rows that use the same clip into one segment.

    Without this, a clip re-used for two narration lines replays from t=0 and its
    animation restarts, so the payoff (a verdict banner, the last stat card) never lands.
    Returns (kind, name, [vo_id, ...]) with Nones preserved for silent beats.
    """
    runs: list[tuple[str, str, list[str | None]]] = []
    for vo_id, kind, name in timeline:
        if runs and runs[-1][0] == kind and runs[-1][1] == name:
            runs[-1][2].append(vo_id)
        else:
            runs.append((kind, name, [vo_id]))
    return runs


def main() -> None:
    segments, audio_bits, t = [], [], 0.0
    missing: list[str] = []

    for kind, name, vo_ids in merge_runs(TIMELINE):
        src = SRC_DIR[kind] / f"{name}.webm"
        if not src.exists():
            missing.append(str(src))
            continue

        raw = VideoFileClip(str(src), audio=False).resized((W, H))

        spoken = sum(TIMINGS.get(v, 4.0) + TAIL for v in vo_ids if v)
        silent = sum(4.0 for v in vo_ids if not v)
        if kind == "card":
            want = CARD_S * len(vo_ids)
        else:
            want = spoken + silent
            # never cut a motion-graphics animation short of its own length
            if kind == "scene":
                want = max(want, raw.duration)

        segments.append(fit(raw, want))

        # lay each narration line back to back inside this segment
        at = t
        for v in vo_ids:
            if v:
                p = VO / f"{v}.mp3"
                if p.exists():
                    audio_bits.append(AudioFileClip(str(p)).with_start(at))
                    at += TIMINGS.get(v, 4.0) + TAIL
                else:
                    missing.append(str(p))
            else:
                at += CARD_S if kind == "card" else 4.0

        t += want
        print(f"  {t:7.2f}s  {kind:<5} {name:<36} {want:5.2f}s  {','.join(v or '-' for v in vo_ids)}")

    if missing:
        print("\nMISSING (skipped):")
        for m in missing:
            print("  ", m)
    if not segments:
        raise SystemExit("nothing to assemble")

    video = concatenate_videoclips(segments, method="compose").with_fps(FPS)
    total = video.duration
    print(f"\nvideo: {total:.1f}s ({total/60:.2f} min)")

    tracks = [a.with_volume_scaled(VO_GAIN) for a in audio_bits]
    if MUSIC.exists():
        bed = AudioFileClip(str(MUSIC))
        loops = []
        at = 0.0
        while at < total:
            take = min(bed.duration, total - at)
            loops.append(bed.subclipped(0, take).with_start(at))
            at += take
        score = CompositeAudioClip(loops).with_volume_scaled(MUSIC_GAIN)
        tracks.insert(0, score)
    else:
        print("note: no score.wav — narration only")

    video = video.with_audio(CompositeAudioClip(tracks).with_duration(total))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    print(f"\nencoding → {OUT}")
    video.write_videofile(
        str(OUT), fps=FPS, codec="libx264", audio_codec="aac",
        preset="medium", ffmpeg_params=["-crf", "19", "-pix_fmt", "yuv420p"],
        threads=8,
    )
    print("done.")


if __name__ == "__main__":
    main()
