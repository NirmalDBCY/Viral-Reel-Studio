# Reference Style Analysis — Indraiya Punithar

> Analysis of all five reference videos in `Style-Reference/` (`temp1.mp4`, `temp2.mp4`, `temp3.mp4`, `temp4.mp4`, `temp5.mp4`).  
> All metrics were extracted directly from the hydrated Git LFS MP4 files via `ffprobe`, OpenCV frame analysis (4 fps sampling), `librosa` audio analysis, and visual inspection of full-resolution frames and timestamped 4×4 contact sheets.

---

## 1. Technical Baseline Across All Five References

| Video | Resolution | FPS | Duration | Major Scene Switches | Avg Scene Span | Light Canvas | Accent Canvas | Dark Canvas | Dominant Accent | Audio Active Ratio | Loudness (EBUR128) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `temp1.mp4` | 720×1280 | 30 | 115.97s | 7 | 14.50s | 71.3% | 28.7% | 0.0% | `#B70034` | 97.1% | `-14.1 LUFS` |
| `temp2.mp4` | 720×1280 | 30 | 110.50s | 7 | 13.81s | 74.9% | 25.1% | 0.0% | `#B70034` | 97.1% | `-14.1 LUFS` |
| `temp3.mp4` | 720×1280 | 30 | 125.47s | 17 | 6.97s | 88.5% | 10.0% | 1.5% | `#B80035` | 93.2% | `-14.1 LUFS` |
| `temp4.mp4` | 720×1280 | 30 | 110.20s | 9 | 11.02s | 94.2% | 5.8% | 0.0% | `#B70034` | 95.5% | `-14.1 LUFS` |
| `temp5.mp4` | 720×1280 | 30 | 117.53s | 11 | 9.79s | 93.7% | 6.3% | 0.0% | `#B70034` | 95.7% | `-14.1 LUFS` |

*For **Indraiya Punithar**, output resolution is upgraded to full **1080×1920** (9:16), 30 FPS, H.264 (`yuv420p`), AAC 48 kHz, mastered to **-14.0 LUFS**, trimmed to the **30–45 second** target Reel length.*

---

## 2. Detailed Visual & Editorial Breakdown (All 14 Criteria)

### 1. Opening Scene & Introduction
- **No slow black fade-in.** Frame 0 opens directly on a bold, high-contrast visual hook — either the rich full-bleed accent canvas with a crisp floating card (`temp1`, `temp2`) or a luminous white canvas with a bold italic serif hero word above a centerpiece framed visual (`temp4`, `temp5`).
- A **thin progress bar (~4 px)** runs along the very top edge (`temp1`, `temp2`) showing storytelling progress immediately.
- **Adaptation for Indraiya Punithar:** Scene 1 (0–4s) is the **fixed signature Opening Preview Poster** on today's deep sacred primary canvas with halftone dot-grid + warm radial glow, large framed saint portrait, bold English saint name (condensed serif), verified birth–death years, and **இன்றைய புனிதர்** anchored at bottom center.

### 2. Video Transitions
- Clean, modern **editorial chapter switches** alternating between Light Canvas (ivory/pearl white), Sacred Accent Canvas (deep theme color), and a brief **Dark Dramatic Interlude** (as seen in `temp3` at ~50% mark).
- Transitions are brisk and silky: soft cross-dissolve / directional slide-fade (0.35–0.50s) with gentle motion blur / blur-to-sharp entrance — **no cheesy spins, cube flips, or harsh flash cuts**.

### 3. Camera Movement
- Subtle, poised documentary drift on every scene — slow steady breathing zoom (`1.00 → 1.07`) and gentle vertical/horizontal pan (`±1.5%` to `±3%`) across paintings and portraits.
- Cards and framed visual plates drift gently in depth separately from the textured backdrop (subtle two-layer parallax).

### 4. Image Zoom & Pan Effects
- Paintings and narrative illustrations are **aspect-ratio preserved** inside rounded floating editorial frames (`border-radius: 28–36 px`, crisp hairline border, soft multi-layered diffuse drop shadow) with slow Ken Burns zoom/pan *inside* the clipped frame so faces are never distorted or awkwardly cropped.

### 5. Cinematic Background Effects
- **Three signature canvas modes** (mirroring `temp1`–`temp5`, never flat solid colors):
  1. **Sacred Accent Canvas** (`temp1`/`temp2` opening & chapter twists): Deep daily primary color with subtle micro **halftone dot-grid pattern** + soft **radial center spotlight glow**.
  2. **Luminous Ivory Canvas** (`temp1`–`temp5` body scenes): Clean warm ivory/white (`#FCFAF6`) with subtle micro dot grid + **soft glowing accent horizon mist rising from the bottom edge** + tiny floating translucent bokeh specks.
  3. **Dramatic Shadow Interlude** (`temp3` emotional climax): Deep midnight shadow sky dissolving into a glowing accent horizon ridge, soft radial halo orb, and drifting luminous dust motes — ideal for martyrdom / sacrifice scenes.

### 6. Text Animation
- **Smooth blur-to-sharp dissolve + slight upward drift (`10–18 px`)** — observed across all 5 videos (`temp1_mid.jpg`, `temp3_early.jpg`, `temp4_end.jpg`).
- **Rule for Tamil Unicode:** NEVER split Tamil strings by raw character index (which corrupts vowel signs `ெ ே ை ொ ோ ௌ` and pulli `்`). Always shape each full Tamil line via **HarfBuzz / RAQM** first, then animate alpha, blur-to-sharp settle, gentle left-to-right feathered sweep, and slight vertical ease-out lift.

### 7. Font Style & Typography
- **References use a striking 3-tier hierarchy:**
  1. **Micro Kicker / Pill Badge:** Small uppercase tracked-out sans-serif inside a rounded pill (`• FEAST DAY • DEC 26`, `• ACTS 6–7`) with a tiny accent dot icon.
  2. **Hero Display Title (English/Latin):** High-contrast **condensed editorial serif italic** (`Instrument Serif` Regular & Italic — matching `temp1`–`temp5` almost identically) mixing upright + italic emphasis words (e.g., `First *Martyr.*`).
  3. **Tamil Title & Narration Subtitles:** **Noto Serif Tamil** (Bold/Regular) for sacred display titles (`இன்றைய புனிதர்`, chapter headers) and **Noto Sans Tamil** (Regular/Bold) for crystal-clear mobile subtitle legibility.

### 8. Subtitle Positioning
- Observed in `temp1` & `temp2`: Centered cleanly in the **lower safe band (`y ≈ 79%–85%`, well inside Instagram Reels UI margins)**, keeping a generous gap below the main visual card (`y ≈ 20%–69%`).
- Short, natural phrases (1–2 lines, ≤ 38–42 Tamil chars per line), subtle translucent backing or soft drop shadow when placed over rich artwork, high contrast against both light and dark canvases.

### 9. Image Placement
- Visuals sit centered in the **middle hero zone (`y ≈ 21%–71%`)** with generous breathable side margins (`72–96 px` at 1080p) — never edge-to-edge cluttered collages.
- Optional contextual pill caption or tiny date/source chip sits cleanly *above* the card frame, never covering the saint's face.

### 10. Background Music
- Consistent, unobtrusive bed sitting quietly underneath speech (`93–97%` total audio activity, zero jarring silence).
- **Adaptation for Indraiya Punithar:** Gentle devotional ambient pad + warm harmonic bell/organ swells synthesized locally (100% copyright-free original audio, sidechain-ducked beneath the narrator so Tamil speech is always effortlessly clear).

### 11. Voice Delivery & Narration Rhythm
- Warm, composed, articulate Tamil storytelling cadence with short natural clauses, micro-pauses at punctuation, and steady volume (`-14 LUFS` normalized).
- No shouting, no commercial hype, no dead gaps.

### 12. Overall Colour Grading
- The references maintain **disciplined 3-color editorial restraint** (one deep bold brand hue + luminous white/ivory + subtle charcoal text). They never use rainbow gradients or chaotic filters.
- **Adaptation for Indraiya Punithar:** We preserve that exact disciplined 3-color restraint per video while rotating a **completely unique sacred colour theme every single day** (tracked in `history/COLOR_THEME_HISTORY.json`). Day 1 (St. Stephen, Dec 26) uses **Royal Sapphire & Antique Gold** — matching his iconic dalmatic in Juan de Juanes's Museo del Prado paintings.

### 13. Video Pacing & Scene Duration
- Adapted from the 110–125s long-form explainers down to **38–43s vertical Reels**:
  - **Scene 1 (0–4.5s):** Opening Preview Poster (accent dot-grid canvas) — immediate visual identity.
  - **Scene 2 (4.5–10.5s):** Introduction (luminous ivory canvas + framed artwork + kicker pill).
  - **Scene 3 (10.5–22.5s):** Life Story & Service (two visual beats alternating ivory/accent card layouts with Ken Burns motion).
  - **Scene 4 (22.5–31.0s):** Faith & Martyrdom (dramatic dark shadow interlude inspired by `temp3_mid.jpg` + Prado martyrdom painting).
  - **Scene 5 (31.0–37.5s):** Spiritual Lesson (luminous ivory canvas + calm Rembrandt/quote card).
  - **Scene 6 (37.5–42.5s):** Closing Poster CTA (accent dot-grid canvas + saint portrait + `இன்றைய புனிதர்` + follow prompt pill).

### 14. Combining Imagery & Motion Elements
- Combine authentic historical paintings, clean solo portrait, minimal editorial pill tags, subtle thin progress bar, chapter-matched lighting transitions, soft particle drift, and crisp Tamil subtitles into one cohesive documentary experience.
- **No copied watermarks or branding:** Zero references to the source channel (`Tamil AI`) anywhere in output graphics, text, metadata, or audio.

---

## 3. Mandatory Revisions (2026-12-27)
- **Unknown Years:** Leave blank on posters — never print `"Unknown birth year"`, `"Unknown"`, or placeholder text.
- **Image Credit Captions:** Removed entirely from rendered video frames (`show_image_credits: false` default). Only clean artwork appears inside each rounded frame; attribution/licensing remains private in `assets/asset_licenses.json`.
- **Voice-Over Direction:** `edge-tts` (`ta-IN-PallaviNeural`) rejected as artificial. Locked provider switched to **ElevenLabs** (`voice/voice_config.json`, awaiting `ELEVENLABS_API_KEY` to lock either a natural free-tier female voice or a cloned male voice from `temp2.mp4`).
