---
name: indraiya-punithar-reel
description: "Create daily 9:16 (1080x1920, 30-45s) Tamil Catholic Saint of the Day documentary Reels for @IndraiyaPunithar using ONLY locked VoiceStudio young female profile fa545b6c (NO male voice), natural emotional clear Tamil flow, ALL CAPS English 'INDRAIYA PUNITHAR' on the preview image ONLY (Tamil 'இன்றைய புனிதர்' inside video scenes), Drive-only video storage (GitHub video uploads held and disabled), daily 4:00 PM IST scheduling, unique slow copyright-free acoustic music, unique daily sacred colour themes, blank unknown-year rule, clean image-only artwork frames, and HarfBuzz/RAQM Tamil subtitles."
---
# Indraiya Punithar (இன்றைய புனிதர்) — Daily Catholic Saint Reel Skill

Follow every rule below strictly when researching, scripting, designing, automating, or rendering any daily Reel inside `Indraiya-Punithar/`.

## Mandatory Brand & Automation Rules (Updated 2026-12-31)
1. **Canvas & Specs:** `1080×1920` (9:16), `30 FPS`, H.264 (`yuv420p`, CRF 17), AAC `48 kHz` `192k`, mastered to **`-14.0 LUFS`**, target duration **`30–45 seconds`**.
2. **LOCKED SINGLE VOICE — `fa545b6c` ONLY (NO MALE VOICE — CRITICAL):**
   - **ALWAYS use VoiceStudio profile ID `fa545b6c`** (`Indraiya Punithar Young Female 2027-01-01`, `female, young adult, moderate pitch, indian accent`, `language="ta"`, `model="omnivoice"`).
   - **DO NOT use any male voice** (`male_voice_allowed: false`; `3884cb4d` removed from active use).
   - Voice must sound **clear, natural, fluent, warm, expressive, and emotional like a real young Tamil girl** — **never robotic or artificial**.
   - **PERMANENTLY BANNED:** Flat `edge-tts` voices (`ta-IN-PallaviNeural`, `ta-SG-VenbaNeural`). Zero silent fallback (`fallback_allowed: false`).
   - Run per-scene acoustic QA (`pipeline/voice_rotation.py`: `ffprobe`, `RMS >= 0.06`, `std_f0 >= 15 Hz`, female register `median_f0 >= 160 Hz`). Auto-retry **only** failed scenes with a new seed, keeping approved scenes intact. Level RMS smoothly across all scenes (`~0.155`).
3. **PREVIEW IMAGE VS VIDEO TITLE RULE (CRITICAL):**
   - **Standalone Preview Image (`output/previews/...-preview.png` & `previews/saint_preview.png`, `is_preview=True`) ONLY:** Display **`INDRAIYA PUNITHAR`** in **ALL CAPS** English (`Instrument Serif`, auto-fit within safe margins) at the bottom center — **REMOVE** Tamil **`இன்றைய புனிதர்`** from the preview image only.
   - **Video Scene 1 & Scene 6 (`is_preview=False`):** Keep exact Tamil **`இன்றைய புனிதர்`** (`Noto Serif Tamil Bold`).
4. **UNKNOWN YEAR RULE:** If birth or death year is unknown, **leave it completely blank** (never print `"Unknown"`, `"?"`, or fabricated dates; collapse vertical spacing cleanly).
5. **CLEAN IMAGES ONLY — NO CREDIT/SOURCE TEXT:** Never display museum names, `"Public Domain"`, `"Wikimedia"`, or URL captions on frames (`show_image_credits: false`). Log privately in `assets/asset_licenses.json`.
6. **GOOGLE DRIVE ONLY — GITHUB VIDEO UPLOADS HELD/DISABLED (CRITICAL):**
   - Save completed MP4/video files **ONLY to Google Drive** folder `Indraiya Punithar` (`15qYzCDygxMYFiW_VR9FhrUUqRtI8fIGe`).
   - **NEVER commit, push, or upload `.mp4` / `.wav` files to GitHub** (`config/automation.json` enforces `"github_video_upload_enabled": false`). Do NOT create new `download-*` branches until explicitly reactivated by the user.
   - Keep GitHub strictly for source code, configs, prompts, scripts, docs, research, and history JSONs.
7. **DAILY 4:00 PM IST & WEEKLY DRIVE CLEANUP (`Asia/Kolkata`):**
   - Daily generation: GitHub Actions `.github/workflows/daily-indraiya-punithar.yml` (`30 10 * * *` UTC == `16:00 IST`) + VM cron `0 16 * * *` (`pipeline/daily_runner.py`).
   - **Weekly cleanup (past-week images & videos):** GitHub Actions `.github/workflows/weekly-drive-cleanup.yml` (`0 11 * * 0` UTC == Sundays `16:30 IST`) + VM cron `30 16 * * 0` (`pipeline/drive_cleanup.py --apply`). Moves media strictly older than **`7 days`** in Drive folder `15qYzCDygxMYFiW_VR9FhrUUqRtI8fIGe` to **recoverable Drive Trash ONLY** (`gdrive mutate trash`, never `empty-trash`), tracked in `history/DRIVE_CLEANUP_HISTORY.json` and `logs/DRIVE_CLEANUP_LOG.jsonl`.
8. **Unique Daily Colour Theme & Slow Copyright-Free Music:**
   - Never repeat a colour theme (`history/COLOR_THEME_HISTORY.json`).
   - Never repeat slow Public Domain / CC0 real acoustic music (`history/MUSIC_HISTORY.json`); EQ-carve (`-4 dB @ 2.1 kHz`), `highpass=70`, `lowpass=8500`, sidechain-duck under speech, master to **`-14.0 LUFS`**.
9. **Historical Accuracy:** Research from reliable Catholic sources. Never invent dates, miracles, or quotes. Select the highest-priority feast/saint (Solemnity > Feast > Memorial > Optional Memorial).
