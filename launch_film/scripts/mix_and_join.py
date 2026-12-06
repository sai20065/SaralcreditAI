"""
Mix VO + score + SFX into Part1 and Part2, then join into a 5-minute master.
"""
import subprocess
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
FFMPEG = r"C:\Users\saivikas\AppData\Roaming\Python\Python314\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"

OUTPUT = BASE / "output"
VO_DIR = BASE / "assets" / "vo"
MUSIC_DIR = BASE / "assets" / "audio"

PART1_VIDEO = OUTPUT / "part1_full.mp4"
PART2_VIDEO = OUTPUT / "part2_full.mp4"
SCORE = MUSIC_DIR / "score.wav"
SFX = MUSIC_DIR / "sfx.wav"

# Load VO timings
timings_path = VO_DIR / "voTimings.json"
with open(timings_path) as f:
    vo_timings = json.load(f)

def build_vo_concat(part_num, output_path):
    """Build a VO track for one part by concatenating clips with silence gaps."""
    if part_num == 1:
        seq_range = range(1, 7)  # SEQ 1-6
        part_offset = 0
    else:
        seq_range = range(7, 15)  # SEQ 7-14
        part_offset = 150  # 150s = Part 1 duration

    # Collect all VO files for this part in order
    vo_files = []
    for key, timing in sorted(vo_timings.items()):
        seq_num = int(key.split('_')[0].replace('seq', ''))
        if seq_num in seq_range:
            vo_path = VO_DIR / timing['file']
            if vo_path.exists():
                vo_files.append(str(vo_path))

    if not vo_files:
        print(f"  No VO files for Part {part_num}")
        return None

    # Create a concat list
    concat_list = OUTPUT / f"vo_concat_p{part_num}.txt"
    with open(concat_list, 'w') as f:
        for vf in vo_files:
            f.write(f"file '{Path(vf).as_posix()}'\n")

    # Concat all VO clips into one track
    cmd = [
        FFMPEG, '-y',
        '-f', 'concat', '-safe', '0',
        '-i', str(concat_list),
        '-c:a', 'libmp3lame', '-b:a', '192k',
        str(output_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        print(f"  VO concat failed: {result.stderr[-500:]}")
        return None
    concat_list.unlink(missing_ok=True)
    return output_path


def mix_part(part_num, video_path, output_path):
    """Mix video + score + sfx + vo into final part."""
    vo_track = OUTPUT / f"vo_part{part_num}.mp3"
    build_vo_concat(part_num, vo_track)

    # Trim score/sfx for this part
    if part_num == 1:
        ss, duration = 0, 150
    else:
        ss, duration = 150, 150

    inputs = ['-i', str(video_path)]
    filter_parts = []
    audio_inputs = []

    # Score stem (at 18% volume)
    if SCORE.exists():
        inputs += ['-ss', str(ss), '-t', str(duration), '-i', str(SCORE)]
        filter_parts.append(f'[1:a]volume=0.18[score]')
        audio_inputs.append('[score]')

    # SFX stem (at 30% volume)
    if SFX.exists():
        inputs += ['-ss', str(ss), '-t', str(duration), '-i', str(SFX)]
        idx = len(audio_inputs) + 1
        filter_parts.append(f'[{idx}:a]volume=0.30[sfx]')
        audio_inputs.append('[sfx]')

    # VO track (at 100% volume)
    if vo_track.exists():
        inputs += ['-i', str(vo_track)]
        idx = len(audio_inputs) + 1
        filter_parts.append(f'[{idx}:a]volume=1.0[vo]')
        audio_inputs.append('[vo]')

    if not audio_inputs:
        # No audio, just copy video
        import shutil
        shutil.copy2(video_path, output_path)
        return

    # Build amix filter
    mix_inputs = ''.join(audio_inputs)
    filter_parts.append(f'{mix_inputs}amix=inputs={len(audio_inputs)}:duration=shortest:dropout_transition=2[aout]')
    filter_complex = ';'.join(filter_parts)

    cmd = [
        FFMPEG, '-y',
        *inputs,
        '-filter_complex', filter_complex,
        '-map', '0:v', '-map', '[aout]',
        '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
        '-shortest',
        str(output_path),
    ]
    print(f"  Mixing Part {part_num}...")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        print(f"  Mix failed: {result.stderr[-1000:]}")
        import shutil
        shutil.copy2(video_path, output_path)
        print(f"  Fell back to video-only")
    else:
        print(f"  Mixed: {output_path}")

    # Clean up
    vo_track.unlink(missing_ok=True)


def join_parts(part1, part2, output):
    """Join two parts into a 5-minute master."""
    concat_list = OUTPUT / "parts_concat.txt"
    with open(concat_list, 'w') as f:
        f.write(f"file '{part1.as_posix()}'\n")
        f.write(f"file '{part2.as_posix()}'\n")

    cmd = [
        FFMPEG, '-y',
        '-f', 'concat', '-safe', '0',
        '-i', str(concat_list),
        '-c', 'copy',
        str(output),
    ]
    print("Joining parts...")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    concat_list.unlink(missing_ok=True)
    if result.returncode != 0:
        print(f"  Join failed: {result.stderr[-500:]}")
    else:
        print(f"  Master: {output}")


def probe_duration(path):
    ffprobe = FFMPEG.replace('ffmpeg-win', 'ffprobe-win') if 'ffprobe' not in FFMPEG else FFMPEG
    ffprobe = FFMPEG.replace('ffmpeg', 'ffprobe')
    try:
        r = subprocess.run(
            [ffprobe, '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'default=noprint_wrappers=1:nokey=1', str(path)],
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode == 0:
            dur = float(r.stdout.strip())
            return f"{int(dur//60)}:{int(dur%60):02d}"
    except Exception:
        pass
    return "unknown"


if __name__ == "__main__":
    part1_mixed = OUTPUT / "saralcreditai_part1.mp4"
    part2_mixed = OUTPUT / "saralcreditai_part2.mp4"
    master = OUTPUT / "saralcreditai_full.mp4"

    mix_part(1, PART1_VIDEO, part1_mixed)
    mix_part(2, PART2_VIDEO, part2_mixed)
    join_parts(part1_mixed, part2_mixed, master)

    print("\n=== Final Output ===")
    for f in [part1_mixed, part2_mixed, master]:
        if f.exists():
            size = f.stat().st_size / (1024 * 1024)
            dur = probe_duration(f)
            print(f"  {f.name}: {size:.1f} MB, {dur}")
