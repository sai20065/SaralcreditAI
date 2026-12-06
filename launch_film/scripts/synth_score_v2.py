"""
synth_score_v2.py - FM-synthesis score + SFX stems for the 5-minute launch film.

Outputs (44.1 kHz, mono, 16-bit, 330 s):
    assets/audio/score.wav
    assets/audio/sfx.wav

Run from the launch_film directory:  python scripts/synth_score_v2.py
"""
import os
import time
import wave

import numpy as np
from scipy import signal

SR = 44100
DUR = 330.0
N = int(SR * DUR)
TWO_PI = 2 * np.pi
OUT_DIR = r"D:\param shavak\project KS\launch_film\assets\audio"
rng = np.random.default_rng(7)


# ----------------------------------------------------------------------------
# generic helpers
# ----------------------------------------------------------------------------
def mtof(m):
    return 440.0 * 2.0 ** ((np.asarray(m, dtype=float) - 69.0) / 12.0)


def tsec(n):
    return np.arange(n) / SR


def fm_tone(freq, dur, ratio=1.0, index=1.0, idx_tau=None, detune=0.0, vib=None):
    """carrier = sin(2*pi*fc*t + idx*sin(2*pi*fm*t)), fm = fc*ratio."""
    n = int(dur * SR)
    t = tsec(n)
    fc = freq + detune
    if idx_tau is None:
        idx = index
    else:
        idx = index * (0.4 + 0.6 * np.exp(-t / idx_tau))
    phase = TWO_PI * fc * t + idx * np.sin(TWO_PI * fc * ratio * t)
    if vib:
        rate, depth = vib  # depth = fractional frequency deviation
        phase = phase + (depth * fc / rate) * np.sin(TWO_PI * rate * t)
    return np.sin(phase)


def env_ar(n, atk, rel):
    """raised-cosine attack and release around a sustain of 1."""
    a = min(int(atk * SR), n // 2)
    r = min(int(rel * SR), n // 2)
    e = np.ones(n)
    if a > 0:
        e[:a] = 0.5 - 0.5 * np.cos(np.pi * np.arange(a) / a)
    if r > 0:
        e[n - r:] = 0.5 + 0.5 * np.cos(np.pi * np.arange(r) / r)
    return e


def place(buf, sig, t0):
    i = int(round(t0 * SR))
    if i >= len(buf) or i + len(sig) <= 0:
        return
    if i < 0:
        sig = sig[-i:]
        i = 0
    n = min(len(sig), len(buf) - i)
    buf[i:i + n] += sig[:n].astype(buf.dtype)


def peak_norm(x, peak=1.0):
    m = np.max(np.abs(x))
    return x * (peak / m) if m > 0 else x


def rms_norm_active(x, target):
    act = np.abs(x) > 1e-7
    if not act.any():
        return x
    r = np.sqrt(np.mean(x[act].astype(np.float64) ** 2))
    return x * (target / r)


def keys_env(keys):
    ts = [k[0] for k in keys]
    gs = [k[1] for k in keys]
    return np.interp(np.arange(N) / SR, ts, gs)


def keys_at(keys, t):
    return float(np.interp(t, [k[0] for k in keys], [k[1] for k in keys]))


def keys_active(keys, a, b):
    xs = np.linspace(a, b, 60)
    return np.interp(xs, [k[0] for k in keys], [k[1] for k in keys]).max() > 1e-4


def swept_bandpass(x, fc_fn, q=3.0, block=128):
    """Band-pass with a moving centre frequency (block-wise, state carried)."""
    out = np.zeros(len(x))
    zi = None
    nb = int(np.ceil(len(x) / block))
    for i in range(nb):
        a, b = i * block, min((i + 1) * block, len(x))
        fc = float(fc_fn((a + b) / 2 / SR))
        bw = fc / q
        lo = max(fc - bw / 2, 20.0)
        hi = min(fc + bw / 2, 0.45 * SR)
        if hi <= lo * 1.02:
            hi = lo * 1.05
        sos = signal.butter(2, [lo, hi], btype="band", fs=SR, output="sos")
        if zi is None:
            zi = np.zeros((sos.shape[0], 2))
        out[a:b], zi = signal.sosfilt(sos, x[a:b], zi=zi)
    return out


def write_wav(path, x):
    x = np.clip(x, -1.0, 1.0)
    pcm = (x * 32767.0).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ----------------------------------------------------------------------------
# SCORE
# ----------------------------------------------------------------------------
# Part 1: Cm -> Eb -> Ab -> Fm (MIDI)
P1 = [[48, 51, 55, 60], [51, 55, 58, 63], [56, 60, 63, 68], [53, 56, 60, 65]]
# Part 2: raised an octave, major-7th colours: Cmaj7, Ebmaj7, Abmaj7, Fmaj7
P2 = [[60, 64, 67, 71], [63, 67, 70, 74], [68, 72, 75, 79], [65, 69, 72, 76]]
ROOT_PC = [0, 3, 8, 5]
SEG = 8.0  # 8 s per chord (slow, brooding ~60 BPM feel)

# (ratio, detune Hz, index scale)  - 1:1, 2:1, 3:2 modulators, +-0.4..1.6 Hz detune
VOICES = [(1.0, -1.0, 1.0), (2.0, 0.6, 0.55), (1.5, -0.4, 0.8), (1.0, 1.6, 1.0)]


def build_segments():
    segs = []
    k, s = 0, 0.0
    while s < 150.0 - 1e-6:
        e = min(s + SEG, 150.0)
        segs.append((s, e, P1[k % 4], ROOT_PC[k % 4], 1))
        k, s = k + 1, s + SEG
    k, s = 0, 150.0
    while s < 300.0 - 1e-6:
        e = min(s + SEG, 300.0)
        j = (k + 1) % 4  # lands on Fmaj7 for the last chord before the C resolve
        segs.append((s, e, P2[j], ROOT_PC[j], 2))
        k, s = k + 1, s + SEG
    return segs


def pad_voices(midis, dur, index, nv=4, atk=1.5, rel=2.0, vib=None):
    n = int((dur + rel) * SR)
    out = np.zeros(n)
    for m in midis:
        f = float(mtof(m))
        for (ratio, det, iscale) in VOICES[:nv]:
            out += fm_tone(f, dur + rel, ratio, index * iscale, 3.0, det, vib)
    out *= env_ar(n, atk, rel)
    return out / np.sqrt(len(midis) * nv)


def render_score():
    t0 = time.time()
    mix = np.zeros(N)
    segs = build_segments()

    # gain keyframes per layer -----------------------------------------------
    K_LITE = [(0, 0), (3, .6), (22, .6), (48, .5), (100, .4), (130, .3), (134, 0), (400, 0)]
    K_FULL = [(0, 0), (40, 0), (60, .5), (88, .8), (112, 1.0), (132, 1.0), (134, 0), (150, 0),
              (152, .3), (170, .7), (238, .8), (241, 0), (279, 0), (283, .7), (300, 1.0), (302, 0)]
    K_IDX = [(0, .8), (48, .9), (88, 2.4), (112, 3.0), (134, 1.0), (150, .9), (240, .9),
             (280, 1.2), (300, 2.2)]
    K_DISS = [(0, 0), (112, 0), (116, .7), (132, .7), (134, 0)]
    K_DRONE = [(0, 0), (22, 0), (30, .5), (48, .6), (60, .8), (134, .8), (138, .06), (148, .06),
               (152, .3), (238, .3), (242, .12), (278, .12), (284, .35), (300, .5), (310, .2), (330, 0)]
    K_PULSE = [(0, 0), (22, 0), (26, .5), (60, .6), (88, 1.0), (130, 1.0), (134, 0), (168, 0),
               (171, .5), (238, .5), (241, 0), (280, 0), (283, .8), (300, 1.0), (302, 0)]
    K_SUB = [(0, 0), (48, 0), (60, .7), (88, .9), (134, .9), (136, 0), (279, 0), (284, .6),
             (300, 1.0), (301, 0)]
    K_SHIM = [(0, 0), (149.9, 0), (150, .1), (168, 1.0), (172, .4), (180, 0), (279, 0), (300, 1.0), (302, 0)]
    K_FINAL = [(0, 0), (299.8, 0), (300, 1.0), (326, .55), (330, 0)]
    K_BED = [(0, 0), (2, .03), (132, .04), (136, .008), (149, .008), (152, .03), (300, .05),
             (325, .03), (330, 0)]

    # --- pad (full chord, FM, mod index follows tension curve) ---------------
    buf = np.zeros(N, dtype=np.float32)
    for (s, e, ch, rpc, part) in segs:
        if keys_active(K_FULL, s, e + 2):
            idx = keys_at(K_IDX, s)
            place(buf, pad_voices(ch, e - s, idx, 4), s)
    mix += rms_norm_active(buf, 0.10) * keys_env(K_FULL)
    print("  pad done", round(time.time() - t0, 1))

    # --- ethereal lite pad (root + fifth, 2 voices) ---------------------------
    buf[:] = 0
    for (s, e, ch, rpc, part) in segs:
        if part == 1 and keys_active(K_LITE, s, e + 2):
            place(buf, pad_voices([ch[0], ch[2]], e - s, 0.8, 2, atk=3.0, rel=3.0), s)
    mix += rms_norm_active(buf, 0.08) * keys_env(K_LITE)

    # --- dissonance: minor 2nds against chord tones (1:52-2:14) ----------------
    buf[:] = 0
    for (s, e, ch, rpc, part) in segs:
        if part == 1 and keys_active(K_DISS, s, e + 2):
            place(buf, pad_voices([ch[0] + 1, ch[2] + 1, ch[1] - 1 + 12], e - s, 2.0, 2,
                                  atk=2.0, rel=2.5), s)
    mix += rms_norm_active(buf, 0.05) * keys_env(K_DISS)

    # --- low drone, C2 (one continuous multi-voice FM note) --------------------
    drone = np.zeros(N)
    for (ratio, det, isc) in [(1.0, -0.5, 1.0), (1.0, 0.4, 1.0), (1.5, 1.0, 0.7)]:
        drone += fm_tone(float(mtof(36)), DUR, ratio, 1.5 * isc, None, det)
    drone += 0.35 * fm_tone(float(mtof(48)), DUR, 1.0, 1.0, None, 0.3)
    mix += rms_norm_active(drone, 0.09) * keys_env(K_DRONE)
    del drone
    print("  drone done", round(time.time() - t0, 1))

    # --- pulse (soft FM thumps) + filtered-noise clicks ------------------------
    buf[:] = 0
    clicks = np.zeros(N, dtype=np.float32)

    def thump(m):
        sig = fm_tone(float(mtof(m)), 1.0, 1.0, 2.0, 0.25)
        t = tsec(len(sig))
        return sig * np.exp(-t / 0.22) * (1 - np.exp(-t / 0.004))

    def root_at(t):
        for (s, e, ch, rpc, part) in segs:
            if s <= t < e:
                return 36 + rpc
        return 36

    t = 22.0
    while t < 134:
        place(buf, thump(root_at(t)), t)
        t += 2.0 if t < 88 else 1.0
    beat = 60.0 / 80.0
    for (a, b) in [(170.0, 240.0), (280.0, 300.0)]:
        t = a
        while t < b:
            place(buf, thump(root_at(t)), t)
            t += beat
        t = a
        while t < b:  # filtered noise click every 2 beats
            cn = rng.standard_normal(int(0.03 * SR))
            sos = signal.butter(2, [1800, 6000], btype="band", fs=SR, output="sos")
            cn = signal.sosfilt(sos, cn) * np.exp(-tsec(len(cn)) / 0.007)
            place(clicks, cn, t)
            t += 2 * beat
    mix += peak_norm(buf, 0.35) * keys_env(K_PULSE)
    mix += peak_norm(clicks, 0.12) * keys_env([(0, 1), (330, 1)])

    # --- sub-bass on the chord roots -------------------------------------------
    buf[:] = 0
    for (s, e, ch, rpc, part) in segs:
        if keys_active(K_SUB, s, e + 1):
            f = float(mtof(36 + rpc))
            n = int((e - s + 1.0) * SR)
            t = tsec(n)
            sig = (np.sin(TWO_PI * f * t) + 0.3 * np.sin(TWO_PI * 2 * f * t)) * env_ar(n, 0.6, 1.0)
            place(buf, sig, s)
    mix += rms_norm_active(buf, 0.10) * keys_env(K_SUB)

    # --- wall-slam bass hits in the score (1:30 ... 1:46) ----------------------
    buf[:] = 0
    for th in [90, 94, 98, 102, 106]:
        n = int(2.0 * SR)
        t = tsec(n)
        h = fm_tone(float(mtof(36)), 2.0, 1.0, 3.0, 0.15) * np.exp(-t / 0.5)
        h += 0.8 * np.sin(TWO_PI * float(mtof(24)) * t) * np.exp(-t / 0.7)
        place(buf, h * (1 - np.exp(-t / 0.003)), th)
    mix += peak_norm(buf, 0.45)

    # --- solo tender voice 4:00-4:40 -------------------------------------------
    buf[:] = 0
    mel = [76, 79, 77, 74, 72, 76, 74, 71, 72, 67]
    for k, m in enumerate(mel):
        place(buf, pad_voices([m], 4.0, 0.8, 3, atk=0.9, rel=2.5, vib=(5.0, 0.003)), 240 + 4 * k)
    mix += rms_norm_active(buf, 0.10) * keys_env([(0, 0), (238.5, 0), (240, 1), (281, 1), (283, 0)])

    # --- shimmer: Cadd9 (logo) and finale lift ---------------------------------
    buf[:] = 0
    cadd9 = [72, 76, 79, 86, 84]
    place(buf, pad_voices(cadd9, 22.0, 1.2, 3, atk=4.0, rel=3.0), 150)
    place(buf, pad_voices(cadd9, 20.0, 1.2, 3, atk=8.0, rel=2.0), 280)
    place(buf, pad_voices([60, 64, 67, 71, 74], 20.0, 1.2, 3, atk=6.0, rel=2.0), 280)
    mix += rms_norm_active(buf, 0.08) * keys_env(K_SHIM)

    # --- end card: C major resolve ---------------------------------------------
    buf[:] = 0
    chord = [36, 48, 55, 60, 64, 67, 72]
    n = int(30.0 * SR)
    fin = np.zeros(n)
    for m in chord:
        for det in (-0.4, 0.5):
            fin += fm_tone(float(mtof(m)), 30.0, 1.0, 0.5, None, det)
    fin *= env_ar(n, 0.4, 0.5)
    place(buf, fin, 300)
    mix += rms_norm_active(buf, 0.12) * keys_env(K_FINAL)
    del buf, clicks
    print("  voices done", round(time.time() - t0, 1))

    # --- brown noise bed, low-passed at 400 Hz ---------------------------------
    brown = np.cumsum(rng.standard_normal(N))
    brown = signal.sosfilt(signal.butter(2, 20, "high", fs=SR, output="sos"), brown)
    brown = signal.sosfilt(signal.butter(4, 400, "low", fs=SR, output="sos"), brown)
    brown /= np.sqrt(np.mean(brown ** 2))
    mix += brown * keys_env(K_BED)
    del brown

    # --- reverb: exponential-decay IR, RT60 ~1.5 s -----------------------------
    rt60 = 1.5
    nir = int(2.0 * SR)
    ti = tsec(nir)
    ir = rng.standard_normal(nir) * np.exp(-6.908 * ti / rt60)
    ir[0] = 0
    ir /= np.sqrt(np.sum(ir ** 2))
    wet = signal.oaconvolve(mix, ir)[:N]
    mix = mix + 0.45 * wet
    del wet
    print("  reverb done", round(time.time() - t0, 1))

    # --- VO ducking: -6 dB over 70% of each sequence, full for 1 s / 0.5 s -----
    sections = [(0, 22), (22, 48), (48, 88), (88, 112), (112, 134), (134, 150),
                (150, 170), (170, 240), (240, 280), (280, 300)]
    duck = np.ones(N)
    g = 10 ** (-6 / 20)
    ramp = 0.25
    for (s, e) in sections:
        a = s + 1.0
        b = min(e - 0.5, a + 0.7 * (e - s))
        i0, i1 = int((a - ramp) * SR), int((b + ramp) * SR)
        xs = np.arange(i0, i1) / SR
        shape = np.interp(xs, [a - ramp, a, b, b + ramp], [1, g, g, 1])
        duck[i0:i1] = np.minimum(duck[i0:i1], shape)
    mix *= duck

    # --- 5 s fade-out on the end card, normalize to -6 dBFS (peak 0.5) ---------
    fade = np.ones(N)
    f0 = int((DUR - 5.0) * SR)
    fade[f0:] = np.linspace(1, 0, N - f0) ** 1.5
    mix *= fade
    mix = peak_norm(mix, 0.5)
    mix[:int(0.01 * SR)] *= np.linspace(0, 1, int(0.01 * SR))
    return mix


# ----------------------------------------------------------------------------
# SFX
# ----------------------------------------------------------------------------
def sfx_bell(f=261.63):
    n = int(4.0 * SR)
    t = tsec(n)
    idx = 8.0 * np.exp(-t / 0.8) + 0.8
    sig = np.sin(TWO_PI * f * t + idx * np.sin(TWO_PI * f * 3.5 * t))
    sig += 0.4 * np.sin(TWO_PI * f * 2.0 * t + 0.5 * idx * np.sin(TWO_PI * f * 3.5 * 2 * t))
    sig *= np.exp(-6.908 * t / 2.0) * (1 - np.exp(-t / 0.002))
    return peak_norm(sig)


def sfx_whip():
    n = int(0.28 * SR)
    t = tsec(n)
    x = rng.standard_normal(n)
    fc = lambda tt: 200.0 * (4000.0 / 200.0) ** min(tt / 0.15, 1.0)
    y = swept_bandpass(x, fc, q=2.0, block=64)
    env = np.minimum(t / 0.03, 1.0) * np.exp(-np.maximum(t - 0.12, 0) / 0.04)
    return peak_norm(y * env)


def sfx_silence_drop():
    n = int(0.5 * SR)
    x = signal.sosfilt(signal.butter(2, 7000, "low", fs=SR, output="sos"), rng.standard_normal(n))
    k = 5.0
    env = (np.exp(k * np.arange(n) / n) - 1) / (np.exp(k) - 1)
    return peak_norm(x * env)  # hard cut at the end


def sfx_stat_slam():
    n = int(1.0 * SR)
    t = tsec(n)
    f = 60.0 + 40.0 * np.exp(-t / 0.03)
    ph = TWO_PI * np.cumsum(f) / SR
    sub = np.sin(ph) * np.exp(-t / 0.1) * (1 - np.exp(-t / 0.002))
    nz = signal.sosfilt(signal.butter(2, 6000, "low", fs=SR, output="sos"), rng.standard_normal(n))
    nz *= np.where(t < 0.05, np.exp(-t / 0.012), 0)
    return peak_norm(sub + 0.6 * nz / max(np.max(np.abs(nz)), 1e-9))


def sfx_wall_slam(metal=False):
    dur = 2.6 if metal else 1.4
    n = int(dur * SR)
    t = tsec(n)
    gl = 1.0 + 0.5 * np.exp(-t / 0.04)
    s40 = np.sin(TWO_PI * np.cumsum(40.0 * gl) / SR)
    s80 = np.sin(TWO_PI * np.cumsum(80.0 * gl) / SR)
    body = (s40 + 0.7 * s80) * np.exp(-t / 0.18) * (1 - np.exp(-t / 0.002))
    nz = rng.standard_normal(n)
    crack = signal.sosfilt(signal.butter(2, 800, "high", fs=SR, output="sos"), nz) * np.exp(-t / 0.02)
    thud = signal.sosfilt(signal.butter(2, 300, "low", fs=SR, output="sos"), nz) * np.exp(-t / 0.1)
    out = body + 0.5 * crack / max(np.max(np.abs(crack)), 1e-9) + 0.4 * thud / max(np.max(np.abs(thud)), 1e-9)
    if metal:
        ring = np.zeros(n)
        for r, a in zip([1.0, 2.76, 5.40, 8.93], [1.0, 0.6, 0.4, 0.25]):
            ring += a * np.sin(TWO_PI * 330.0 * r * t + 2.0 * np.sin(TWO_PI * 330.0 * 1.4 * r * t) * np.exp(-t / 0.3))
        ring *= np.exp(-t / 0.7) * (1 - np.exp(-t / 0.002))
        out = out + 0.45 * ring / np.max(np.abs(ring))
    return peak_norm(out)


def sfx_glass():
    n = int(1.7 * SR)
    t = tsec(n)
    x = rng.standard_normal(n)
    out = np.zeros(n)
    for f in (2000.0, 4000.0, 8000.0):
        b, a = signal.iirpeak(f / (SR / 2), 25.0)
        y = signal.lfilter(b, a, x)
        out += y / np.sqrt(np.mean(y ** 2))
    out *= np.exp(-6.908 * t / 1.5) * (1 - np.exp(-t / 0.001))
    crack = rng.standard_normal(n) * np.exp(-t / 0.006)
    out = out / np.max(np.abs(out)) + 0.8 * crack / np.max(np.abs(crack))
    for _ in range(30):  # tinkling fragments
        ts = rng.uniform(0.05, 1.3)
        i = int(ts * SR)
        m = int(0.012 * SR)
        fr = 5000 + rng.uniform(0, 4000)
        tt = tsec(m)
        out[i:i + m] += 0.35 * np.sin(TWO_PI * fr * tt) * np.exp(-tt / 0.003) * np.exp(-ts / 0.7)
    return peak_norm(out)


def sfx_logo_shimmer():
    dur = 4.0
    n = int(dur * SR)
    t = tsec(n)
    out = np.zeros(n)
    for f in (523.25, 659.25, 783.99):
        for det in (-0.7, 0.7):
            fc = f + det
            ph = TWO_PI * fc * t + 2.0 * np.exp(-t / 2.5) * np.sin(TWO_PI * fc * 2.0 * t)
            ph += (0.004 * fc / 5.5) * np.sin(TWO_PI * 5.5 * t)  # gentle vibrato
            out += np.sin(ph)
    env = np.exp(-t / 6.0) * (1 - np.exp(-t / 0.01))
    r = int(1.0 * SR)
    env[n - r:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(r) / r)
    return peak_norm(out * env)


def sfx_whoosh():
    n = int(0.6 * SR)
    t = tsec(n)
    x = rng.standard_normal(n)
    fc = lambda tt: 100.0 * (8000.0 / 100.0) ** min(tt / 0.5, 1.0)
    y = swept_bandpass(x, fc, q=1.5, block=64)
    env = np.where(t < 0.5, (t / 0.5) ** 2, np.exp(-(t - 0.5) / 0.04))
    return peak_norm(y * env)


def sfx_chime():
    out = np.zeros(int(1.6 * SR))
    for k, f in enumerate((523.25, 659.25)):
        n = int(1.0 * SR)
        t = tsec(n)
        idx = 1.5 * np.exp(-t / 0.25) + 0.2
        sig = np.sin(TWO_PI * f * t + idx * np.sin(TWO_PI * f * t))
        sig *= np.exp(-t / 0.2) * (1 - np.exp(-t / 0.004))
        i = int(0.5 * k * SR)
        out[i:i + n] += sig
    return peak_norm(out)


def sfx_swell():
    n = int(20.0 * SR)
    t = tsec(n)
    ramp = t / 20.0
    fexp = lambda tt: 100.0 * 20.0 ** (tt / 20.0)  # 100 Hz -> 2 kHz
    nz = swept_bandpass(rng.standard_normal(n), fexp, q=3.0, block=256)
    nz /= np.sqrt(np.mean(nz ** 2))
    f = fexp(t)
    cl = np.zeros(n)
    for mult, a in [(1.0, 1.0), (1.005, 0.8), (1.5, 0.6), (2.0, 0.4), (2.52, 0.3)]:
        ph = TWO_PI * np.cumsum(np.minimum(f * mult, 0.45 * SR)) / SR
        cl += a * np.sin(ph)
    cl /= np.sqrt(np.mean(cl ** 2))
    out = (0.7 * nz + 0.6 * cl) * ramp ** 2.2
    out[-int(0.02 * SR):] *= np.linspace(1, 0, int(0.02 * SR))
    return peak_norm(out)


def sfx_final_resolve():
    dur = 5.5
    n = int(dur * SR)
    out = np.zeros(n)
    for m in [48, 52, 55, 60, 64, 67, 72]:
        for det in (-0.3, 0.3):
            out += fm_tone(float(mtof(m)), dur, 1.0, 0.3, None, det)
    t = tsec(n)
    env = np.ones(n)
    s = int(3.0 * SR)
    env[s:] = 0.5 + 0.5 * np.cos(np.pi * np.arange(n - s) / (n - s))
    env *= 1 - np.exp(-t / 0.03)
    return peak_norm(out * env)


def render_sfx():
    buf = np.zeros(N)
    place(buf, sfx_bell() * 0.7, 0.0)
    for t0 in (8, 12, 16):
        place(buf, sfx_whip() * 0.45, t0)
    place(buf, sfx_silence_drop() * 0.35, 19.5)  # fade-in lands on the hard cut at 0:20
    for t0 in (52, 62, 72, 82):
        place(buf, sfx_stat_slam() * 0.8, t0)
    for t0 in (90, 94, 98, 102, 106):
        place(buf, sfx_wall_slam() * 1.0, t0)
    place(buf, sfx_glass() * 0.6, 105)
    place(buf, sfx_logo_shimmer() * 0.35, 106)
    place(buf, sfx_whoosh() * 0.5, 150)
    place(buf, sfx_wall_slam(metal=True) * 1.0, 188)
    place(buf, sfx_chime() * 0.4, 202)
    place(buf, sfx_swell() * 0.55, 280)
    place(buf, sfx_final_resolve() * 0.6, 300)
    return peak_norm(buf, 0.9)


# ----------------------------------------------------------------------------
if __name__ == "__main__":
    os.makedirs(OUT_DIR, exist_ok=True)
    T = time.time()
    print("Rendering score...")
    score = render_score()
    write_wav(os.path.join(OUT_DIR, "score.wav"), score)
    print("score.wav written, peak %.3f, %.1fs" % (np.max(np.abs(score)), time.time() - T))
    del score
    print("Rendering sfx...")
    sfx = render_sfx()
    write_wav(os.path.join(OUT_DIR, "sfx.wav"), sfx)
    print("sfx.wav written, peak %.3f, %.1fs" % (np.max(np.abs(sfx)), time.time() - T))
