---
name: indraiya-punithar-reel
description: "Create daily 9:16 (1080x1920, 30-45s) Tamil Catholic Saint of the Day documentary Reels for @IndraiyaPunithar (இன்றைய புனிதர்) with unique per-video younger VoiceStudio Tamil voices (even dates use young female; odd dates use both young female and young male), Drive-only video storage (GitHub video uploads held and disabled), daily 4:00 PM IST scheduling, unique non-repeating slow copyright-free acoustic music, unique daily sacred colour themes, blank unknown-year rule, clean image-only artwork frames (zero credit overlays), and HarfBuzz/RAQM Tamil subtitles."
---
# Indraiya Punithar (இன்றைய புனிதர்) — Daily Catholic Saint Reel Skill

Follow every rule below strictly when researching, scripting, designing, automating, or rendering any daily Reel inside `Indraiya-Punithar/`.

## Mandatory Brand & Automation Rules (Updated 2026-12-31)
1. **Canvas & Specs:** `1080×1920` (9:16), `30 FPS`, H.264 (`yuv420p`, CRF 17), AAC `48 kHz` `192k`, mastered to **`-14.0 LUFS`**, target duration **`30–45 seconds`**.
2. **UNIQUE TAMIL VOICE PER VIDEO — EVEN/ODD RULE (CRITICAL):**
   - **NEVER reuse the same voice `profile_id` across videos** unless explicitly instructed. Track every used profile in `history/VOICE_HISTORY.json`.
   - **EVEN calendar dates (`day % 2 == 0`):** **Unique younger female** (`Gender="female"`, `Age="young adult"`) Tamil voice via VoiceStudio (`language="ta"`).
   - **ODD calendar dates (`day % 2 == 1`):** **BOTH unique younger female AND unique younger male** (`Age="young adult"`) Tamil voices alternating cleanly across scenes (duet storytelling).
   - **PERMANENTLY BANNED:** Flat `edge-tts` voices (`ta-IN-PallaviNeural`, `ta-SG-VenbaNeural`). Zero silent fallback.
   - Run per-scene acoustic QA (`pipeline/voice_rotation.py`: `ffprobe`, `RMS >= 0.06`, `std_f0 >= 15 Hz`, gender register check) and auto-retry ONLY failed scenes with a new seed, keeping approved scenes intact. Balance RMS smoothly across duet scenes (`~0.155`).
3. **GOOGLE DRIVE ONLY — GITHUB VIDEO UPLOADS HELD/DISABLED (CRITICAL):**
   - Save completed MP4/video files **ONLY to Google Drive** folder `Indraiya Punithar` (`15qYzCDygxMYFiW_VR9FhrUUqRtI8fIGe`).
   - **NEVER commit, push, or upload `.mp4` / `.wav` video/audio files to GitHub** (`config/automation.json` enforces `"github_video_upload_enabled": false`). Do NOT create new `download-*` branches until explicitly reactivated by the user. Preserve existing branches untouched.
   - Keep GitHub strictly for source code, configs, prompts, scripts, docs, research, and history JSONs.
4. **DAILY 4:00 PM IST (`Asia/Kolkata`) SCHEDULE:**
   - Cloud GitHub Actions workflow: `.github/workflows/daily-indraiya-punithar.yml` (`30 10 * * *` UTC == `16:00 IST`, Drive-only, never pushes videos to GitHub).
   - Local cloud-VM cron: `CRON_TZ=Asia/Kolkata`, `0 16 * * *` invoking idempotent `pipeline/daily_runner.py` (lockfile + `GENERATED_VIDEOS.json` deduplication + `logs/AUTOMATION_LOG.jsonl`).
   - Never mark a task completed if generation or Google Drive upload fails.
5. **Opening & Closing Posters + Unknown Year Rule:**
   - Rounded portrait with double accent border (face never overlapped), English name, bottom-center **`இன்றைய புனிதர்`**, pure Tamil CTA pill (no `•` glyph inside Tamil strings).
   - **UNKNOWN YEAR RULE:** If birth or death year is unknown, **leave it completely blank** (never print `"Unknown"`, `"?"`, or fabricated dates; collapse vertical spacing cleanly).
6. **CLEAN IMAGES ONLY — NO CREDIT/SOURCE TEXT:** Never display museum names, `"Public Domain"`, `"Wikimedia"`, or URL captions on frames (`show_image_credits: false`). Log privately in `assets/asset_licenses.json`.
7. **Unique Daily Colour Theme & Slow Copyright-Free Music:**
   - Never repeat a colour theme (`history/COLOR_THEME_HISTORY.json`).
   - Never repeat slow Public Domain / CC0 real acoustic music (`history/MUSIC_HISTORY.json`); EQ-carve (`-4 dB @ 2.1 kHz`), `highpass=70`, `lowpass=8500`, sidechain-duck under speech, master to **`-14.0 LUFS`**.
8. **Historical Accuracy:** Research from reliable Catholic sources. Never invent dates, miracles, or quotes. Select the highest-priority feast/saint (Solemnity > Feast > Memorial > Optional Memorial).
