---
name: poster-3d-efx-reel
description: >-
  Analyze a lyrical/efx reference video and animate a static poster image into
  a 9:16 (1080x1920) 3D parallax Reel with golden bokeh EFX, whip-pan motion
  blur, SFX whooshes/impacts, two-layer condensed kinetic Tanglish lyrics, and
  infinity-loop outro for @Vaddakucouple. Use when the user asks to apply a
  video song's style/EFX/SFX/3D motion onto a poster or image.
---

# 3D Parallax Poster EFX/SFX Reel (`@Vaddakucouple`)

Use this workflow when the user provides a reference video song (in `Style-Reference/`) and a poster/photo (in `Raw-Footage/`), and asks to recreate that song's visual EFX, SFX, 3D motion, and lyric typography on the poster.

## Signature Visual & Audio Elements

- **9:16 Two-Layer 3D Depth Parallax (`1080x1920`):**
  - Layer 1: Blurred warm-graded scaled-to-cover poster backdrop moving at reduced parallax speed.
  - Layer 2: Aspect-preserved sharpened foreground poster (`Lanczos` + `UnsharpMask`) with soft feathered edges driven by true 3D Euler pitch/yaw/roll + beat-reactive zoom.
- **EFX & Transitions:** Floating golden dust bokeh particles, beat-reactive radial sun-flare glow, 3-act camera zoom curve, horizontal whip-pan motion blur on mid-song beat drop, and depth-of-field bokeh blur ramp for the outro.
- **SFX & Audio Mastering:** Synthesized whip-pan air whooshes + sub-bass impact thuds mixed underneath the reference song audio (`amix`), mastered with `loudnorm` (`-14 LUFS`) and `alimiter=limit=0.88:level=disabled`.
- **Two-Layer Kinetic Lyrics:**
  - Hero word: Tall condensed bold (`NimbusSansNarrow-Bold.otf`, golden amber `#E8A838`) revealed in the upper safe sky zone.
  - Echo sub-line: Tracked-out condensed (`LiberationSansNarrow-Regular.ttf`, warm cream `#F8F4E8`) fading in below.
  - Outro: Glowing white infinity `∞` lemniscate morphing into `@Vaddakucouple`.

## Workflow Steps

1. **Inspect Reference Video & Poster:**
   ```bash
   .venv/bin/python Scripts/cli.py inspect Style-Reference/<ref_video>
   .venv/bin/python Scripts/reference_analyzer.py --input Style-Reference/<ref_video> --output Assets/cache/<slug>_style.json
   .venv/bin/python Scripts/beat_analyzer.py --input Style-Reference/<ref_video> --from-video --output Assets/cache/<slug>_beats.json
   ```
2. **Extract 2 fps Contact Sheet & Author `<slug>_lyrics.json`:**
   - Extract `fps=2` timestamped contact sheet from the reference video via `ffmpeg` and read it with `read_file` to map exact lyric phrases, whip-pan transitions, beat drops, and outro start times.
   - Save `Assets/cache/<slug>_lyrics.json` (`duration_sec`, `outro_start_sec`, `whip_pan_times_sec`, `beat_punch_times_sec`, and `lyrics: [{hero, sub, start_sec, end_sec}]`).
3. **Render 9:16 3D Poster Reel:**
   ```bash
   .venv/bin/python Scripts/poster_efx_reel_generator.py \
     --poster Raw-Footage/<poster_image> \
     --audio-source Style-Reference/<ref_video> \
     --lyrics-json Assets/cache/<slug>_lyrics.json \
     --beats-json Assets/cache/<slug>_beats.json \
     --brand-name Vaddakucouple \
     --output Export/Vaddakucouple_<Slug>_Poster_3D.mp4
   ```
4. **Verify QA & Visual Frames:**
   - Check `Export/Vaddakucouple_<Slug>_Poster_3D_qa.json` has `"passed": true` (`1080x1920`, `av_sync_ok: true`, `audio_no_clipping_ok: true`, `no_black_frames_ok: true`).
   - Extract frames at key moments (hero lyric, whip-pan, beat drop, outro) and inspect with `read_file`.
