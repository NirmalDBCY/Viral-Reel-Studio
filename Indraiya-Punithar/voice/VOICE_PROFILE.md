# Voice Profile — Indraiya Punithar (Updated 2026-12-31)

> **MANDATORY RULE:** The narrator MUST be a **natural, clear, expressive, emotional, spiritual, devotional Tamil female storyteller** that does **NOT** sound AI-generated.
> - **Permanently banned flat/robotic voices:**
>   - `edge-tts` / `ta-IN-PallaviNeural` (rejected 2026-12-27)
>   - `edge-tts` / `ta-SG-VenbaNeural` (rejected 2026-12-29 — flat, unclear, lacks spiritual emotion/expression)
> - **No silent fallback is allowed** (`fallback_allowed: false`).

---

## Devotional Tamil Female Voice Specification
- **Role:** Knowledgeable, calm, warm Tamil female devotional storyteller
- **Tone:** Warm, gentle, serene, clear, reverent, softly confident, emotionally expressive
- **Language:** Natural Tamil + clean English proper names (tested in both Tamil Unicode and Tanglish)
- **Pacing:** Measured storytelling pace with natural pauses (`380 ms` sentence, `500 ms` scene)
- **VoiceStudio design prompt:**
  > *"A warm, gentle, mature Tamil female devotional storyteller with soft, clear, calm, reverent, emotionally expressive delivery and natural pauses"*

---

## Supported Expressive Providers (All Preserved)

1. **VoiceStudio (Self-hosted headless Docker — `provider: "voicestudio"`)**
   - Image: `ghcr.io/debpalash/voicestudio:stable` on `127.0.0.1:3900` (see `docs/VOICESTUDIO_SETUP.md`)
   - REST Client: `pipeline/voicestudio_client.py` · MCP template: `voicestudio/mcp.example.json`
   - Tamil-capable model: `k2-fsa/OmniVoice` (`ta`, 423.09 hrs, ~3.3 GB, `CC-BY-NC`) or `Serveurperso/OmniVoice-GGUF` (Q4_K_M ~659 MB, `CC-BY-NC-4.0`)
   - Populate `VOICESTUDIO_VOICE_ID` only with a **real discovered or designed profile ID** returned by the running backend.
2. **Sarvam AI (`bulbul:v2` — `provider: "sarvam"`)** — requires `SARVAM_API_KEY`, speaker `anushka`, `pace: 0.92`, `pitch: -0.05`.
3. **ElevenLabs (`eleven_v3` — `provider: "elevenlabs"`)** — requires a valid `sk_...` `ELEVENLABS_API_KEY`.
4. **Human Voice Recording (`provider: "human"`)** — upload a recorded Tamil female devotional WAV/MP3 and assemble directly with unique slow copyright-free music and synced Tamil subtitles.

---

## Background Music Standard
- **Slow, clear, natural, real acoustic instrumental music** (Public Domain / CC0 / copyright-free).
- **Never repeat a track:** Tracked strictly in `history/MUSIC_HISTORY.json`.
- **Never disturb narration:** Mixed softly (`volume=0.14`), vocal-pocket EQ cut (`-4.0 dB @ 2.1 kHz`), gentle `lowpass=8500Hz`, sidechain ducking under every Tamil phrase, `2.0s` fade-in and `2.8s` fade-out, mastered to **`-14.0 LUFS`**.
