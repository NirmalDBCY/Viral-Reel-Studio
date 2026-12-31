# Indraiya Punithar — இன்றைய புனிதர்

Reusable daily Catholic Tamil Saint of the Day vertical Reel automation pipeline (`1080×1920`, `30 FPS`, `H.264/AAC`, `-14.0 LUFS`), built inside `Viral-Reel-Studio/Indraiya-Punithar/` without modifying unrelated project files.

## Folder Layout
- `REFERENCE_STYLE_ANALYSIS.md` — Visual & technical breakdown of `../Style-Reference/temp1.mp4`–`temp5.mp4`.
- `docs/VOICESTUDIO_SETUP.md` — Self-hosted headless VoiceStudio Docker setup, restart, MCP, scene regeneration & troubleshooting guide.
- `voicestudio/` — Standalone Docker Compose config (`docker-compose.yml`) and MCP client template (`mcp.example.json`). Upstream VoiceStudio source is kept strictly separate.
- `voice/VOICE_PROFILE.md` & `voice/voice_config.json` — Devotional Tamil female narrator spec (`voicestudio`, `sarvam`, `elevenlabs`, `human`; flat `edge-tts` voices permanently banned).
- `research/` — Verified Catholic historical research & citations.
- `script/` — Tamil Thanglish, Tamil Unicode TTS narration, and on-screen Tamil copy.
- `daily_configs/` — JSON config per day (zero hardcoded saints, dates, themes, or scripts).
- `pipeline/` — Modular Python toolkit (`themes.py`, `tamil_text.py`, `voicestudio_client.py`, `scene_audio_manager.py`, `tts_engine.py`, `music_synth.py`, `renderer.py`, `build_reel.py`).
- `assets/` — Saint artwork, copyright-free real slow acoustic music, SIL OFL editorial fonts, and private `asset_licenses.json`.
- `history/` — `COLOR_THEME_HISTORY.json` (blocks repeating themes), `MUSIC_HISTORY.json` (blocks repeating music tracks), and `GENERATED_VIDEOS.json`.
- `previews/` & `output/` — Preview posters, gitignored per-scene audio, final MP4s, and `.srt` subtitles.

## Quick Commands
```bash
# 1. Start headless CPU VoiceStudio backend
cp Indraiya-Punithar/.env.example Indraiya-Punithar/.env   # set OMNIVOICE_API_KEY
docker compose -f Indraiya-Punithar/voicestudio/docker-compose.yml \
  --env-file Indraiya-Punithar/.env up -d

# 2. Discover live engines, models, and voices
.venv/bin/python Indraiya-Punithar/pipeline/voicestudio_client.py health
.venv/bin/python Indraiya-Punithar/pipeline/voicestudio_client.py voices

# 3. Preview opening poster only
.venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
  --config Indraiya-Punithar/daily_configs/YYYY-MM-DD-<slug>.json --preview-only

# 4. Generate per-scene narration only (preserves approved scenes)
.venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
  --config Indraiya-Punithar/daily_configs/YYYY-MM-DD-<slug>.json \
  --provider voicestudio --script-mode tamil --audio-only

# 5. Regenerate one weak scene only, then approve & render
.venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
  --config Indraiya-Punithar/daily_configs/YYYY-MM-DD-<slug>.json \
  --provider voicestudio --regen-scene scene_03_truth --audio-only
.venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
  --config Indraiya-Punithar/daily_configs/YYYY-MM-DD-<slug>.json \
  --approve-scene scene_03_truth
.venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
  --config Indraiya-Punithar/daily_configs/YYYY-MM-DD-<slug>.json \
  --provider voicestudio --use-approved-audio
```

## Mandatory Template Rules (Updated 2026-12-31)
1. **Blank Unknown-Year Rule:** If birth or death year is unknown, leave it **completely blank** — never display `"Unknown"`, `"?"`, or fabricated dates.
2. **Clean Images Only (Zero Credit Overlays):** Never show image source, museum credit, `"Public Domain"`, or URL captions on frames (`show_image_credits: false`). Keep records privately in `assets/asset_licenses.json`.
3. **Devotional Tamil Female Voice:** Warm, gentle, expressive, spiritual Tamil female storyteller (`fallback_allowed: false`). `edge-tts` voices `ta-IN-PallaviNeural` and `ta-SG-VenbaNeural` are permanently banned.
4. **Unique Slow Copyright-Free Music:** Real slow acoustic Public Domain / CC0 tracks, never repeated (`history/MUSIC_HISTORY.json`), EQ-carved and sidechain-ducked gently beneath speech (`-14.0 LUFS`).
5. **Secrets & Runtime Files:** Never commit `.env`, API keys, model weights, or generated audio/videos.
