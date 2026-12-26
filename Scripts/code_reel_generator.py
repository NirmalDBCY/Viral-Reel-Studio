#!/usr/bin/env python3
"""Full-screen 9:16 3D motion-tracked PHP Monokai coding Reel generator."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any

import cv2
import librosa
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.analyzers.media_inspector import inspect_media  # noqa: E402
from Scripts.audio_mastering import build_mastering_chain  # noqa: E402
from Scripts.beat_analyzer import _load_mono_audio  # noqa: E402
from Scripts.config.paths import EXPORT_DIR, STYLE_REFERENCE_DIR  # noqa: E402
from Scripts.final_renderer import verify_final_export  # noqa: E402

FONT_MONO_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_MONO_ITALIC = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Oblique.ttf"
FONT_UI_REG = "/usr/share/fonts/truetype/lato/Lato-Regular.ttf"
FONT_UI_BOLD = "/usr/share/fonts/truetype/lato/Lato-Bold.ttf"

# Classic Monokai Palette (RGB)
MONOKAI = {
    "bg": (39, 40, 34),           # #272822
    "chrome": (30, 31, 28),       # #1E1F1C
    "tab_active": (39, 40, 34),   # #272822
    "tab_bar": (26, 27, 24),      # #1A1B18
    "active_line": (62, 61, 50),  # #3E3D32
    "border": (73, 72, 62),       # #49483E
    "fg": (248, 248, 242),        # #F8F8F2
    "comment": (117, 113, 94),    # #75715E
    "keyword": (249, 38, 114),    # #F92672 (pink/magenta)
    "function": (166, 226, 46),   # #A6E22E (lime green)
    "string": (230, 219, 116),    # #E6DB74 (warm yellow)
    "variable": (102, 217, 239),  # #66D9EF (cyan)
    "param": (253, 151, 31),      # #FD971F (orange)
    "constant": (174, 129, 255),  # #AE81FF (purple)
    "cursor": (248, 248, 240),
    "accent": (166, 226, 46),     # #A6E22E
    "php_badge": (119, 123, 180), # #777BB4
    "punct": (248, 248, 242),
    "active_border": (73, 72, 62),
}
MONOKAI_BG_BGR = (MONOKAI["bg"][2], MONOKAI["bg"][1], MONOKAI["bg"][0])

# Neon Dark Glow Palette inspired by code1.mp4 / code2.mp4
GLOW_PALETTE = {
    "bg": (6, 8, 13),              # #06080D deep obsidian
    "chrome": (10, 13, 22),        # #0A0D16 midnight bar
    "tab_active": (14, 19, 31),
    "tab_bar": (8, 11, 18),
    "active_line": (14, 20, 34),   # glassy dark highlight strip
    "active_border": (56, 86, 142),
    "border": (32, 42, 68),
    "fg": (236, 244, 255),         # luminous cool white
    "comment": (112, 128, 165),
    "keyword": (255, 76, 146),     # neon pink-rose
    "function": (92, 220, 255),    # electric cyan
    "string": (255, 218, 128),     # warm glowing amber-gold
    "variable": (208, 136, 255),   # electric violet
    "param": (95, 242, 190),       # neon mint-teal
    "constant": (168, 150, 255),
    "cursor": (255, 255, 255),
    "accent": (92, 220, 255),      # cyan glow accent
    "php_badge": (104, 118, 245),
    "punct": (95, 242, 190),       # glowing mint punctuation ();
}


def get_palette(style: str) -> dict[str, tuple[int, int, int]]:
    """Return theme palette dictionary for the requested visual style."""
    return GLOW_PALETTE if style == "glow" else MONOKAI

PHP_KEYWORDS = {
    "<?php",
    "use",
    "function",
    "if",
    "else",
    "elseif",
    "while",
    "for",
    "foreach",
    "return",
    "new",
    "as",
}
PHP_CONSTANTS = {"null", "true", "false"}

TOKEN_RE = re.compile(
    r"(//.*$)"                              # 1: single-line comment
    r"|(\<\?php)"                           # 2: PHP open tag
    r"|(\"(?:\\.|[^\"])*\")"                # 3: double-quoted string
    r"|(\$[A-Za-z_][A-Za-z0-9_]*)"          # 4: variable
    r"|(->|===|!==|=>|==|=|;|[{}().,:\\])"  # 5: operators & punctuation
    r"|([A-Za-z_][A-Za-z0-9_]*)"            # 6: identifier / keyword
    r"|(\s+)"                               # 7: whitespace
)


@dataclass(frozen=True)
class TypingLineEvent:
    """Single PHP line with exact song-synced typing window."""

    line_number: int
    text: str
    start_sec: float
    end_sec: float
    pre_typed: bool = False
    trailing_heart: bool = False
    initial_chars: int = 0


def load_script_from_json(script_path: Path) -> tuple[list[TypingLineEvent], dict[str, Any]]:
    """Load custom Tanglish/PHP typing script and metadata from JSON."""
    data = json.loads(script_path.expanduser().resolve().read_text(encoding="utf-8"))
    events: list[TypingLineEvent] = []
    for item in data.get("static_lines") or []:
        events.append(
            TypingLineEvent(
                line_number=int(item["line_number"]),
                text=str(item["text"]),
                start_sec=0.0,
                end_sec=0.0,
                pre_typed=True,
            )
        )
    for item in data.get("timed_events") or []:
        events.append(
            TypingLineEvent(
                line_number=int(item["line_number"]),
                text=str(item["text"]),
                start_sec=float(item["start_sec"]),
                end_sec=float(item["end_sec"]),
                pre_typed=False,
                trailing_heart=bool(item.get("trailing_heart", False)),
                initial_chars=int(item.get("initial_chars", 0)),
            )
        )
    return events, data


def build_song_synced_php_script() -> list[TypingLineEvent]:
    """PHP Monokai script timed 1:1 to the reference song lyrics (0.0s .. 40.13s)."""
    static_lines = [
        (1, "<?php"),
        (2, "use Feelings\\{Wind, Distance};"),
        (3, ""),
        (4, "function pesamale($you, $me) {"),
        (5, "  $heart = $me->heart;"),
        (6, "  $eyes  = $me->eyes;"),
        (7, "  $soul  = $me->soul;"),
        (8, "  $words = null;"),
        (9, ""),
        (10, "  // What I never said out loud"),
    ]
    events: list[TypingLineEvent] = [
        TypingLineEvent(ln, txt, 0.0, 0.0, pre_typed=True) for ln, txt in static_lines
    ]

    timed: list[tuple[int, str, float, float, bool, int]] = [
        (11, '  $heart->ask("Kaadhal varaadho");', 0.00, 1.35, False, 15),
        (12, '  $distance->ask("Dooram pogaadho");', 1.40, 3.05, False, 0),
        (13, '  $eyes->ask("Kangal yengaadho");', 3.10, 4.75, False, 0),
        (14, '  $wind->whisper("Kaatril");', 4.80, 6.00, False, 0),
        (15, "", 6.00, 6.10, False, 0),
        (16, "  // Some feelings need no words", 6.10, 6.80, False, 0),
        (17, "  if ($words === null) {", 6.80, 7.45, False, 0),
        (18, '    $you->whisper("Pesamale");', 7.50, 9.25, False, 0),
        (19, '    $heart->ask("Kaadhal varaadho");', 10.30, 13.00, False, 0),
        (20, "  }", 13.00, 13.30, False, 0),
        (21, "", 13.30, 14.00, False, 0),
        (22, "  if ($you->stay()) {", 14.00, 14.70, False, 0),
        (23, '    $soul->feel("Neengamale");', 14.75, 17.00, False, 0),
        (24, "    $distance->ask(", 17.25, 18.20, False, 0),
        (25, '      "Dhooram pogadho"', 18.25, 19.75, False, 0),
        (26, "    );", 20.75, 21.10, False, 0),
        (27, "  }", 21.10, 21.25, False, 0),
        (28, "", 21.25, 21.30, False, 0),
        (29, "  while ($heart->beats()) {", 21.30, 21.85, False, 0),
        (30, '    $heart->ask("Kaadhal varaadho");', 21.90, 23.60, False, 0),
        (31, '    $distance->ask("Dhooram pogaadho");', 23.65, 25.35, False, 0),
        (32, '    $eyes->ask("Kangal yengaadho");', 25.40, 27.30, False, 0),
        (33, '    $wind->sing("Kaatril karaiyadho");', 27.35, 28.95, False, 0),
        (34, "", 28.95, 29.00, False, 0),
        (35, "    // Still asking...", 29.00, 29.60, False, 0),
        (36, '    $heart->ask("Kaadhal varaadho");', 29.65, 31.15, False, 0),
        (37, '    $distance->ask("Dhooram pogaadho");', 31.20, 33.00, False, 0),
        (38, '    $eyes->ask("Kangal yengaadho");', 33.05, 35.00, False, 0),
        (39, '    $wind->sing("Kaatril karaiyadho");', 35.05, 37.35, False, 0),
        (40, "  }", 37.35, 37.55, False, 0),
        (41, "", 37.55, 37.60, False, 0),
        (42, '  return "Forever in my heart";', 37.60, 38.75, True, 0),
        (43, "}", 38.75, 39.00, False, 0),
    ]
    for ln, txt, st, en, heart, init_c in timed:
        events.append(
            TypingLineEvent(ln, txt, st, en, pre_typed=False, trailing_heart=heart, initial_chars=init_c)
        )
    return events


def tokenize_php_line(
    line: str,
    palette: dict[str, tuple[int, int, int]] | None = None,
) -> list[tuple[str, tuple[int, int, int], bool]]:
    """Tokenize a PHP line into (text, rgb_color, is_italic) spans using the active palette."""
    pal = palette or MONOKAI
    if not line:
        return []

    tokens: list[tuple[str, tuple[int, int, int], bool]] = []
    prev_sig = ""
    pos = 0
    for m in TOKEN_RE.finditer(line):
        if m.start() > pos:
            tokens.append((line[pos : m.start()], pal["fg"], False))
        pos = m.end()

        comment, php_tag, string_lit, var, op, ident, ws = m.groups()
        if ws:
            tokens.append((ws, pal["fg"], False))
            continue
        if comment:
            tokens.append((comment, pal["comment"], True))
            continue
        if php_tag:
            tokens.append((php_tag, pal["keyword"], False))
            prev_sig = php_tag
            continue
        if string_lit:
            tokens.append((string_lit, pal["string"], False))
            prev_sig = string_lit
            continue
        if var:
            color = (
                pal["param"]
                if prev_sig in {"function", "(", ","} and ("pesamale" in line or "function " in line)
                else pal["variable"]
            )
            tokens.append((var, color, False))
            prev_sig = var
            continue
        if op:
            if op in {"->", "===", "!==", "=>", "==", "="}:
                color = pal["keyword"]
            elif op in {"(", ")", ";", "{", "}"}:
                color = pal.get("punct", pal["fg"])
            else:
                color = pal["fg"]
            tokens.append((op, color, False))
            prev_sig = op
            continue
        if ident:
            if ident in PHP_KEYWORDS:
                color = pal["keyword"]
            elif ident in PHP_CONSTANTS:
                color = pal["constant"]
            elif prev_sig in {"->", "function"}:
                color = pal["function"]
            elif ident[0].isupper():
                color = pal["variable"]
            else:
                color = pal["fg"]
            tokens.append((ident, color, False))
            prev_sig = ident

    if pos < len(line):
        tokens.append((line[pos:], pal["fg"], False))
    return tokens


def _blend_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    a = min(max(alpha, 0.0), 1.0)
    return (
        int(round(c1[0] * a + c2[0] * (1.0 - a))),
        int(round(c1[1] * a + c2[1] * (1.0 - a))),
        int(round(c1[2] * a + c2[2] * (1.0 - a))),
    )


def _extract_audio_energy_curve(audio_source: Path, fps: float, duration_sec: float) -> np.ndarray:
    """Compute smoothed per-frame RMS energy in [0.0, 1.0] for reactive UI & beat zoom."""
    total_frames = max(1, int(round(duration_sec * fps)))
    try:
        y, sr = _load_mono_audio(audio_source, target_sr=22050)
        hop = max(256, int(round(sr / fps)))
        rms = librosa.feature.rms(y=y, hop_length=hop)[0]
        if len(rms) == 0:
            return np.full(total_frames, 0.35, dtype=np.float32)
        p95 = float(np.percentile(rms, 95)) or 1.0
        norm = np.clip(rms / p95, 0.08, 1.0)
        x_old = np.linspace(0.0, 1.0, len(norm))
        x_new = np.linspace(0.0, 1.0, total_frames)
        return np.interp(x_new, x_old, norm).astype(np.float32)
    except Exception:
        return np.full(total_frames, 0.35, dtype=np.float32)


def _draw_heart_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, size: int, color: tuple[int, int, int]) -> None:
    r = max(4, size // 3)
    draw.ellipse([cx - r - r // 2 + 2, cy - r, cx + 2, cy + r // 2], fill=color)
    draw.ellipse([cx - 2, cy - r, cx + r + r // 2 - 2, cy + r // 2], fill=color)
    draw.polygon(
        [(cx - r - r // 2 + 3, cy - 1), (cx + r + r // 2 - 3, cy - 1), (cx, cy + size // 2 + 3)],
        fill=color,
    )


def _draw_php_badge(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    font_small: ImageFont.FreeTypeFont,
    badge_color: tuple[int, int, int] = MONOKAI["php_badge"],
) -> None:
    draw.rounded_rectangle([x, y, x + 44, y + 26], radius=7, fill=badge_color)
    draw.text((x + 7, y + 3), "php", font=font_small, fill=(255, 255, 255))


def _build_glow_backdrop_and_vignette(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    """Create a deep obsidian background RGB array and edge depth-of-field vignette."""
    yy, xx = np.mgrid[0:h, 0:w]
    nx = (xx - w * 0.5) / (w * 0.5)
    ny = (yy - h * 0.5) / (h * 0.5)
    radial = np.clip(1.0 - 0.55 * (nx * nx + ny * ny), 0.15, 1.0)
    bg = np.zeros((h, w, 3), dtype=np.float32)
    bg[:, :, 0] = 5.0 + 7.0 * radial
    bg[:, :, 1] = 7.0 + 9.0 * radial
    bg[:, :, 2] = 12.0 + 14.0 * radial

    # Soft vertical + edge lens vignette so far-away top/bottom edges melt into obsidian
    vig = np.clip(1.0 - 0.34 * (ny ** 2) - 0.18 * (nx ** 2), 0.32, 1.0).astype(np.float32)
    return np.clip(bg, 0, 255).astype(np.uint8), vig[:, :, None]


def _build_stardust_particles(w: int, h: int, count: int = 75) -> list[tuple[float, float, float, float, int, tuple[int, int, int]]]:
    """Generate deterministic ambient floating micro-particles for dark space glow style."""
    rng = np.random.default_rng(4207)
    colors = [(230, 240, 255), (140, 220, 255), (255, 195, 140), (220, 165, 255)]
    out = []
    for i in range(count):
        x0 = float(rng.uniform(0, w))
        y0 = float(rng.uniform(0, h))
        vx = float(rng.uniform(-6.0, 6.0))
        vy = float(rng.uniform(-16.0, -4.5))
        radius = int(rng.choice([1, 1, 1, 2, 2]))
        col = colors[i % len(colors)]
        out.append((x0, y0, vx, vy, radius, col))
    return out


def _compose_glow_frame(
    text_rgb: np.ndarray,
    backdrop_rgb: np.ndarray,
    vignette_mask: np.ndarray,
    particles: list[tuple[float, float, float, float, int, tuple[int, int, int]]],
    t: float,
    beat_energy: float,
    finale_blend: float,
) -> np.ndarray:
    """Apply multi-pass neon Gaussian bloom, stardust particles, and lens vignette in RGB."""
    h, w, _ = text_rgb.shape
    half_w, half_h = max(1, w // 2), max(1, h // 2)
    small = cv2.resize(text_rgb, (half_w, half_h), interpolation=cv2.INTER_AREA)
    tight_glow = cv2.GaussianBlur(small, (9, 9), 3.2)
    wide_glow = cv2.GaussianBlur(small, (25, 25), 9.5)

    bloom_half = cv2.addWeighted(tight_glow, 0.90 + 0.20 * beat_energy, wide_glow, 0.65, 0.0)
    bloom_full = cv2.resize(bloom_half, (w, h), interpolation=cv2.INTER_LINEAR)

    composed = backdrop_rgb.copy()
    for x0, y0, vx, vy, radius, col in particles:
        px = int((x0 + vx * t) % w)
        py = int((y0 + vy * t) % h)
        fade = 0.45 + 0.45 * math.sin(t * 2.1 + x0 * 0.03)
        pcol = (
            int(col[0] * fade * 0.55),
            int(col[1] * fade * 0.55),
            int(col[2] * fade * 0.55),
        )
        cv2.circle(composed, (px, py), radius, pcol, -1, lineType=cv2.LINE_AA)

    composed = cv2.add(composed, bloom_full)
    composed = cv2.add(composed, text_rgb)
    # Apply gentle optical vignette during 3D macro tracking, relaxing slightly at finale
    vig_strength = 1.0 - finale_blend * 0.35
    effective_vig = vignette_mask * vig_strength + (1.0 - vig_strength)
    return np.clip(composed.astype(np.float32) * effective_vig, 0, 255).astype(np.uint8)


def _compute_editor_state_at_time(
    events: list[TypingLineEvent],
    t: float,
) -> tuple[list[tuple[int, str, bool]], int, int, bool]:
    """Return (visible_lines_up_to_cursor, active_line_num, cursor_col, show_heart)."""
    lines_out: list[tuple[int, str, bool]] = []
    active_line_num = 11
    cursor_col = 1
    show_heart = False

    for ev in events:
        if ev.pre_typed:
            lines_out.append((ev.line_number, ev.text, False))
            continue
        if t < ev.start_sec:
            break
        if t >= ev.end_sec:
            lines_out.append((ev.line_number, ev.text, ev.trailing_heart))
            active_line_num = ev.line_number
            cursor_col = len(ev.text) + 1
            if ev.trailing_heart:
                show_heart = True
        else:
            span = max(0.05, ev.end_sec - ev.start_sec)
            frac = min(1.0, max(0.0, (t - ev.start_sec) / span))
            remaining_chars = max(0, len(ev.text) - ev.initial_chars)
            n_chars = ev.initial_chars + int(math.floor(frac * remaining_chars))
            partial = ev.text[:n_chars]
            lines_out.append((ev.line_number, partial, False))
            active_line_num = ev.line_number
            cursor_col = len(partial) + 1
            break

    return lines_out, active_line_num, cursor_col, show_heart


def _build_3d_viewport_homography(
    src_w: int,
    src_h: int,
    view_w: int,
    view_h: int,
    cursor_x: float,
    cursor_y: float,
    t: float,
    total_dur: float,
    beat_energy: float,
    style: str = "monokai",
) -> np.ndarray:
    """Project the code surface in true 3D perspective tracking the active lyric cursor."""
    finale_blend = min(1.0, max(0.0, (t - (total_dur - 2.6)) / 2.2))

    # 3D Euler tilt angles (degrees) creating clear depth & dynamic sweep
    if style == "glow":
        yaw_deg = (1.0 - finale_blend) * (12.5 * math.sin(t * 0.52 + 0.4) - 2.0)
        pitch_deg = (1.0 - finale_blend) * (7.2 * math.cos(t * 0.40) - 2.2)
        roll_deg = (1.0 - finale_blend) * (4.0 * math.sin(t * 0.34 - 0.25))
    else:
        yaw_deg = (1.0 - finale_blend) * (7.2 * math.sin(t * 0.44 + 0.5))
        pitch_deg = (1.0 - finale_blend) * (4.6 * math.cos(t * 0.36) - 1.8)
        roll_deg = (1.0 - finale_blend) * (1.6 * math.sin(t * 0.28 - 0.3))

    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    roll = math.radians(roll_deg)

    rx = np.array(
        [[1, 0, 0], [0, math.cos(pitch), -math.sin(pitch)], [0, math.sin(pitch), math.cos(pitch)]],
        dtype=np.float64,
    )
    ry = np.array(
        [[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]],
        dtype=np.float64,
    )
    rz = np.array(
        [[math.cos(roll), -math.sin(roll), 0], [math.sin(roll), math.cos(roll), 0], [0, 0, 1]],
        dtype=np.float64,
    )
    rot = rz @ ry @ rx

    # Motion tracking: smoothly pan camera toward active lyric cursor
    track_strength = 1.0 - finale_blend
    if style == "glow":
        # Expressive macro-lens zoom & gimbal-style cursor motion tracking like code1.mp4/code2.mp4
        finale_zoom = min(1.0, float(view_w) / max(float(src_w), 1.0))
        base_zoom = (1.20 * (1.0 - finale_blend)) + (finale_zoom * finale_blend) + (0.055 * beat_energy * track_strength)
        hw = src_w / 2.0
        target_view_x = view_w * 0.62
        desired_pan_x = (target_view_x - view_w / 2.0) - (cursor_x - hw) * base_zoom
        # Keep left code edge safely visible near line starts; follow long lines cleanly right
        pan_x = max(-185.0, min(145.0, desired_pan_x)) * track_strength
        norm_cy = (cursor_y / max(src_h, 1)) - 0.48
        pan_y = max(-220.0, min(180.0, -norm_cy * 440.0 * track_strength))
        focal = 1320.0
    else:
        norm_cx = (cursor_x / max(src_w, 1)) - 0.5
        norm_cy = (cursor_y / max(src_h, 1)) - 0.5
        pan_x = max(-75.0, min(18.0, -norm_cx * 95.0 * track_strength))
        pan_y = max(-90.0, min(90.0, -norm_cy * 125.0 * track_strength))
        base_zoom = 1.08 - 0.08 * finale_blend + 0.018 * beat_energy * track_strength
        focal = 1500.0
    cam_z = focal / base_zoom

    hw, hh = src_w / 2.0, src_h / 2.0
    corners_3d = np.array(
        [[-hw, -hh, 0.0], [hw, -hh, 0.0], [hw, hh, 0.0], [-hw, hh, 0.0]],
        dtype=np.float64,
    )
    rotated = (rot @ corners_3d.T).T

    dst_pts = np.zeros((4, 2), dtype=np.float32)
    out_cx = view_w / 2.0 + pan_x
    out_cy = view_h / 2.0 + pan_y
    for i in range(4):
        x3, y3, z3 = rotated[i]
        denom = max(200.0, cam_z + z3)
        dst_pts[i, 0] = float(out_cx + (x3 * focal) / denom)
        dst_pts[i, 1] = float(out_cy + (y3 * focal) / denom)

    src_pts = np.float32([[0, 0], [src_w, 0], [src_w, src_h], [0, src_h]])
    return cv2.getPerspectiveTransform(src_pts, dst_pts)


def generate_php_monokai_reel(
    audio_source_path: str | Path,
    output_path: str | Path,
    brand_name: str = "Vaddakucouple",
    tab_filename: str = "pesamale.php",
    script_json_path: str | Path | None = None,
    preview_mode: bool = False,
    music_volume: float = 0.90,
    preset_speed: str | None = None,
    crf: int | None = None,
    run_qa: bool = True,
    style: str = "monokai",
) -> dict[str, Any]:
    """Render full-screen 9:16 3D motion-tracked PHP coding Reel synced to audio."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found on PATH")

    src_audio = Path(audio_source_path).expanduser().resolve()
    info = inspect_media(src_audio)
    if not info.has_audio or info.duration <= 0.0:
        raise ValueError(f"Audio source has no valid audio stream: {src_audio}")

    duration_sec = round(info.duration, 3)
    fps = 30
    total_frames = max(1, int(round(duration_sec * fps)))

    # Strict 9:16 full-screen coding panel (no outer backdrop)
    canvas_w, canvas_h = 1080, 1920
    out_w, out_h = (540, 960) if preview_mode else (1080, 1920)
    enc_preset = preset_speed or ("ultrafast" if preview_mode else "medium")
    enc_crf = crf if crf is not None else (26 if preview_mode else 18)

    title_h = 74
    tab_h = 68
    status_h = 64
    code_top = title_h + tab_h
    code_bottom = canvas_h - status_h
    view_w = canvas_w
    view_h = code_bottom - code_top  # 1714 px full-screen code viewport

    popup_start = 19.8
    popup_end = 20.9
    if script_json_path is not None:
        events, script_meta = load_script_from_json(Path(script_json_path))
        tab_filename = str(script_meta.get("tab_filename") or tab_filename)
        brand_name = str(script_meta.get("brand_name") or brand_name)
        popup_start = float(script_meta.get("popup_start_sec", popup_start))
        popup_end = float(script_meta.get("popup_end_sec", popup_end))
        if style == "monokai" and script_meta.get("style"):
            style = str(script_meta.get("style"))
    else:
        events = build_song_synced_php_script()

    is_glow = style == "glow"
    pal = get_palette(style)
    bg_bgr = (pal["bg"][2], pal["bg"][1], pal["bg"][0])

    # Slightly wider code canvas so 3D tilt/pan never exposes edges
    src_code_w = 1140 if is_glow else 1180
    src_code_h = view_h
    left_pad = 90 if is_glow else 110
    gutter_w = 62 if is_glow else 70
    line_height = 54 if is_glow else 50
    code_font_sz = 31 if is_glow else 29

    f_code_reg = ImageFont.truetype(FONT_MONO_REG, code_font_sz)
    f_code_ital = ImageFont.truetype(FONT_MONO_ITALIC, code_font_sz)
    f_ln = ImageFont.truetype(FONT_MONO_REG, 22 if is_glow else 23)
    f_ui_reg = ImageFont.truetype(FONT_UI_REG, 24)
    f_ui_bold = ImageFont.truetype(FONT_UI_BOLD, 25)
    f_badge = ImageFont.truetype(FONT_UI_BOLD, 17)
    f_footer = ImageFont.truetype(FONT_MONO_REG, 26 if is_glow else 24)

    tokenized_cache = {ev.line_number: tokenize_php_line(ev.text, palette=pal) for ev in events}
    energy_curve = _extract_audio_energy_curve(src_audio, fps=float(fps), duration_sec=duration_sec)

    code_base_rgb = Image.new("RGB", (src_code_w, src_code_h), (0, 0, 0) if is_glow else pal["bg"])
    glow_backdrop_rgb, glow_vignette = (
        _build_glow_backdrop_and_vignette(src_code_w, src_code_h)
        if is_glow
        else (None, None)
    )
    glow_particles = _build_stardust_particles(src_code_w, src_code_h) if is_glow else []

    # Pre-render static parts of top header + tab bar + bottom status bar onto full-screen frame
    chrome_frame = Image.new("RGB", (canvas_w, canvas_h), pal["bg"])
    ch_draw = ImageDraw.Draw(chrome_frame)
    ch_draw.rectangle([0, 0, canvas_w - 1, title_h], fill=pal["chrome"])
    ch_draw.rectangle([0, title_h, canvas_w - 1, code_top], fill=pal["tab_bar"])
    ch_draw.line([0, code_top, canvas_w - 1, code_top], fill=pal["border"], width=1)

    for di, dot_col in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        dx = 36 + di * 30
        dy = 37
        ch_draw.ellipse([dx - 9, dy - 9, dx + 9, dy + 9], fill=dot_col)

    header_title = f"@{brand_name}"
    tw = ch_draw.textlength(header_title, font=f_ui_bold)
    ch_draw.text((int((canvas_w - tw) / 2), 23), header_title, font=f_ui_bold, fill=pal["fg"])

    tab_w = 300
    ch_draw.rectangle([0, title_h, tab_w, code_top], fill=pal["tab_active"])
    ch_draw.rectangle([0, title_h, tab_w, title_h + 4], fill=pal["accent"])
    _draw_php_badge(ch_draw, 24, title_h + 21, f_badge, badge_color=pal["php_badge"])
    ch_draw.text((80, title_h + 19), f"{tab_filename}  •", font=f_ui_bold, fill=pal["fg"])

    rx = canvas_w - 104
    ry = title_h + 23
    ch_draw.polygon([(rx, ry), (rx, ry + 22), (rx + 18, ry + 11)], fill=pal["accent"])
    sx = canvas_w - 58
    ch_draw.rectangle([sx, ry, sx + 24, ry + 22], outline=pal["comment"], width=2)
    ch_draw.line([sx + 12, ry, sx + 12, ry + 22], fill=pal["comment"], width=2)

    # Bottom status bar base
    ch_draw.rectangle([0, code_bottom, canvas_w - 1, canvas_h - 1], fill=pal["chrome"])
    ch_draw.line([0, code_bottom, canvas_w - 1, code_bottom], fill=pal["border"], width=1)
    sy = code_bottom + 18
    ch_draw.text((32, sy), f"main   @{brand_name}", font=f_ui_reg, fill=pal["accent"])
    right_status = "Tab Size: 2    UTF-8    {} PHP"
    rsw = ch_draw.textlength(right_status, font=f_ui_reg)
    ch_draw.text((canvas_w - int(rsw) - 32, sy), right_status, font=f_ui_reg, fill=pal["comment"])

    chrome_bgr_base = cv2.cvtColor(np.asarray(chrome_frame), cv2.COLOR_RGB2BGR)

    out_path = Path(output_path).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    audio_chain = build_mastering_chain(
        input_label="1:a",
        output_label="aout",
        duration_sec=duration_sec,
        volume=music_volume,
        fade_in_sec=0.15,
        fade_out_sec=0.45,
    )
    vf_out = (
        f"[0:v]scale={out_w}:{out_h}:flags=lanczos,format=yuv420p[vout]"
        if preview_mode
        else "[0:v]format=yuv420p[vout]"
    )

    cmd = [
        ffmpeg_bin,
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{canvas_w}x{canvas_h}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
        "-t",
        f"{duration_sec:.3f}",
        "-i",
        str(src_audio),
        "-filter_complex",
        f"{vf_out};{audio_chain}",
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        enc_preset,
        "-crf",
        str(enc_crf),
        "-profile:v",
        "high",
        "-level",
        "4.2",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k" if preview_mode else "192k",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        str(out_path),
    ]

    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    scroll_lines = 0.0
    max_visible_lines = (src_code_h - 140) // line_height
    tracked_x = float(src_code_w // 2)
    tracked_y = float(src_code_h // 2)

    try:
        for frame_idx in range(total_frames):
            t = frame_idx / float(fps)
            visible_lines, active_ln, cursor_col, show_heart = _compute_editor_state_at_time(events, t)

            bottom_reserve = 3 if is_glow else 6
            target_scroll = max(0.0, float(len(visible_lines) - (max_visible_lines - bottom_reserve)))
            scroll_lines += (target_scroll - scroll_lines) * 0.16
            scroll_px = scroll_lines * line_height

            code_img = code_base_rgb.copy()
            draw = ImageDraw.Draw(code_img)

            active_cursor_px_x = float(left_pad + gutter_w)
            active_cursor_px_y = float(src_code_h // 2)

            for idx_vis, (ln_num, txt, has_heart) in enumerate(visible_lines):
                y_line = int(round(64 + idx_vis * line_height - scroll_px))
                if y_line < -line_height or y_line > src_code_h:
                    continue

                is_active = ln_num == active_ln
                dist_from_active = abs(active_ln - ln_num)
                if is_glow:
                    focus_alpha = (
                        1.0
                        if dist_from_active <= 2
                        else max(0.28, 1.0 - (dist_from_active - 2) * 0.12)
                    )
                    dim_base = (0, 0, 0)
                else:
                    focus_alpha = (
                        1.0
                        if dist_from_active <= 5
                        else max(0.45, 1.0 - (dist_from_active - 5) * 0.07)
                    )
                    dim_base = pal["bg"]

                if is_active:
                    draw.rectangle(
                        [0, y_line - 6, src_code_w - 1, y_line + line_height - 8],
                        fill=pal["active_line"],
                    )
                    if is_glow:
                        draw.line(
                            [0, y_line - 6, src_code_w - 1, y_line - 6],
                            fill=pal["active_border"],
                            width=1,
                        )
                        draw.line(
                            [0, y_line + line_height - 8, src_code_w - 1, y_line + line_height - 8],
                            fill=pal["active_border"],
                            width=1,
                        )
                    draw.rectangle(
                        [left_pad - 24, y_line - 6, left_pad - 18, y_line + line_height - 8],
                        fill=pal["accent"],
                    )

                ln_color = (
                    pal["fg"]
                    if is_active
                    else _blend_rgb(pal["comment"], dim_base, focus_alpha * (0.55 if is_glow else 1.0))
                )
                draw.text((left_pad, y_line + 5), f"{ln_num:>2}", font=f_ln, fill=ln_color)

                x_cursor = left_pad + gutter_w
                remaining = len(txt)
                full_tokens = tokenized_cache.get(ln_num) or tokenize_php_line(txt, palette=pal)
                for tok_txt, tok_col, tok_ital in full_tokens:
                    if remaining <= 0:
                        break
                    chunk = tok_txt[:remaining]
                    remaining -= len(chunk)
                    col_rgb = _blend_rgb(tok_col, dim_base, focus_alpha)
                    font_use = f_code_ital if tok_ital else f_code_reg
                    draw.text((x_cursor, y_line), chunk, font=font_use, fill=col_rgb)
                    x_cursor += int(round(draw.textlength(chunk, font=font_use)))

                if is_glow and is_active and x_cursor > left_pad + gutter_w + 4:
                    rx0 = left_pad + gutter_w
                    rx1 = min(src_code_w - 2, x_cursor + 2)
                    ry0 = max(0, y_line + 6)
                    ry1 = min(src_code_h, y_line + 32)
                    if rx1 > rx0 and ry1 > ry0:
                        strip = code_img.crop((rx0, ry0, rx1, ry1)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                        refl_h = min(14, ry1 - ry0, max(0, y_line + line_height - 9 - (y_line + 33)))
                        if refl_h > 2:
                            strip_arr = np.asarray(strip.crop((0, 0, rx1 - rx0, refl_h)), dtype=np.float32)
                            fade_rows = np.linspace(0.24, 0.02, refl_h, dtype=np.float32)[:, None, None]
                            refl_arr = np.clip(strip_arr * fade_rows, 0, 255).astype(np.uint8)
                            code_img.paste(Image.fromarray(refl_arr), (rx0, y_line + 33))

                if is_active:
                    active_cursor_px_x = float(x_cursor)
                    active_cursor_px_y = float(y_line + line_height // 2)
                    blink_on = (frame_idx % 24) < 18 or len(txt) > 0
                    if blink_on:
                        draw.rectangle(
                            [x_cursor + 2, y_line - 2, x_cursor + (7 if is_glow else 6), y_line + (36 if is_glow else 34)],
                            fill=pal["cursor"],
                        )
                if has_heart and show_heart:
                    _draw_heart_icon(draw, x_cursor + 32, y_line + 18, 26 if is_glow else 24, (255, 76, 146))

            # Smoothly damp 3D camera target toward active lyric cursor
            damp = 0.15 if is_glow else 0.12
            tracked_x += (active_cursor_px_x - tracked_x) * damp
            tracked_y += (active_cursor_px_y - tracked_y) * damp

            # Theme Switcher / Neon Glow IntelliSense popup during musical pause
            if popup_start <= t <= popup_end:
                px, py, pw, ph = left_pad + 60, 180, 490, 220
                draw.rounded_rectangle(
                    [px, py, px + pw, py + ph],
                    radius=14,
                    fill=(14, 18, 30) if is_glow else (30, 31, 28),
                    outline=pal["active_border"] if is_glow else pal["border"],
                    width=2,
                )
                draw.text((px + 22, py + 18), "Preferences: Color Theme", font=f_ui_bold, fill=pal["fg"])
                draw.line([px + 14, py + 52, px + pw - 14, py + 52], fill=pal["border"], width=1)
                active_label = "> Neon Glow (PHP Edition)" if is_glow else "> Monokai (PHP Edition)"
                themes = ["  Dracula", "  One Dark Pro", active_label, "  Tokyo Night"]
                for ti, tname in enumerate(themes):
                    ty = py + 66 + ti * 36
                    if ("Glow" in tname) or ("Monokai" in tname):
                        draw.rounded_rectangle(
                            [px + 14, ty - 4, px + pw - 14, ty + 30],
                            radius=6,
                            fill=pal["active_line"],
                        )
                        draw.text((px + 22, ty), tname, font=f_ui_bold, fill=pal["accent"])
                    else:
                        draw.text((px + 22, ty), tname, font=f_ui_reg, fill=pal["comment"])

            # Clean Brand Footer inside lower code area at finale
            if t >= max(0.0, duration_sec - 2.1):
                alpha_f = min(1.0, (t - max(0.0, duration_sec - 2.1)) / 0.7)
                footer_txt = f"@{brand_name.upper()}"
                fw = draw.textlength(footer_txt, font=f_footer)
                fcol = _blend_rgb(pal["accent"] if is_glow else pal["comment"], (0, 0, 0) if is_glow else pal["bg"], alpha_f * 0.95)
                draw.text((int((src_code_w - fw) / 2), src_code_h - 140), footer_txt, font=f_footer, fill=fcol)

            # Warp code viewport in 3D perspective directly into full-screen code slot [code_top:code_bottom]
            amp = float(energy_curve[frame_idx])
            finale_blend_cur = min(1.0, max(0.0, (t - (duration_sec - 2.6)) / 2.2))
            if is_glow:
                assert glow_backdrop_rgb is not None and glow_vignette is not None
                code_rgb_np = _compose_glow_frame(
                    np.asarray(code_img),
                    glow_backdrop_rgb,
                    glow_vignette,
                    glow_particles,
                    t=t,
                    beat_energy=amp,
                    finale_blend=finale_blend_cur,
                )
                code_bgr = cv2.cvtColor(code_rgb_np, cv2.COLOR_RGB2BGR)
            else:
                code_bgr = cv2.cvtColor(np.asarray(code_img), cv2.COLOR_RGB2BGR)

            homography = _build_3d_viewport_homography(
                src_w=src_code_w,
                src_h=src_code_h,
                view_w=view_w,
                view_h=view_h,
                cursor_x=tracked_x,
                cursor_y=tracked_y,
                t=t,
                total_dur=duration_sec,
                beat_energy=amp,
                style=style,
            )
            warped_code = cv2.warpPerspective(
                code_bgr,
                homography,
                (view_w, view_h),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=bg_bgr,
            )

            # Assemble full-screen 9:16 frame + dynamic equalizer & Ln/Col status
            frame_bgr = chrome_bgr_base.copy()
            frame_bgr[code_top:code_bottom, 0:canvas_w] = warped_code

            # Draw dynamic equalizer bars & live Ln/Col directly with OpenCV/Pillow
            for bi in range(9):
                bx = canvas_w - 110 + bi * 9
                wave = 0.45 + 0.55 * abs(math.sin(t * 7.5 + bi * 0.9))
                bh = max(4, int(round(26 * amp * wave)))
                cv2.rectangle(
                    frame_bgr,
                    (bx, 37 - bh // 2),
                    (bx + 4, 37 + bh // 2),
                    (pal["accent"][2], pal["accent"][1], pal["accent"][0]),
                    -1,
                )

            # Live Ln/Col in bottom status bar via small PIL patch (fast!)
            ln_patch = Image.new("RGB", (260, 42), pal["chrome"])
            lp_draw = ImageDraw.Draw(ln_patch)
            lp_draw.text((0, 4), f"Ln {active_ln}, Col {cursor_col}", font=f_ui_reg, fill=pal["comment"])
            lp_bgr = cv2.cvtColor(np.asarray(ln_patch), cv2.COLOR_RGB2BGR)
            frame_bgr[code_bottom + 14 : code_bottom + 56, 320:580] = lp_bgr

            proc.stdin.write(frame_bgr.tobytes())

        proc.stdin.close()
        stderr_data = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"FFmpeg encode failed ({rc}): {stderr_data.strip()}")
    except Exception:
        proc.kill()
        proc.wait()
        raise

    elapsed = round(time.monotonic() - t0, 2)
    qa_report = (
        verify_final_export(out_path, expected_width=out_w, expected_height=out_h, expect_audio=True)
        if run_qa
        else None
    )
    if qa_report is not None:
        out_path.with_name(f"{out_path.stem}_qa.json").write_text(
            json.dumps(qa_report, indent=2), encoding="utf-8"
        )

    out_info = inspect_media(out_path)
    return {
        "status": "ok",
        "output_path": str(out_path),
        "audio_source": str(src_audio),
        "brand_name": brand_name,
        "theme": "Neon Glow Dark" if is_glow else "Monokai",
        "style": style,
        "language": "PHP",
        "mode": "Full-Screen 9:16 3D Glow Macro-Tracked" if is_glow else "Full-Screen 9:16 3D Cursor-Tracked",
        "resolution": f"{out_w}x{out_h}",
        "duration_sec": out_info.duration,
        "render_time_sec": elapsed,
        "size_bytes": out_info.size_bytes,
        "qa": qa_report,
    }


def _find_default_reference_video() -> Path:
    candidates = sorted(
        p for p in STYLE_REFERENCE_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".mkv"}
    )
    if not candidates:
        raise FileNotFoundError(f"No reference video found in {STYLE_REFERENCE_DIR}")
    return candidates[0]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate a full-screen 9:16 3D motion-tracked PHP Monokai coding Reel."
    )
    parser.add_argument("--audio-source", help="Video/audio file to extract audio from (defaults to Style-Reference video)")
    parser.add_argument("--brand-name", default="Vaddakucouple", help="Instagram page name to display")
    parser.add_argument("--tab-name", default="pesamale.php", help="Filename shown in editor tab")
    parser.add_argument("--script-json", help="Optional custom PHP/Tanglish script JSON file")
    parser.add_argument("--style", choices=["monokai", "glow"], default="monokai", help="Visual theme/camera preset")
    parser.add_argument("--preview", action="store_true", help="Render 540x960 fast preview")
    parser.add_argument("--output", help="Output MP4 path")
    parser.add_argument("--music-volume", type=float, default=0.90)
    parser.add_argument("--skip-qa", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        audio_src = Path(args.audio_source) if args.audio_source else _find_default_reference_video()
        default_out = (
            EXPORT_DIR / "Preview_PHP_Monokai.mp4"
            if args.preview
            else EXPORT_DIR / f"{args.brand_name}_PHP_Monokai.mp4"
        )
        res = generate_php_monokai_reel(
            audio_source_path=audio_src,
            output_path=args.output or default_out,
            brand_name=args.brand_name,
            tab_filename=args.tab_name,
            script_json_path=args.script_json,
            preview_mode=args.preview,
            music_volume=args.music_volume,
            run_qa=not args.skip_qa,
            style=args.style,
        )
    except Exception as exc:
        print(f"Code Reel Generator Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        qa = res.get("qa") or {}
        qa_txt = f"QA={'PASS' if qa.get('passed') else 'FAIL'}" if qa else "QA=skipped"
        print(
            f"PHP Monokai Fullscreen 3D Reel [ok]: {res['output_path']} "
            f"({res['resolution']}, {res['duration_sec']}s, {res['render_time_sec']}s, {qa_txt})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
