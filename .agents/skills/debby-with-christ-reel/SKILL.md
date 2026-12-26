---
name: debby-with-christ-reel
description: Generate a 9:16 (1080x1920) Tamil Christian lyrical Reel for @DebbyWithChrist using the saved signature illustrated-poster style, Noto Serif Tamil + Noto Sans Tamil pairing, Luminous Ivory & Sacred Antique Gold palette, tone-reactive glow/reveal animation, and tiny Debby With Christ watermark.
---

# Debby With Christ — Signature Lyrical Reel Workflow

Always load and enforce the saved style profile at:
`/home/nirmal/Viral-Reel-Studio/Assets/styles/debby_with_christ_style.json`

## Brand Constants (Never Override Unless Explicitly Asked)
- **Instagram Page / Watermark**: `Debby With Christ` (tiny italic serif `P052-Italic.otf`, 22px, `#FFF6E5` @ 94% opacity with warm `#F2C464` golden glow halo + `#050A14` contrast shadow, bottom-left safe zone `x=58, y=1812`)
- **Primary Tamil Font (Line 1)**: `Assets/fonts/Kavivanar-Regular.ttf` (creative handwritten calligraphic Tamil), **Luminous Pearl Ivory (`#FFF6E5`)** with soft golden halo (`#E8B85C`)
- **Secondary Tamil Font (Line 2)**: `Assets/fonts/TiroTamil-Italic.ttf` (classical literary Tamil serif italic), **Sacred Antique Gold (`#F2C464`)** with soft warm amber glow (`#B87A24`)
- **Text Shaping Rule**: ALWAYS pass `layout_engine=ImageFont.Layout.RAQM` in Pillow and NEVER split Tamil Unicode strings by raw character index — animate a feathered left-to-right sweep + blur-to-sharp dissolve on the fully shaped line image so Tamil vowel signs (`ெ ே ை ொ ோ ௌ`) and pulli (`்`) are 100% spotless.

## Production Pipeline
1. **Extract audio** from the input video in `Raw-Footage/` (`44.1kHz` stereo WAV).
2. **Transcribe & verify Tamil lyrics** (cross-check source video frames if text is present + Whisper + beat/onset energy analysis — never ship unchecked Whisper Tamil spellings).
3. **Generate a unique 9:16 illustrated Jesus poster** matching the bold comic/vector inked illustration style (clean dark ink contours, cel-shaded warm rim lighting, deep midnight sapphire `#081324` → twilight indigo `#162542` → golden aura `#D9A24A`, subject in lower ~62%, clean open negative space in upper ~38%, zero baked-in text/watermarks).
4. **Build the lyrics timeline JSON** pairing phrases into Line 1 (hero phrase) + Line 2 (continuation on the sung beat) with a `mood` preset from `tone_presets`.
5. **Render** using `/home/nirmal/Viral-Reel-Studio/Scripts/debby_lyrical_reel.py`:
   ```bash
   .venv/bin/python Scripts/debby_lyrical_reel.py \
     --poster /path/to/poster.png \
     --audio /path/to/audio.wav \
     --lyrics /path/to/lyrics.json \
     --out Export/DebbyWithChrist_<Title>.mp4
   ```
6. **QA verify** by inspecting rendered keyframes across every Tamil lyric card (confirm zero spelling/shaping errors, clean spacing, watermark visibility, and audio sync) and checking `ffprobe` specs (`1080x1920`, `30fps`, `h264`, `yuv420p`, `aac`).
