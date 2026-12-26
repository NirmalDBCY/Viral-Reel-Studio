---
name: php-monokai-code-reel
description: >-
  Analyze a song or video song and generate a full-screen 9:16 (1080x1920) 3D
  motion-tracked PHP Monokai coding Reel with Tanglish lyrics for @Vaddakucouple.
  Use when the user asks to create, analyze, or render another song in their PHP
  Monokai coding-reel style.
---

# PHP Monokai 3D Code Reel (`@Vaddakucouple`)

Follow this exact procedure whenever the user uploads a new song/video song and asks for their PHP Monokai coding-reel style.

## Locked Design & Brand Standards

- **Format:** Full-screen `9:16` (`1080x1920`, `30 fps`, `h264` + `aac`, **no outer background**).
- **Theme:** Classic Monokai (`#272822` editor, `#1E1F1C` chrome, `#F92672` PHP tags/keywords/operators, `#A6E22E` methods/accent, `#E6DB74` strings, `#66D9EF` variables, `#FD971F` parameters, `#AE81FF` constants, `#75715E` italic comments).
- **Branding:**
  - Top bar: `@Vaddakucouple` centered **only** (no header subtitle), macOS dots left, 9-bar audio-reactive equalizer right.
  - Tab bar: `php <song_slug>.php •` with PHP pill badge.
  - Status bar: `main   @Vaddakucouple`, live `Ln X, Col Y`, `Tab Size: 2    UTF-8    {} PHP`.
  - Finale: `return "<last_lyric>";` with pink heart icon + fade-in `@VADDAKUCOUPLE` footer.
- **3D Motion Tracking:** Real 3D perspective Euler tilt + beat-reactive zoom + damped camera pan locked to the active typing cursor (`left_pad=110` so line numbers never clip), settling flat/centered for the finale.

## Workflow Steps

1. **Inspect Uploaded Media (`Raw-Footage/` or `Assets/audio/`):**
   ```bash
   .venv/bin/python Scripts/cli.py inspect Raw-Footage/<song_file>
   .venv/bin/python Scripts/beat_analyzer.py --input Raw-Footage/<song_file> --from-video --output Assets/cache/<slug>_beats.json
   ```
2. **Extract & Verify Tanglish Lyrics + Timestamps:**
   - If the input video has on-screen lyrics, extract 2 fps timestamped contact sheets with `ffmpeg` (`fps=2,drawtext=text='%{pts\:flt}s'`) and visually read every phrase + exact start/end seconds with `read_file`.
   - Convert Tamil lyrics into natural **Tanglish** (or use user-supplied Tanglish `.lrc`/lines). Never fabricate unverified sync timestamps.
   - Author `Assets/cache/<slug>_script.json` (`tab_filename`, `brand_name: "Vaddakucouple"`, optional musical-pause `popup_start_sec`/`popup_end_sec`, `static_lines`, `timed_events` ending with `trailing_heart: true`).
3. **Render Full-Screen 9:16 3D MP4:**
   ```bash
   .venv/bin/python Scripts/code_reel_generator.py \
     --audio-source Raw-Footage/<song_file> \
     --script-json Assets/cache/<slug>_script.json \
     --output Export/Vaddakucouple_<Slug>_PHP_Monokai.mp4
   ```
4. **Verify QA & Visual Frames:**
   - Confirm `Export/Vaddakucouple_<Slug>_PHP_Monokai_qa.json` reports `"passed": true`, `actual_resolution: "1080x1920"`, `av_sync_ok: true`, `audio_no_clipping_ok: true`, and `no_black_frames_ok: true`.
   - Extract 3–4 sample frames (`ffmpeg -ss ... -frames:v 1`) and inspect them with `read_file` to verify unclipped line numbers, `@Vaddakucouple` spelling, and finale alignment.
