---
name: indraiya-punithar-reel
description: Create daily 9:16 (1080x1920, 30-45s) Tamil Catholic Saint of the Day documentary Reels for @IndraiyaPunithar (இன்றைய புனிதர்) with a warm, expressive, devotional Tamil female narrator (VoiceStudio / Sarvam / ElevenLabs / human — never flat edge-tts voices), per-scene audio approval & regeneration, unique non-repeating slow copyright-free acoustic background music, alternating editorial dot-grid/ivory/dark canvases, unique daily sacred colour themes, blank unknown-year rule, clean image-only artwork frames (zero credit overlays), and HarfBuzz/RAQM Tamil subtitles.
---
# Indraiya Punithar (இன்றைய புனிதர்) — Daily Catholic Saint Reel Skill

Follow every rule below strictly when researching, scripting, designing, or rendering any daily Reel inside `Indraiya-Punithar/`.

## Mandatory Brand & Template Rules (Updated 2026-12-31)
1. **Canvas & Specs:** `1080×1920` (9:16), `30 FPS`, H.264 (`yuv420p`, CRF 17), AAC `48 kHz` `192k`, mastered to **`-14.0 LUFS`**, target duration **`30–45 seconds`** (preferred **`~40s`**).
2. **Editorial Visual Identity (`REFERENCE_STYLE_ANALYSIS.md`):** Derived from `Style-Reference/temp1.mp4`–`temp5.mp4` — alternating deep accent dot-grid canvas, luminous ivory canvas with rising bottom accent horizon mist, and a brief dark dramatic interlude for prayer/martyrdom/climax scenes. Slim top progress bar, tracked kicker pills, mixed upright/italic `Instrument Serif` headlines, and `Noto Serif Tamil Bold` + `Noto Sans Tamil Bold` shaped via **`ImageFont.Layout.RAQM`** (never split raw Tamil Unicode characters).
3. **Opening & Closing Posters (Scene 1 & Scene 6):**
   - Large rounded saint portrait with double accent border (face never overlapped).
   - Saint's English name below portrait (`Instrument Serif`).
   - **UNKNOWN YEAR RULE (CRITICAL):** If a saint's birth or death year is unknown, **LEAVE IT COMPLETELY BLANK**. NEVER display `"Unknown"`, `"Unknown birth year"`, `"?"`, `"N/A"`, or fabricated dates. Collapse vertical spacing cleanly if blank; if only death year is known, display only the death year (e.g., `274 AD` or `c. 36 AD`).
   - Exact bottom-center Tamil title: **`இன்றைய புனிதர்`**.
   - Avoid symbols missing from `Noto Sans Tamil` (never put `•` inside Tamil CTA pills — use pure Tamil text!).
4. **CLEAN IMAGES ONLY — NO CREDIT/SOURCE TEXT (CRITICAL):**
   - **NEVER** display image source, museum attribution, `"Public Domain"`, `"Wikimedia"`, or URL captions on video frames or posters (`show_image_credits: false` enforced by default). Record sources privately inside `assets/asset_licenses.json` only.
5. **UNIQUE DAILY COLOUR THEME:**
   - Read `history/COLOR_THEME_HISTORY.json` before rendering and **never repeat** a previous date's theme. Record the new theme after rendering.
6. **TAMIL FEMALE DEVOTIONAL VOICE (CRITICAL):**
   - Narrator MUST be a **consistent, warm, gentle, serene, clear, emotional, devotional Tamil female storyteller** across every scene — **never robotic or AI-sounding**.
   - Clear native Tamil pronunciation + clean English/proper-noun pronunciation, with natural breathing and pauses (`380 ms` sentence, `500 ms` scene).
   - **PERMANENTLY BANNED:** `edge-tts` / `ta-IN-PallaviNeural` (rejected 2026-12-27) and `edge-tts` / `ta-SG-VenbaNeural` (rejected 2026-12-29). **NEVER use or silently fall back to flat `edge-tts` voices.**
   - Supported expressive providers configured in `voice/voice_config.json` (`fallback_allowed: false`):
     - **`voicestudio`** — Self-hosted headless Docker backend (`ghcr.io/debpalash/voicestudio:stable` on `127.0.0.1:3900`, REST client `pipeline/voicestudio_client.py`, MCP template `voicestudio/mcp.example.json`; see `docs/VOICESTUDIO_SETUP.md`). Note: `k2-fsa/OmniVoice` & `OmniVoice-GGUF` support Tamil (`ta`, 423.09 hrs) with `CC-BY-NC` non-commercial weight licences — always verify discovered voice IDs via `/v1/audio/voices` and never invent engine names or voice IDs.
     - **`sarvam`** — Sarvam AI Bulbul (`SARVAM_API_KEY`, speaker `anushka`).
     - **`elevenlabs`** — ElevenLabs (`ELEVENLABS_API_KEY` valid `sk_...` key, `eleven_v3`).
     - **`human`** — Recorded human Tamil female devotional voice-over.
   - Always test a short sample in **both Tamil script and Tanglish** before locking a new engine/voice profile, and keep all API keys out of GitHub (use `.env`, never commit secrets).
7. **PER-SCENE AUDIO APPROVAL & REGENERATION:**
   - Generate and save narration per scene (`output/audio/<date>-<slug>-scenes/manifest.json`) via `pipeline/scene_audio_manager.py`.
   - Use `--audio-only` to preview audio, `--regen-scene <id>` to redo only one scene while preserving approved audio, `--approve-scene <id>` to lock approved scenes, and `--use-approved-audio` to render without regenerating approved narration or unrelated video scenes.
8. **SLOW, NATURAL, UNIQUE, COPYRIGHT-FREE BACKGROUND MUSIC (CRITICAL):**
   - Use **slow, clear, natural, free-use / Public Domain / CC0 real acoustic instrumental music** (e.g., strings, solo piano, cello, harp, soft sacred classical).
   - **NEVER repeat a music track** across days — always check and update `history/MUSIC_HISTORY.json` before/after rendering.
   - Mix **softly beneath narration** so it **never disturbs speech**: `volume=0.14`, vocal-pocket EQ carve (`-4.0 dB @ 2.1 kHz`), `highpass=70Hz`, `lowpass=8500Hz`, sidechain ducking (`threshold=0.025`, `ratio=6`), `2.0s` fade-in, `2.8s` fade-out, mastered to **`-14.0 LUFS`**.
9. **Historical Accuracy:** Research from reliable Catholic sources (Vatican, Catholic Culture, My Catholic Life!, Catholic Encyclopedia, Britannica). Never invent dates, miracles, or quotes. Distinguish historical facts from unverified later traditions (e.g., Pope St. Felix I's debated martyrdom). Select ONE highest-priority saint per date.

## Production Workflow
1. Verify date and select highest-priority Catholic saint/feast; save citations to `research/YYYY-MM-DD-<slug>-research.md`.
2. Write warm, devotional, conversational Tamil scripts (`narration_thanglish.txt`, `narration_tamil_tts.txt`, `on_screen_tamil.txt`) totaling ~38–42s spoken.
3. Gather dignified, non-graphic, legally licensed/original sacred artwork (log privately in `assets/asset_licenses.json`, never shown on screen).
4. Pick a **fresh unused slow Public Domain / CC0 acoustic track** (verify not in `history/MUSIC_HISTORY.json`).
5. Create `daily_configs/YYYY-MM-DD-<slug>.json` (NO `caption_en`, blank `years_display` if unknown, fresh unused `theme_id`, unique `music_file` + `music_track_id`).
6. Generate per-scene narration (`--audio-only`), preview & regenerate only weak scenes (`--regen-scene`), approve good scenes (`--approve-scene`), then render (`--use-approved-audio`).
7. Preview poster (`--preview-only`) and run final render **only when a valid expressive voice provider/recording is active**.
8. QA check `ffprobe` (`1080×1920`, `30 fps`, `h264`, `yuv420p`, `aac`, `30–45s`, `-14 LUFS`) and visually inspect every scene frame for Tamil shaping, zero tofu boxes, zero AI hand/object artifacts, zero credit captions, and clean blank-year spacing.
