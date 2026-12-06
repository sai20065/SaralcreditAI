"""
Synthesise a minimal ambient music track for the launch film.
No external samples or licensing needed — pure waveform generation.
"""
import numpy as np
from pathlib import Path

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "audio"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

SR = 44100

def sine(freq, duration, sr=SR):
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    return np.sin(2 * np.pi * freq * t)

def envelope(signal, attack=0.3, release=0.5):
    n = len(signal)
    env = np.ones(n)
    att_samples = int(attack * SR)
    rel_samples = int(release * SR)
    if att_samples > 0:
        env[:att_samples] = np.linspace(0, 1, att_samples)
    if rel_samples > 0:
        env[-rel_samples:] = np.linspace(1, 0, rel_samples)
    return signal * env

def pad_chord(freqs, duration, detune=0.5):
    out = np.zeros(int(SR * duration))
    for f in freqs:
        out += sine(f, duration) * 0.15
        out += sine(f * (1 + detune/100), duration) * 0.08
        out += sine(f * (1 - detune/100), duration) * 0.08
    return envelope(out, attack=1.0, release=1.5)

def sub_bass(freq, duration):
    t = np.linspace(0, duration, int(SR * duration), endpoint=False)
    return envelope(np.sin(2 * np.pi * freq * t) * 0.2, attack=0.5, release=0.8)

def noise_texture(duration, level=0.01):
    n = int(SR * duration)
    noise = np.random.randn(n) * level
    from scipy.signal import butter, sosfilt
    sos = butter(4, 2000, btype='low', fs=SR, output='sos')
    return sosfilt(sos, noise)

def build_track():
    total_duration = 330  # 5:30

    track = np.zeros(int(SR * total_duration))

    # Chord progression (Cm → Eb → Ab → Fm, cinematic minor feel)
    chords = [
        [130.81, 155.56, 196.00],  # Cm
        [155.56, 196.00, 233.08],  # Eb
        [207.65, 261.63, 311.13],  # Ab
        [174.61, 220.00, 261.63],  # Fm
    ]

    # Act 1 (0:00-2:00): Darker, tension-building
    for i in range(15):
        chord = chords[i % 4]
        start = int(i * 8 * SR)
        segment = pad_chord(chord, 8.0) * 0.4
        end = start + len(segment)
        if end <= len(track):
            track[start:end] += segment

    # Act 2 (2:00-4:00): Brighter, more energy
    for i in range(15):
        chord = chords[i % 4]
        # Raise octave for brightness
        bright_chord = [f * 2 for f in chord]
        start = int((120 + i * 8) * SR)
        segment = pad_chord(bright_chord, 8.0) * 0.35
        end = start + len(segment)
        if end <= len(track):
            track[start:end] += segment

    # Act 3 (4:00-5:30): Emotional, resolving
    resolve_chords = [
        [196.00, 246.94, 293.66],  # G
        [174.61, 220.00, 261.63],  # Fm
        [155.56, 196.00, 233.08],  # Eb
        [130.81, 164.81, 196.00],  # Cm (resolve)
    ]
    for i in range(12):
        chord = resolve_chords[i % 4]
        start = int((240 + i * 7.5) * SR)
        segment = pad_chord(chord, 7.5) * 0.45
        end = start + len(segment)
        if end <= len(track):
            track[start:end] += segment

    # Sub-bass throughout
    for i in range(int(total_duration / 4)):
        bass_freq = [65.41, 77.78, 103.83, 87.31][i % 4]
        start = int(i * 4 * SR)
        seg = sub_bass(bass_freq, 4.0) * 0.5
        end = start + len(seg)
        if end <= len(track):
            track[start:end] += seg

    # Noise texture
    track += noise_texture(total_duration, level=0.008)

    # Transition hits at act boundaries
    for t_sec in [0, 120, 240]:
        idx = int(t_sec * SR)
        hit_dur = 2.0
        hit = envelope(sine(80, hit_dur) * 0.3 + sine(160, hit_dur) * 0.1,
                      attack=0.01, release=1.5)
        end = idx + len(hit)
        if end <= len(track):
            track[idx:end] += hit

    # Logo reveal moment (around scene 7, ~1:40)
    logo_t = int(100 * SR)
    shimmer = envelope(
        sine(523.25, 3.0) * 0.08 + sine(659.25, 3.0) * 0.06 + sine(783.99, 3.0) * 0.04,
        attack=0.1, release=2.0
    )
    track[logo_t:logo_t+len(shimmer)] += shimmer

    # Final fade out
    fade_len = int(5 * SR)
    track[-fade_len:] *= np.linspace(1, 0, fade_len)

    # Normalize
    peak = np.max(np.abs(track))
    if peak > 0:
        track = track / peak * 0.85

    # Convert to 16-bit
    track_16 = (track * 32767).astype(np.int16)

    # Write WAV
    import wave
    out_path = OUTPUT_DIR / "ambient_track.wav"
    with wave.open(str(out_path), 'w') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(track_16.tobytes())

    print(f"Wrote {out_path} ({total_duration}s, {SR}Hz, mono)")
    return out_path

if __name__ == "__main__":
    build_track()
