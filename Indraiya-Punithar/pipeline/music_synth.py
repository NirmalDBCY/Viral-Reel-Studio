"""Original procedural devotional ambient music generator (100% copyright-safe)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf


def _soft_pad_chord(freqs: list[float], dur_sec: float, sr: int, seed: int) -> np.ndarray:
    t = np.linspace(0.0, dur_sec, int(sr * dur_sec), endpoint=False, dtype=np.float32)
    out = np.zeros_like(t)
    rng = np.random.default_rng(seed)
    for f in freqs:
        # Subtle warm chorus detuning (choir/organ pad character)
        for det in (-0.0028, 0.0, 0.0028):
            phase = rng.uniform(0, 2 * np.pi)
            w = np.sin(2 * np.pi * f * (1.0 + det) * t + phase)
            # Gentle second harmonic warmth
            w += 0.22 * np.sin(2 * np.pi * (f * 2.0) * (1.0 + det * 0.5) * t + phase)
            # Delicate breathing amplitude modulation
            lfo = 0.88 + 0.12 * np.sin(2 * np.pi * rng.uniform(0.11, 0.21) * t + phase)
            out += w * lfo * (1.0 / (len(freqs) * 3.0))
    # Smooth crossfade envelope
    fade_in = int(sr * 1.4)
    fade_out = int(sr * 1.6)
    env = np.ones_like(t)
    env[:fade_in] = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, fade_in, dtype=np.float32))
    env[-fade_out:] = 0.5 + 0.5 * np.cos(np.linspace(0, np.pi, fade_out, dtype=np.float32))
    return out * env


def _soft_bell(freq: float, start_sec: float, dur_sec: float, total_len: int, sr: int, amp: float = 0.06) -> np.ndarray:
    out = np.zeros(total_len, dtype=np.float32)
    s0 = int(start_sec * sr)
    n = min(total_len - s0, int(dur_sec * sr))
    if s0 >= total_len or n <= 0:
        return out
    t = np.linspace(0.0, n / float(sr), n, endpoint=False, dtype=np.float32)
    tone = (
        np.sin(2 * np.pi * freq * t) * np.exp(-t * 1.45)
        + 0.28 * np.sin(2 * np.pi * (freq * 2.0) * t) * np.exp(-t * 2.6)
        + 0.09 * np.sin(2 * np.pi * (freq * 3.0) * t) * np.exp(-t * 3.8)
    )
    attack = min(n // 4, int(sr * 0.025))
    if attack > 1:
        tone[:attack] *= np.linspace(0.0, 1.0, attack, dtype=np.float32)
    out[s0 : s0 + n] = tone * amp
    return out


def generate_sacred_ambient(out_wav: Path, duration_sec: float, sr: int = 48000, key_shift: int = 0) -> Path:
    """
    Generate a serene, prayerful ambient pad + delicate chime harmonic bed.
    100% original procedural audio — completely free of third-party copyright.
    """
    total_len = int(round(duration_sec * sr))
    shift = 2.0 ** (key_shift / 12.0)
    # Reverent progression: Dm -> Bb -> F -> C (or shifted by key_shift semitones)
    chords = [
        [146.83, 220.00, 261.63, 349.23],  # Dm7
        [116.54, 174.61, 233.08, 293.66],  # Bbmaj7
        [130.81, 174.61, 220.00, 261.63],  # F/C
        [130.81, 196.00, 246.94, 329.63],  # Cmaj7
    ]
    chords = [[f * shift for f in c] for c in chords]

    track_l = np.zeros(total_len, dtype=np.float32)
    track_r = np.zeros(total_len, dtype=np.float32)
    chord_span = 5.4
    xfade = 1.5
    pos = 0.0
    idx = 0
    while pos < duration_sec:
        c_freqs = chords[idx % len(chords)]
        seg_dur = min(chord_span + xfade, duration_sec - pos + 0.5)
        pad_l = _soft_pad_chord(c_freqs, seg_dur, sr, seed=100 + idx * 2)
        pad_r = _soft_pad_chord(c_freqs, seg_dur, sr, seed=101 + idx * 2)
        s0 = int(pos * sr)
        n = min(total_len - s0, len(pad_l))
        if n > 0:
            track_l[s0 : s0 + n] += pad_l[:n]
            track_r[s0 : s0 + n] += pad_r[:n]
        pos += chord_span
        idx += 1

    # Sparse gentle contemplative chimes
    chime_notes = [587.33, 523.25, 659.25, 440.00, 523.25, 698.46]
    bell_t = 0.35
    b_idx = 0
    while bell_t < duration_sec - 1.5:
        f = chime_notes[b_idx % len(chime_notes)] * shift
        b = _soft_bell(f, bell_t, 4.2, total_len, sr, amp=0.042)
        if b_idx % 2 == 0:
            track_l += b * 0.9
            track_r += b * 0.65
        else:
            track_l += b * 0.65
            track_r += b * 0.9
        bell_t += 5.4
        b_idx += 1

    stereo = np.stack([track_l, track_r], axis=1)
    # Master gentle fade in / out
    fi = min(total_len // 4, int(sr * 1.2))
    fo = min(total_len // 4, int(sr * 2.2))
    stereo[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    stereo[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]

    # Gentle warm level so it never competes with narration
    peak = float(np.max(np.abs(stereo))) + 1e-6
    stereo *= 0.32 / peak
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_wav), stereo, sr, subtype="PCM_16")
    return out_wav
