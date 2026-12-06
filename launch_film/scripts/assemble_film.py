"""
Assemble the full SaralcreditAI launch film from rendered webm clips + audio.
Uses moviepy 2.x API.
"""
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent.parent
CLIPS_DIR = BASE / "output" / "clips"
AUDIO_PATH = BASE / "output" / "audio" / "ambient_track.wav"
OUTPUT_PATH = BASE / "output" / "saralcreditai_launch_film.mp4"
FFMPEG = r"C:\Users\saivikas\AppData\Roaming\Python\Python314\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"

# Scene order and durations matching the locked script
SCENE_ORDER = [
    # Act 1 — The Problem (0:00 - 2:00)
    ("act1_scene1_cold_open", 4),
    ("act1_scene3_cost_cards", 6),
    ("act1_scene4_five_walls", 7),
    ("act1_scene5_what_failed", 7),
    ("act1_scene6_question", 7),
    ("act1_scene7_logo_reveal", 6),
    # Act 2 — The Product (2:00 - 4:00)
    ("act2_scene1_architecture", 5),
    ("act2_scene2_speak_snap", 7),
    ("act2_scene3_scheme_discovery", 5),
    ("act2_scene4_documents", 5),
    ("act2_scene5_virtual_ca", 6),
    ("act2_scene6_intelligence", 4),
    ("act2_scene7_bank_view", 6),
    ("act2_scene8_numbers", 5),
    # Act 3 — The Story (4:00 - 5:30)
    ("act3_scene4_india_map", 6),
    ("act3_scene5_translator", 15),
]


def find_clip(stem):
    """Find the webm clip for a scene."""
    webm = CLIPS_DIR / f"{stem}.webm"
    if webm.exists():
        return webm
    print(f"WARNING: clip not found for {stem}")
    return None


def assemble_with_ffmpeg():
    """Use ffmpeg concat demuxer to join clips, then mix audio."""
    # Build concat list
    concat_list = BASE / "output" / "concat_list.txt"
    clips = []
    for stem, _dur in SCENE_ORDER:
        clip_path = find_clip(stem)
        if clip_path:
            clips.append(clip_path)

    if not clips:
        print("No clips found!")
        return

    with open(concat_list, 'w') as f:
        for clip in clips:
            f.write(f"file '{clip.as_posix()}'\n")

    print(f"Concatenating {len(clips)} clips...")

    # Step 1: Concat all webm clips into a single video
    concat_out = BASE / "output" / "concat_video.mp4"
    cmd_concat = [
        FFMPEG, '-y',
        '-f', 'concat', '-safe', '0',
        '-i', str(concat_list),
        '-c:v', 'libx264', '-preset', 'medium',
        '-crf', '18',
        '-pix_fmt', 'yuv420p',
        '-r', '30',
        '-vf', 'scale=1920:1080',
        str(concat_out)
    ]
    print("Running ffmpeg concat...")
    result = subprocess.run(cmd_concat, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        print(f"ffmpeg concat failed:\n{result.stderr[-2000:]}")
        return
    print(f"  Concat done: {concat_out}")

    # Step 2: Mix in the audio track
    if AUDIO_PATH.exists():
        print("Mixing audio...")
        cmd_mix = [
            FFMPEG, '-y',
            '-i', str(concat_out),
            '-i', str(AUDIO_PATH),
            '-c:v', 'copy',
            '-c:a', 'aac', '-b:a', '192k',
            '-shortest',
            '-map', '0:v:0', '-map', '1:a:0',
            str(OUTPUT_PATH)
        ]
        result = subprocess.run(cmd_mix, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            print(f"ffmpeg audio mix failed:\n{result.stderr[-2000:]}")
            # Fall back to video-only
            import shutil
            shutil.copy2(concat_out, OUTPUT_PATH)
            print("  Fell back to video-only output")
        else:
            print(f"  Audio mixed: {OUTPUT_PATH}")
    else:
        import shutil
        shutil.copy2(concat_out, OUTPUT_PATH)
        print(f"  No audio found, video-only: {OUTPUT_PATH}")

    # Cleanup intermediate
    concat_out.unlink(missing_ok=True)
    concat_list.unlink(missing_ok=True)

    # Report
    if OUTPUT_PATH.exists():
        size_mb = OUTPUT_PATH.stat().st_size / (1024 * 1024)
        print(f"\nFinal film: {OUTPUT_PATH}")
        print(f"Size: {size_mb:.1f} MB")

        # Get duration with ffprobe
        try:
            probe = subprocess.run(
                [FFMPEG.replace('ffmpeg', 'ffprobe'), '-v', 'error',
                 '-show_entries', 'format=duration',
                 '-of', 'default=noprint_wrappers=1:nokey=1',
                 str(OUTPUT_PATH)],
                capture_output=True, text=True, timeout=30
            )
            if probe.returncode == 0:
                dur = float(probe.stdout.strip())
                mins = int(dur // 60)
                secs = int(dur % 60)
                print(f"Duration: {mins}:{secs:02d}")
        except Exception:
            pass


if __name__ == "__main__":
    assemble_with_ffmpeg()
