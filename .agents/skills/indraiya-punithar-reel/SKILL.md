---
name: indraiya-punithar-reel
description: Create daily 9:16 (1080x1920, 30-45s) Tamil Catholic Saint/Solemnity documentary Reels for @IndraiyaPunithar with a unique strong emotional/spiritual trending Tamil opening hook (never repeated, HOOK_HISTORY.json), a fresh unique clear natural human-like young female Tamil VoiceStudio voice per video (NO male voice, VOICE_HISTORY.json), ALL CAPS English 'INDRAIYA PUNITHAR' on the preview image ONLY (Tamil 'இன்றைய புனிதர்' inside video scenes), strict single Google Drive folder storage & Sunday 4:30 PM IST recoverable cleanup (ONLY Indraiya Punithar / 15qYzCDygxMYFiW_VR9FhrUUqRtI8fIGe), daily 4:00 PM IST UTC cron (30 10 * * *), unique slow Public Domain music, unique daily sacred colour themes, blank unknown-year rule, clean image-only artwork frames, and HarfBuzz/RAQM Tamil subtitles.
---
# Indraiya Punithar (இன்றைய புனிதர்) — Daily Catholic Saint Reel Skill

Follow every rule below strictly when researching, scripting, designing, automating, or rendering any daily Reel inside `Indraiya-Punithar/`.

## Mandatory Brand & Automation Rules (Updated 2027-01-02)
1. **Canvas & Specs:** `1080×1920` (9:16), `30 FPS`, H.264 (`yuv420p`, CRF 17), AAC `48 kHz` `192k`, mastered to **`-14.0 LUFS`**, target duration **`30–45 seconds`**.
2. **UNIQUE STRONG EMOTIONAL & SPIRITUAL OPENING HOOK (CRITICAL — NEVER REPEAT):**
   - **Every daily video MUST open with a strong, emotional, spiritual, trend-aware Tamil hook** in the **first 3–5 seconds** tailored to that day's saint/solemnity (curiosity, unexpected historical fact, emotional/relatable question, Scripture mystery, or common misconception).
   - **NEVER repeat a previous hook** — check and record every hook in `Indraiya-Punithar/history/HOOK_HISTORY.json`.
   - Remaining narration flows naturally from the hook **without repeating** the hook's information.
   - Keep every hook historically accurate and faithful to Catholic teaching (zero fabricated miracles or misleading clickbait).
3. **UNIQUE CLEAR NATURAL YOUNG FEMALE TAMIL VOICE PER VIDEO (NO MALE VOICE — CRITICAL):**
   - Create a **fresh, unique young adult female Tamil VoiceStudio profile** (`pipeline/voice_rotation.py:create_unique_voicestudio_profiles`) for each new video and record it in `history/VOICE_HISTORY.json` — **never reuse a profile ID across videos** unless explicitly instructed.
   - **NO male voice** (`male_voice_allowed: false`).
   - Delivery MUST sound **clear, natural, fluent, warm, emotional, and human-like — NEVER AI-generated, artificial, or robotic**.
   - **PERMANENTLY BANNED:** Flat `edge-tts` voices (`ta-IN-PallaviNeural`, `ta-SG-VenbaNeural`). Zero silent fallback (`fallback_allowed: false`).
   - Run per-scene acoustic QA (`check_scene_audio_qa`: `RMS >= 0.06`, `std_f0 >= 15 Hz`, female register `median_f0 >= 160 Hz`). Auto-retry **only** failed scenes with a new seed, keeping approved scenes intact. Level RMS uniformly (`~0.155`).
4. **PREVIEW IMAGE VS VIDEO TITLE RULE (CRITICAL):**
   - **Standalone Preview Image (`is_preview=True`) ONLY:** Display **`INDRAIYA PUNITHAR`** in **ALL CAPS** English (`Instrument Serif`, auto-fit within safe margins) at bottom center — **REMOVE** Tamil **`இன்றைய புனிதர்`** from the preview image only.
   - **Video Scene 1 & Scene 6 (`is_preview=False`):** Keep exact Tamil **`இன்றைய புனிதர்`** (`Noto Serif Tamil Bold`). Auto-fit `saint_name_en` to `<= 900px` wide.
5. **UNKNOWN YEAR RULE:** If birth/death year is unknown or not applicable (e.g., a Solemnity), **leave it completely blank** (never print `"Unknown"`, `"?"`, or fabricated dates; collapse spacing cleanly).
6. **CLEAN IMAGES ONLY — NO CREDIT/SOURCE TEXT:** Never display museum names, `"Public Domain"`, `"Wikimedia"`, or URL captions on frames (`show_image_credits: false`). Log privately in `assets/asset_licenses.json`.
7. **STRICT SINGLE GOOGLE DRIVE FOLDER ONLY — GITHUB VIDEO UPLOADS HELD/DISABLED (CRITICAL):**
   - **STRICT ORDER:** Work **ONLY** inside the single Google Drive folder **`Indraiya Punithar`** (ID: **`15qYzCDygxMYFiW_VR9FhrUUqRtI8fIGe`**). **NEVER inspect, move, modify, or delete any other Drive folder or file.** `pipeline/drive_cleanup.py` enforces this via hard ID + live folder-name verification.
   - **NEVER commit, push, or upload `.mp4` / `.wav` / `.mp3` files to GitHub** (`github_video_upload_enabled: false`). Do NOT create new `download-*` branches until explicitly reactivated by the user.
   - Both `daily_runner.py` and `drive_cleanup.py` include retry/backoff for transient Drive API `403 RATE_LIMIT_EXCEEDED` errors and log timestamped runs (`logs/AUTOMATION_LOG.jsonl`, `logs/DRIVE_CLEANUP_LOG.jsonl`).
8. **DAILY 4:00 PM IST & SUNDAY 4:30 PM IST CLEANUP (UTC CRON ON UBUNTU):**
   - Ubuntu 24.04 Vixie `cron` ignores `CRON_TZ` on an `Etc/UTC` host, so VM crontab uses **explicit UTC equivalents** with `PATH=/opt/antigravity/bin:...`:
     - Daily generation: **`30 10 * * *`** UTC == **4:00 PM IST daily** (`pipeline/daily_runner.py`, uploads both MP4 + preview PNG and updates `GENERATED_VIDEOS.json`).
     - Weekly cleanup: **`0 11 * * 0`** UTC == **4:30 PM IST Sundays** (`pipeline/drive_cleanup.py --apply`, moves media strictly older than **`7 days`** inside `15qYzCDygxMYFiW_VR9FhrUUqRtI8fIGe` to **recoverable Drive Trash ONLY** — never `empty-trash`, tracked in `history/DRIVE_CLEANUP_HISTORY.json`).
9. **Unique Daily Colour Theme & Slow Copyright-Free Music:**
   - Never repeat a colour theme (`history/COLOR_THEME_HISTORY.json`).
   - Never repeat slow Public Domain / CC0 acoustic music (`history/MUSIC_HISTORY.json`); EQ-carve, sidechain-duck under speech, master to **`-14.0 LUFS`**.
10. **Historical & Liturgical Accuracy:** Verify feast ranks from reliable Catholic sources (Solemnity > Feast > Memorial > Optional Memorial). Never invent dates, miracles, or quotes.
