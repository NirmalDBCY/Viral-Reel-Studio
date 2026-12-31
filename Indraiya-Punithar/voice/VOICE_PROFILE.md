# Voice Profile — Indraiya Punithar (Updated 2026-12-31)

> **LOCKED SINGLE VOICE — `fa545b6c` ONLY (NO MALE VOICE):**
> - **Provider:** VoiceStudio (`http://127.0.0.1:3900`, model `omnivoice`, `k2-fsa/OmniVoice`)
> - **Profile ID:** **`fa545b6c`** (`Indraiya Punithar Young Female 2027-01-01`)
> - **Gender / Age / Attributes:** `female, young adult, moderate pitch, indian accent`
> - **Language / Mode:** `ta` (Tamil Unicode — clear pronunciation, smooth natural flow, warm human-like emotion, never robotic or artificial)
> - **Male voice:** **Disabled (`male_voice_allowed: false`)** — do NOT use `3884cb4d` or any male voice.
> - **No silent fallback:** `fallback_allowed: false`.
> - **Permanently banned flat `edge-tts` voices:** `ta-IN-PallaviNeural`, `ta-SG-VenbaNeural`.

---

## Naturalness & Acoustic QA Gate
Every generated scene WAV must pass:
- Valid `ffprobe` decode & non-zero duration
- `RMS >= 0.06` (blocks whisper/glitched takes)
- `std_f0 >= 15.0 Hz` (blocks flat/monotone delivery; target expressive band `28–55 Hz`)
- Female register `median_f0 >= 160.0 Hz` (target warm young girl band `185–240 Hz`)
- Auto-retry **only** any failed scene with a fresh seed while preserving approved takes
- Uniform RMS leveling (`~0.155`) across all scenes so voice flows seamlessly like one natural human recording

---

## Background Music Standard
- **Slow, clear, natural, unique, non-repeating Public Domain / CC0 real acoustic music** (`history/MUSIC_HISTORY.json`).
- Carved softly beneath narration (`volume=0.14`, vocal-pocket EQ `-4.0 dB @ 2.1 kHz`, `highpass=70`, `lowpass=8500`, `sidechaincompress`), mastered to **`-14.0 LUFS`**.
