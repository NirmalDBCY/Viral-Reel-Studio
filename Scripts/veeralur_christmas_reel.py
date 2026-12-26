#!/usr/bin/env python3
"""
Debby With Christ — Christmas in Veeralur (9:16 Vertical Animated Reel)
Recreates the 53.25s narrative style, pacing, soft crossfades, and Pixar-3D warmth
of Style-Reference/christmas.mp4 using the user's exact village church (chruch.png)
and 10-panel Veeralur storyboard (storyboard.webp).

Zero watermark from reference video. Zero Vaddakucouple branding.
Clean, fresh 1080x1920 @ 24fps H.264 export for Debby With Christ.
"""

from __future__ import annotations

import math
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# Paths
STUDIO_ROOT = Path("/home/nirmal/Viral-Reel-Studio")
BRAIN_DIR = Path("/home/nirmal/.gemini/antigravity/brain/c03b186b-d4eb-4de6-b035-a1ac11f5b0a4")
SCENES_SCRATCH = BRAIN_DIR / "scratch" / "scenes"
REF_VIDEO = STUDIO_ROOT / "Style-Reference" / "christmas.mp4"
EXPORT_DIR = STUDIO_ROOT / "Export"
OUT_VIDEO = EXPORT_DIR / "DebbyWithChrist_Veeralur_Christmas.mp4"
PREVIEW_DIR = BRAIN_DIR / "scratch" / "final_preview"

# Fonts
FONT_SCRIPT = "/usr/share/fonts/opentype/urw-base35/Z003-MediumItalic.otf"
FONT_SERIF_BOLD = "/usr/share/fonts/opentype/urw-base35/P052-Bold.otf"
FONT_SERIF_ITALIC = "/usr/share/fonts/opentype/urw-base35/P052-Italic.otf"
FONT_SANS = "/usr/share/fonts/truetype/lato/Lato-Medium.ttf"

# Output specs
W, H = 1080, 1920
FPS = 24
TOTAL_DURATION = 53.25
TOTAL_FRAMES = int(round(TOTAL_DURATION * FPS))  # 1278 frames exact!
XFADE_SEC = 0.85


@dataclass(frozen=True)
class SceneSpec:
    index: int
    name: str
    path: Path
    start_sec: float
    end_sec: float
    # Camera start -> end: (zoom, cx_norm, cy_norm)
    cam_start: tuple[float, float, float]
    cam_end: tuple[float, float, float]
    fx_kind: str


SCENES: list[SceneSpec] = [
    SceneSpec(
        1, "Veeralur Establishing",
        BRAIN_DIR / "scene_01_veeralur_establishing_1797869442443.jpg",
        0.00, 5.25,
        (1.00, 0.50, 0.48), (1.07, 0.50, 0.46),
        "sunset_establish",
    ),
    SceneSpec(
        2, "Street Signs",
        BRAIN_DIR / "scene_02_street_signs_v2_1797869491127.jpg",
        5.25, 10.25,
        (1.00, 0.50, 0.50), (1.04, 0.50, 0.48),
        "street_signs",
    ),
    SceneSpec(
        3, "Village Preparation",
        BRAIN_DIR / "scene_03_village_preparation_1797869473995.jpg",
        10.25, 15.50,
        (1.03, 0.48, 0.52), (1.12, 0.52, 0.48),
        "village_prep",
    ),
    SceneSpec(
        4, "Grandma Nativity Crib",
        BRAIN_DIR / "scene_04_nativity_crib_9x16_1797869441027.jpg",
        15.50, 21.25,
        (1.03, 0.50, 0.54), (1.13, 0.50, 0.58),
        "nativity_crib",
    ),
    SceneSpec(
        5, "Kitchen Sweets",
        BRAIN_DIR / "scene_05_village_kitchen_sweets_pixar3d_1797869607958.jpg",
        21.25, 26.50,
        (1.04, 0.52, 0.58), (1.13, 0.50, 0.47),
        "kitchen_sweets",
    ),
    SceneSpec(
        6, "Priest & Evening Street",
        BRAIN_DIR / "scene_06_christmas_street_priest_3d_1797869590063.jpg",
        26.50, 32.75,
        (1.02, 0.50, 0.52), (1.11, 0.50, 0.48),
        "evening_street",
    ),
    SceneSpec(
        7, "Church Carols & Santa",
        BRAIN_DIR / "scene_07_veeralur_church_carols_1797869570454.jpg",
        32.75, 40.50,
        (1.03, 0.48, 0.50), (1.12, 0.52, 0.52),
        "church_carols",
    ),
    SceneSpec(
        8, "Terrace Starry Night",
        SCENES_SCRATCH / "scene_08_clean.png",
        40.50, 47.25,
        (1.02, 0.50, 0.48), (1.09, 0.50, 0.52),
        "terrace_night",
    ),
    SceneSpec(
        9, "Morning Gifts",
        SCENES_SCRATCH / "scene_09_clean.png",
        47.25, 50.25,
        (1.02, 0.47, 0.50), (1.08, 0.53, 0.49),
        "morning_gifts",
    ),
    SceneSpec(
        10, "Veeralur Sunset Finale",
        BRAIN_DIR / "veeralur_panel_10_golden_sunset_finale_1797869674665.jpg",
        50.25, 53.25,
        (1.13, 0.50, 0.47), (1.02, 0.50, 0.50),
        "sunset_finale",
    ),
]


# ---------------------------------------------------------------------------
# Helper math & asset prep
# ---------------------------------------------------------------------------

def ease_sine(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 0.5 - 0.5 * math.cos(math.pi * u)


def load_scene_base(path: Path) -> np.ndarray:
    """Load scene and upscale cleanly with gentle unsharp masking to exact WxH BGR float32."""
    bgr = cv2.imread(str(path))
    if bgr is None:
        raise FileNotFoundError(f"Missing scene image: {path}")
    sh, sw = bgr.shape[:2]
    # Scale to cover WxH preserving aspect ratio
    scale = max(W / sw, H / sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    up = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LANCZOS4)
    x0 = max(0, (nw - W) // 2)
    y0 = max(0, (nh - H) // 2)
    crop = up[y0:y0 + H, x0:x0 + W]
    # Subtle sharpening only if upscaled from smaller resolution
    if sw < W:
        blur = cv2.GaussianBlur(crop, (0, 0), 1.1)
        crop = cv2.addWeighted(crop, 1.18, blur, -0.18, 0)
    return crop.astype(np.float32)


def build_light_glow_map(img_f32: np.ndarray, mode: str = "warm") -> tuple[np.ndarray, np.ndarray]:
    """
    Auto-extract bright lanterns, fairy lights, glowing stars, and warm lamp pools
    so every light source in every scene can twinkle organically.
    Returns two blurred glow maps (even-phase, odd-phase) for shimmering alternation!
    """
    hsv = cv2.cvtColor(np.clip(img_f32, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
    s = hsv[:, :, 1] / 255.0
    v = hsv[:, :, 2] / 255.0
    # Warm/bright light pixels (bright & reasonably luminous)
    if mode == "morning":
        mask = np.clip((v - 0.86) / 0.14, 0.0, 1.0) * (0.4 + 0.6 * s)
    elif mode == "night":
        mask = np.clip((v - 0.72) / 0.28, 0.0, 1.0) * (0.25 + 0.75 * np.clip(s * 1.4, 0.0, 1.0))
    else:
        mask = np.clip((v - 0.78) / 0.22, 0.0, 1.0) * (0.35 + 0.65 * np.clip(s * 1.3, 0.0, 1.0))

    # Avoid brightening flat sky too much: emphasize local peaks using DoG-like subtraction
    local_bg = cv2.GaussianBlur(v, (0, 0), 28.0)
    peak = np.clip((v - local_bg + 0.08) / 0.28, 0.0, 1.0)
    w_mask = (mask * (0.35 + 0.65 * peak))[..., None]

    # Split lights softly into two spatial-checker phases so bulbs twinkle independently!
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    phase_a = (0.5 + 0.5 * np.sin(xx * 0.024 + yy * 0.017))[..., None]
    phase_b = 1.0 - phase_a

    # Extract colored light luminance & create soft bloom
    src_a = img_f32 * w_mask * phase_a
    src_b = img_f32 * w_mask * phase_b
    # Downsample for fast silky Gaussian bloom then upsample
    ds_w, ds_h = W // 4, H // 4
    bloom_a = cv2.resize(
        cv2.GaussianBlur(cv2.resize(src_a, (ds_w, ds_h), interpolation=cv2.INTER_AREA), (0, 0), 8.5),
        (W, H), interpolation=cv2.INTER_LINEAR,
    )
    bloom_b = cv2.resize(
        cv2.GaussianBlur(cv2.resize(src_b, (ds_w, ds_h), interpolation=cv2.INTER_AREA), (0, 0), 8.5),
        (W, H), interpolation=cv2.INTER_LINEAR,
    )
    # Tight sparkle core
    core_a = cv2.resize(
        cv2.GaussianBlur(cv2.resize(src_a, (ds_w, ds_h), interpolation=cv2.INTER_AREA), (0, 0), 2.5),
        (W, H), interpolation=cv2.INTER_LINEAR,
    )
    core_b = cv2.resize(
        cv2.GaussianBlur(cv2.resize(src_b, (ds_w, ds_h), interpolation=cv2.INTER_AREA), (0, 0), 2.5),
        (W, H), interpolation=cv2.INTER_LINEAR,
    )
    return (bloom_a * 0.72 + core_a * 0.55), (bloom_b * 0.72 + core_b * 0.55)


def apply_camera(img: np.ndarray, zoom: float, cx: float, cy: float) -> np.ndarray:
    """Smooth sub-pixel affine camera crop/zoom without ever showing black edges."""
    zoom = max(1.0, zoom)
    win_w = W / zoom
    win_h = H / zoom
    x0 = cx * W - win_w * 0.5
    y0 = cy * H - win_h * 0.5
    x0 = max(0.0, min(W - win_w, x0))
    y0 = max(0.0, min(H - win_h, y0))
    # Affine transform mapping [x0, y0] -> [0, 0] and scaling by zoom
    M = np.array([[zoom, 0.0, -x0 * zoom], [0.0, zoom, -y0 * zoom]], dtype=np.float32)
    return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


# ---------------------------------------------------------------------------
# Procedural living environmental effects (Pixar warmth & life!)
# ---------------------------------------------------------------------------

def _precompute_particles(seed: int, count: int, warm: bool = True) -> dict:
    rng = np.random.default_rng(seed)
    return {
        "x": rng.uniform(0.0, float(W), count).astype(np.float32),
        "y": rng.uniform(0.0, float(H), count).astype(np.float32),
        "vy": rng.uniform(14.0, 44.0, count).astype(np.float32),
        "vx_amp": rng.uniform(8.0, 26.0, count).astype(np.float32),
        "freq": rng.uniform(0.45, 1.35, count).astype(np.float32),
        "phase": rng.uniform(0.0, 2.0 * math.pi, count).astype(np.float32),
        "radius": rng.uniform(2.5, 11.0, count).astype(np.float32),
        "alpha": rng.uniform(0.22, 0.72, count).astype(np.float32),
        "warm": warm,
    }


def _draw_bokeh_particles(frame: np.ndarray, p: dict, t: float, strength: float = 1.0,
                          y_min_frac: float = 0.0, y_max_frac: float = 1.0) -> np.ndarray:
    layer = np.zeros((H // 2, W // 2, 3), dtype=np.float32)
    hw, hh = W // 2, H // 2
    n = len(p["x"])
    y_lo = y_min_frac * H
    y_hi = y_max_frac * H
    span = max(10.0, y_hi - y_lo)
    for i in range(n):
        # Rise gently upward with sinusoidal breeze
        yy = y_hi - ((p["y"][i] + t * p["vy"][i]) % span)
        xx = (p["x"][i] + math.sin(t * p["freq"][i] + p["phase"][i]) * p["vx_amp"][i]) % W
        twinkle = 0.52 + 0.48 * math.sin(t * (1.8 + p["freq"][i]) + p["phase"][i] * 1.7)
        a = p["alpha"][i] * twinkle * strength
        if a <= 0.02:
            continue
        r = max(1, int(round(p["radius"][i] * 0.5)))
        if p["warm"]:
            col = (float(85.0 * a), float(195.0 * a), float(255.0 * a))  # BGR warm golden amber
        else:
            col = (float(240.0 * a), float(245.0 * a), float(255.0 * a))  # bright ivory morning/star sparkle
        cv2.circle(layer, (int(xx * 0.5), int(yy * 0.5)), r, col, -1, cv2.LINE_AA)
    soft = cv2.GaussianBlur(layer, (0, 0), 3.2)
    up = cv2.resize(soft, (W, H), interpolation=cv2.INTER_LINEAR)
    return np.clip(frame + up, 0, 255)


# Precomputed reusable coordinate grids (huge speedup — zero visual difference!)
_DW, _DH = W // 4, H // 4
_YY_Q, _XX_Q = np.mgrid[0:_DH, 0:_DW].astype(np.float32)
_XX_QN = _XX_Q / float(_DW)
_YY_QN = _YY_Q / float(_DH)
_YY_F, _XX_F = np.mgrid[0:H, 0:W].astype(np.float32)
_R2_VIG = ((_XX_F / float(W) - 0.5) * 1.65) ** 2 + ((_YY_F / float(H) - 0.5) * 1.55) ** 2
_VIG_018 = np.clip(1.0 - 0.18 * np.clip(_R2_VIG - 0.35, 0.0, 2.0) * 0.55, 0.65, 1.0)[..., None]

_STAR_CACHE: dict[int, tuple] = {}


def _get_star_data(seed: int, max_y_frac: float, count: int) -> tuple:
    key = (seed, int(max_y_frac * 1000), count)
    if key not in _STAR_CACHE:
        rng = np.random.default_rng(seed)
        _STAR_CACHE[key] = (
            rng.uniform(0.03 * W, 0.97 * W, count),
            rng.uniform(0.02 * H, max_y_frac * H, count),
            rng.uniform(1.5, 4.5, count),
            rng.uniform(0, 2 * math.pi, count),
            rng.choice([2, 3, 4], count, p=[0.6, 0.3, 0.1]),
        )
    return _STAR_CACHE[key]


def _draw_sunbeams(frame: np.ndarray, t: float, origin: tuple[float, float],
                   color_bgr: tuple[float, float, float], intensity: float = 0.14,
                   angle_range: tuple[float, float] = (0.35, 1.35)) -> np.ndarray:
    """Subtle volumetric golden rays radiating softly from sunset/morning sun."""
    dw, dh = _DW, _DH
    ox, oy = origin[0] * dw, origin[1] * dh
    dx, dy = _XX_Q - ox, _YY_Q - oy
    dist = np.sqrt(dx * dx + dy * dy) + 1e-3
    ang = np.arctan2(dy, dx)
    # Slow breathing ray beams
    rays = (
        0.5 + 0.5 * np.sin(ang * 9.0 + t * 0.28)
    ) ** 3.2 * 0.65 + (
        0.5 + 0.5 * np.sin(ang * 15.0 - t * 0.20)
    ) ** 4.0 * 0.35
    falloff = np.exp(-dist / (dw * 1.15))
    # Limit slightly toward rays pointing outward/downward
    mask = np.clip((ang - angle_range[0]) / 0.35, 0.0, 1.0) * np.clip((angle_range[1] - ang) / 0.35, 0.0, 1.0)
    # Also gentle radial sun core halo
    core = np.exp(-(dist ** 2) / ((dw * 0.22) ** 2)) * 0.55
    beam_val = (rays * falloff * (0.4 + 0.6 * mask) + core) * intensity
    beam_up = cv2.resize(beam_val, (W, H), interpolation=cv2.INTER_LINEAR)[..., None]
    col = np.array(color_bgr, dtype=np.float32)[None, None, :]
    return np.clip(frame + beam_up * col, 0, 255)


def _draw_flying_birds(frame: np.ndarray, t: float, y_base: float = 0.21, direction: int = 1) -> np.ndarray:
    """Delicate silhouette birds gliding across the golden sunset sky."""
    out = frame.copy()
    birds = [
        (0.18, 0.00, 0.068, 12.0, 0.0),
        (0.24, -0.025, 0.062, 10.0, 1.1),
        (0.12, 0.022, 0.072, 9.0, 2.3),
        (0.30, 0.012, 0.056, 8.0, 3.6),
        (0.06, -0.012, 0.064, 11.0, 4.8),
    ]
    for bx0, by0, spd, size, ph in birds:
        x_norm = (bx0 + direction * spd * t) % 1.25 - 0.12
        y_norm = y_base + by0 + 0.014 * math.sin(t * 0.9 + ph)
        cx, cy = int(x_norm * W), int(y_norm * H)
        flap = math.sin(t * 6.2 + ph) * size * 0.42
        pts_l = np.array([[cx - int(size), cy - int(flap)],
                          [cx - int(size * 0.45), cy - int(size * 0.28 + flap * 0.3)],
                          [cx, cy]], dtype=np.int32)
        pts_r = np.array([[cx, cy],
                          [cx + int(size * 0.45), cy - int(size * 0.28 + flap * 0.3)],
                          [cx + int(size), cy - int(flap)]], dtype=np.int32)
        col = (44, 34, 48)
        cv2.polylines(out, [pts_l], False, col, 2, cv2.LINE_AA)
        cv2.polylines(out, [pts_r], False, col, 2, cv2.LINE_AA)
    return out


def _draw_radial_pulse(frame: np.ndarray, cx_n: float, cy_n: float, rx_n: float, ry_n: float,
                       color_bgr: tuple[float, float, float], intensity: float) -> np.ndarray:
    """Add soft pulsing warm halo around an oil lamp, Nativity crib, moon, or fire."""
    g = np.exp(-(((_XX_QN - cx_n) / rx_n) ** 2 + ((_YY_QN - cy_n) / ry_n) ** 2)) * intensity
    up = cv2.resize(g, (W, H), interpolation=cv2.INTER_LINEAR)[..., None]
    return np.clip(frame + up * np.array(color_bgr, dtype=np.float32)[None, None, :], 0, 255)


def _draw_kitchen_steam(frame: np.ndarray, t: float) -> np.ndarray:
    """Realistic organic billowing white steam plumes rising from the sizzling kadai wok."""
    dw, dh = W // 4, H // 4
    steam = np.zeros((dh, dw), dtype=np.float32)
    # Kadai sits around x=0.77, y=0.66 in Scene 5
    base_x, base_y = 0.77 * dw, 0.65 * dh
    n_puffs = 18
    for i in range(n_puffs):
        life = ((t * 0.42 + i / float(n_puffs)) % 1.0)
        py = base_y - life * (dh * 0.40)
        px = base_x + math.sin(life * 5.2 + i * 1.4 + t * 0.7) * (dw * 0.085 * (0.4 + life)) - life * dw * 0.06
        rad = dw * (0.045 + life * 0.13)
        alpha = math.sin(life * math.pi) ** 0.85 * (1.0 - life * 0.35) * 0.095
        cv2.circle(steam, (int(px), int(py)), int(max(3, rad)), float(alpha), -1)
    steam = cv2.GaussianBlur(steam, (0, 0), 11.0)
    up = cv2.resize(steam, (W, H), interpolation=cv2.INTER_LINEAR)[..., None]
    steam_col = np.array([232.0, 238.0, 248.0], dtype=np.float32)[None, None, :]
    return np.clip(frame * (1.0 - up * 0.42) + steam_col * up, 0, 255)


def _draw_twinkling_stars(frame: np.ndarray, t: float, seed: int = 77,
                          max_y_frac: float = 0.42, count: int = 110) -> np.ndarray:
    """Twinkling star points twinkling organically across night sky."""
    xs, ys, freqs, phases, sizes = _get_star_data(seed, max_y_frac, count)
    out = frame.copy()
    for i in range(count):
        tw = max(0.0, math.sin(t * freqs[i] + phases[i])) ** 2.2
        if tw < 0.25:
            continue
        x, y = int(xs[i]), int(ys[i])
        sz = int(sizes[i])
        val = float(255.0 * tw * 0.85)
        col = (val, val * 0.98, val * 0.92)
        cv2.circle(out, (x, y), max(1, sz - 1), col, -1, cv2.LINE_AA)
        if sz >= 3 and tw > 0.7:
            arm = sz * 2 + 1
            cv2.line(out, (x - arm, y), (x + arm, y), col, 1, cv2.LINE_AA)
            cv2.line(out, (x, y - arm), (x, y + arm), col, 1, cv2.LINE_AA)
    return out


def _apply_vignette(frame: np.ndarray, strength: float = 0.20) -> np.ndarray:
    if abs(strength - 0.18) < 1e-4:
        return frame * _VIG_018
    vig = np.clip(1.0 - strength * np.clip(_R2_VIG - 0.35, 0.0, 2.0) * 0.55, 0.65, 1.0)[..., None]
    return frame * vig


# ---------------------------------------------------------------------------
# Typography overlays (Debby With Christ — clean, warm, zero watermark box!)
# ---------------------------------------------------------------------------

def _draw_cross_icon(draw: ImageDraw.ImageDraw, cx: float, cy: float, h: float,
                     color: tuple[int, int, int, int], stroke: int = 3) -> None:
    arm = h * 0.34
    y_arm = cy - h * 0.14
    draw.line([(cx, cy - h * 0.5), (cx, cy + h * 0.5)], fill=color, width=stroke)
    draw.line([(cx - arm, y_arm), (cx + arm, y_arm)], fill=color, width=stroke)


def _create_opening_title_rgba() -> np.ndarray:
    """Clean golden cinematic opening card floating strictly in open sunset sky above church cross."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(shadow)
    d = ImageDraw.Draw(img)

    f_title = ImageFont.truetype(FONT_SERIF_BOLD, 54)
    f_sub = ImageFont.truetype(FONT_SCRIPT, 42)

    cx = W // 2
    # Subtle golden cross emblem high in clean twilight sky
    _draw_cross_icon(ds, cx + 2, 56, 30, (20, 10, 5, 195), stroke=6)
    _draw_cross_icon(d, cx, 54, 30, (255, 226, 150, 248), stroke=3)

    title = "Christmas in Veeralur"
    tb = d.textbbox((0, 0), title, font=f_title)
    tw = tb[2] - tb[0]
    tx, ty = cx - tw // 2, 82
    ds.text((tx + 2, ty + 3), title, font=f_title, fill=(22, 10, 4, 215))
    d.text((tx, ty), title, font=f_title, fill=(255, 246, 222, 252))

    # Thin delicate golden divider
    ds.line([(cx - 102, 150), (cx + 102, 150)], fill=(20, 10, 4, 155), width=4)
    d.line([(cx - 102, 148), (cx + 102, 148)], fill=(255, 218, 130, 215), width=2)

    sub = "Debby With Christ"
    sb = d.textbbox((0, 0), sub, font=f_sub)
    sw = sb[2] - sb[0]
    sx, sy = cx - sw // 2, 158
    ds.text((sx + 2, sy + 3), sub, font=f_sub, fill=(22, 10, 4, 215))
    d.text((sx, sy), sub, font=f_sub, fill=(255, 226, 142, 248))

    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=6))
    comp = Image.alpha_composite(shadow, img)
    return np.array(comp, dtype=np.uint8)


def _create_closing_title_rgba() -> np.ndarray:
    """Clean majestic closing title resting gracefully in the upper sky of Scene 10."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(shadow)
    d = ImageDraw.Draw(img)

    f_merry = ImageFont.truetype(FONT_SCRIPT, 92)
    f_village = ImageFont.truetype(FONT_SERIF_BOLD, 62)
    f_brand = ImageFont.truetype(FONT_SERIF_ITALIC, 44)

    cx = W // 2
    _draw_cross_icon(ds, cx + 2, 152, 46, (25, 10, 5, 200), stroke=7)
    _draw_cross_icon(d, cx, 150, 46, (255, 232, 160, 250), stroke=4)

    merry = "Merry Christmas"
    mb = d.textbbox((0, 0), merry, font=f_merry)
    mw = mb[2] - mb[0]
    mx, my = cx - mw // 2, 196
    ds.text((mx + 2, my + 4), merry, font=f_merry, fill=(28, 12, 5, 215))
    d.text((mx, my), merry, font=f_merry, fill=(255, 234, 166, 252))

    village = "V E E R A L U R"
    vb = d.textbbox((0, 0), village, font=f_village)
    vw = vb[2] - vb[0]
    vx, vy = cx - vw // 2, 304
    ds.text((vx + 2, vy + 3), village, font=f_village, fill=(25, 10, 4, 215))
    d.text((vx, vy), village, font=f_village, fill=(255, 248, 228, 252))

    ds.line([(cx - 135, 386), (cx + 135, 386)], fill=(25, 10, 4, 160), width=4)
    d.line([(cx - 135, 384), (cx + 135, 384)], fill=(255, 218, 128, 220), width=2)

    brand = "Debby With Christ"
    bb = d.textbbox((0, 0), brand, font=f_brand)
    bw = bb[2] - bb[0]
    bx, by = cx - bw // 2, 404
    ds.text((bx + 2, by + 3), brand, font=f_brand, fill=(25, 10, 4, 210))
    d.text((bx, by), brand, font=f_brand, fill=(255, 226, 152, 248))

    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=7))
    comp = Image.alpha_composite(shadow, img)
    return np.array(comp, dtype=np.uint8)


def _create_corner_brand_rgba() -> np.ndarray:
    """Delicate, classy, minimal watermark signature for Debby With Christ (bottom-right safe margin)."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(shadow)
    d = ImageDraw.Draw(img)

    f_sig = ImageFont.truetype(FONT_SCRIPT, 36)
    txt = "Debby With Christ"
    tb = d.textbbox((0, 0), txt, font=f_sig)
    tw = tb[2] - tb[0]
    th = tb[3] - tb[1]
    tx = W - tw - 48
    ty = H - th - 58

    _draw_cross_icon(ds, tx - 20, ty + th * 0.56, 22, (15, 8, 4, 175), stroke=5)
    _draw_cross_icon(d, tx - 21, ty + th * 0.54, 22, (255, 228, 158, 195), stroke=2)
    ds.text((tx + 2, ty + 2), txt, font=f_sig, fill=(15, 8, 4, 185))
    d.text((tx, ty), txt, font=f_sig, fill=(255, 244, 218, 200))

    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=4))
    comp = Image.alpha_composite(shadow, img)
    return np.array(comp, dtype=np.uint8)


def _composite_rgba_bgr(frame_bgr_f32: np.ndarray, overlay_rgba: np.ndarray, opacity: float) -> np.ndarray:
    if opacity <= 0.005:
        return frame_bgr_f32
    alpha = (overlay_rgba[:, :, 3:4].astype(np.float32) / 255.0) * min(1.0, max(0.0, opacity))
    rgb = overlay_rgba[:, :, :3].astype(np.float32)
    bgr = rgb[:, :, ::-1]
    return frame_bgr_f32 * (1.0 - alpha) + bgr * alpha


# ---------------------------------------------------------------------------
# Per-scene rendering pipeline
# ---------------------------------------------------------------------------

class SceneRenderer:
    def __init__(self, spec: SceneSpec):
        self.spec = spec
        self.base = load_scene_base(spec.path)
        mode = "night" if spec.fx_kind in ("terrace_night", "church_carols", "nativity_crib") else (
            "morning" if spec.fx_kind == "morning_gifts" else "warm"
        )
        self.glow_a, self.glow_b = build_light_glow_map(self.base, mode=mode)
        self.warm_particles = _precompute_particles(seed=100 + spec.index * 17, count=36, warm=True)
        self.ivory_particles = _precompute_particles(seed=300 + spec.index * 23, count=28, warm=False)

    def render_at(self, local_t: float, global_t: float, dur: float) -> np.ndarray:
        u = ease_sine(local_t / max(0.01, dur))
        z0, x0, y0 = self.spec.cam_start
        z1, x1, y1 = self.spec.cam_end
        zoom = z0 + (z1 - z0) * u
        cx = x0 + (x1 - x0) * u
        cy = y0 + (y1 - y0) * u

        # Combine base + organic twinkling lantern/fairy-light glow BEFORE camera warp so lights stay locked to objects!
        tw_a = 0.30 + 0.38 * (0.5 + 0.5 * math.sin(global_t * 3.1 + self.spec.index))
        tw_b = 0.30 + 0.38 * (0.5 + 0.5 * math.sin(global_t * 2.4 + 1.9 + self.spec.index))
        lit = np.clip(self.base + self.glow_a * tw_a + self.glow_b * tw_b, 0, 255)

        frame = apply_camera(lit, zoom, cx, cy)
        fk = self.spec.fx_kind

        if fk == "sunset_establish":
            frame = _draw_sunbeams(frame, global_t, (0.78, 0.33), (95, 195, 255), intensity=0.18, angle_range=(0.9, 3.1))
            frame = _draw_flying_birds(frame, global_t, y_base=0.17, direction=1)
            frame = _draw_bokeh_particles(frame, self.warm_particles, global_t, strength=0.65)
        elif fk == "street_signs":
            frame = _draw_bokeh_particles(frame, self.warm_particles, global_t, strength=0.80)
        elif fk == "village_prep":
            frame = _draw_sunbeams(frame, global_t, (0.85, 0.25), (90, 185, 255), intensity=0.10, angle_range=(1.3, 3.0))
            frame = _draw_bokeh_particles(frame, self.warm_particles, global_t, strength=0.60)
        elif fk == "nativity_crib":
            flicker_lamp = 0.22 + 0.09 * math.sin(global_t * 11.2) + 0.05 * math.sin(global_t * 19.7)
            flicker_crib = 0.20 + 0.06 * math.sin(global_t * 2.6)
            frame = _draw_radial_pulse(frame, 0.36, 0.80, 0.14, 0.10, (45, 165, 255), flicker_lamp)
            frame = _draw_radial_pulse(frame, 0.50, 0.69, 0.20, 0.13, (65, 195, 255), flicker_crib)
            frame = _draw_bokeh_particles(frame, self.warm_particles, global_t, strength=0.58)
        elif fk == "kitchen_sweets":
            flicker_fire = 0.22 + 0.10 * math.sin(global_t * 13.5) + 0.06 * math.sin(global_t * 23.1)
            frame = _draw_radial_pulse(frame, 0.72, 0.78, 0.26, 0.16, (30, 130, 255), flicker_fire)
            frame = _draw_kitchen_steam(frame, global_t)
            frame = _draw_bokeh_particles(frame, self.warm_particles, global_t, strength=0.52, y_min_frac=0.35, y_max_frac=0.92)
        elif fk == "evening_street":
            frame = _draw_sunbeams(frame, global_t, (0.68, 0.28), (85, 175, 255), intensity=0.11, angle_range=(1.0, 2.8))
            frame = _draw_bokeh_particles(frame, self.warm_particles, global_t, strength=0.65)
        elif fk == "church_carols":
            frame = _draw_twinkling_stars(frame, global_t, seed=707, max_y_frac=0.30, count=75)
            frame = _draw_radial_pulse(frame, 0.26, 0.56, 0.12, 0.08, (55, 195, 255), 0.14 + 0.05 * math.sin(global_t * 3.0))
            frame = _draw_bokeh_particles(frame, self.warm_particles, global_t, strength=0.72)
        elif fk == "terrace_night":
            frame = _draw_twinkling_stars(frame, global_t, seed=808, max_y_frac=0.45, count=140)
            frame = _draw_radial_pulse(frame, 0.78, 0.41, 0.08, 0.05, (235, 238, 255), 0.10 + 0.04 * math.sin(global_t * 1.8))
            frame = _draw_radial_pulse(frame, 0.90, 0.52, 0.10, 0.08, (45, 175, 255), 0.14 + 0.05 * math.sin(global_t * 2.9))
            frame = _draw_bokeh_particles(frame, self.ivory_particles, global_t, strength=0.35, y_min_frac=0.30, y_max_frac=0.78)
        elif fk == "morning_gifts":
            frame = _draw_sunbeams(frame, global_t, (0.50, 0.22), (165, 228, 255), intensity=0.16, angle_range=(0.25, 2.85))
            frame = _draw_bokeh_particles(frame, self.ivory_particles, global_t, strength=0.45, y_min_frac=0.22, y_max_frac=0.78)
        elif fk == "sunset_finale":
            frame = _draw_sunbeams(frame, global_t, (0.85, 0.36), (95, 200, 255), intensity=0.22, angle_range=(0.9, 3.1))
            frame = _draw_flying_birds(frame, global_t, y_base=0.19, direction=-1)
            frame = _draw_bokeh_particles(frame, self.warm_particles, global_t, strength=0.72)

        return np.clip(_apply_vignette(frame, strength=0.18), 0, 255)


def prepare_audio(dest_wav: Path) -> Path:
    """Extract reference Tamil Christmas audio with gentle mastering, fade-in, fade-out."""
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(REF_VIDEO),
        "-t", f"{TOTAL_DURATION:.3f}",
        "-vn",
        "-af", (
            "highpass=f=60,"
            "acompressor=threshold=-18dB:ratio=2.2:attack=15:release=140,"
            "afade=t=in:st=0:d=0.35,"
            f"afade=t=out:st={TOTAL_DURATION - 1.1:.3f}:d=1.10,"
            "alimiter=limit=0.95"
        ),
        "-ar", "48000", "-ac", "2",
        str(dest_wav),
    ]
    subprocess.run(cmd, check=True)
    return dest_wav


def main() -> None:
    t0 = time.time()
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    print("Loading & precomputing light bloom maps for all 10 Veeralur scenes...")
    renderers = [SceneRenderer(spec) for spec in SCENES]
    opening_rgba = _create_opening_title_rgba()
    closing_rgba = _create_closing_title_rgba()
    corner_rgba = _create_corner_brand_rgba()

    # Check key preview timestamps to save verification stills
    preview_targets = {
        "01_open_2.0s.jpg": 2.0,
        "02_signs_7.5s.jpg": 7.5,
        "03_prep_12.5s.jpg": 12.5,
        "04_crib_18.5s.jpg": 18.5,
        "05_kitchen_23.8s.jpg": 23.8,
        "06_priest_29.5s.jpg": 29.5,
        "07_carols_36.5s.jpg": 36.5,
        "08_sleep_44.0s.jpg": 44.0,
        "09_gifts_48.8s.jpg": 48.8,
        "10_finale_52.0s.jpg": 52.0,
    }
    preview_frames = {int(round(ts * FPS)): name for name, ts in preview_targets.items()}

    with tempfile.TemporaryDirectory(prefix="veeralur_reel_") as tmp_dir:
        tmp = Path(tmp_dir)
        audio_wav = prepare_audio(tmp / "master_audio.wav")

        # Stream raw BGR24 frames straight to FFmpeg libx264 High Profile
        ff_cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{W}x{H}", "-r", str(FPS),
            "-i", "-",
            "-i", str(audio_wav),
            "-c:v", "libx264", "-preset", "medium", "-crf", "17",
            "-profile:v", "high", "-level", "4.2",
            "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest", "-movflags", "+faststart",
            str(OUT_VIDEO),
        ]
        print(f"Rendering {TOTAL_FRAMES} frames ({TOTAL_DURATION:.2f}s @ {FPS}fps, {W}x{H}) -> {OUT_VIDEO}")
        proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None

        for fi in range(TOTAL_FRAMES):
            t = fi / float(FPS)

            # Find active scene(s) including gentle crossfade overlap centered on cut points
            active = None
            nxt = None
            xf_alpha = 0.0
            for idx, sc in enumerate(SCENES):
                if sc.start_sec <= t < sc.end_sec or (idx == len(SCENES) - 1 and t >= sc.start_sec):
                    active = idx
                    # Crossfade into next scene during final XFADE_SEC of current scene
                    if idx < len(SCENES) - 1:
                        rem = sc.end_sec - t
                        if rem < XFADE_SEC:
                            nxt = idx + 1
                            xf_alpha = ease_sine((XFADE_SEC - rem) / XFADE_SEC)
                    break
            if active is None:
                active = len(SCENES) - 1

            sc_a = SCENES[active]
            dur_a = sc_a.end_sec - sc_a.start_sec
            frame = renderers[active].render_at(t - sc_a.start_sec, t, dur_a)

            if nxt is not None and xf_alpha > 0.002:
                sc_b = SCENES[nxt]
                dur_b = sc_b.end_sec - sc_b.start_sec
                # Extend local_t smoothly slightly negative during pre-fade overlap
                frame_b = renderers[nxt].render_at(max(0.0, t - sc_b.start_sec + XFADE_SEC * 0.5), t, dur_b + XFADE_SEC * 0.5)
                frame = frame * (1.0 - xf_alpha) + frame_b * xf_alpha

            # Gentle fade-in from warm dark at start & serene fade-out at very end
            if t < 0.45:
                frame = frame * ease_sine(t / 0.45)
            if t > TOTAL_DURATION - 0.65:
                frame = frame * ease_sine((TOTAL_DURATION - t) / 0.65)

            # Opening card (Scene 1 sky: 0.45s -> 4.35s)
            if 0.45 <= t <= 4.45:
                if t < 1.15:
                    op = ease_sine((t - 0.45) / 0.70)
                elif t > 3.70:
                    op = ease_sine((4.45 - t) / 0.75)
                else:
                    op = 1.0
                frame = _composite_rgba_bgr(frame, opening_rgba, op)

            # Subtle corner brand mark during middle story scenes (4.5s -> 49.4s)
            if 4.50 <= t <= 49.60:
                if t < 5.20:
                    cop = ease_sine((t - 4.50) / 0.70)
                elif t > 48.90:
                    cop = ease_sine((49.60 - t) / 0.70)
                else:
                    cop = 0.88
                frame = _composite_rgba_bgr(frame, corner_rgba, cop)

            # Closing card (Scene 10 sky: 49.75s -> 53.25s)
            if t >= 49.75:
                if t < 50.55:
                    clop = ease_sine((t - 49.75) / 0.80)
                elif t > TOTAL_DURATION - 0.55:
                    clop = ease_sine((TOTAL_DURATION - t) / 0.55)
                else:
                    clop = 1.0
                frame = _composite_rgba_bgr(frame, closing_rgba, clop)

            out_u8 = np.clip(frame, 0, 255).astype(np.uint8)
            proc.stdin.write(out_u8.tobytes())

            if fi in preview_frames:
                cv2.imwrite(str(PREVIEW_DIR / preview_frames[fi]), out_u8, [cv2.IMWRITE_JPEG_QUALITY, 93])

            if fi % 120 == 0 or fi == TOTAL_FRAMES - 1:
                elapsed = time.time() - t0
                print(f"  Frame {fi + 1:4d}/{TOTAL_FRAMES} ({t:5.2f}s) | elapsed {elapsed:5.1f}s", flush=True)

        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg exited with code {ret}")

    size_mb = OUT_VIDEO.stat().st_size / (1024 * 1024)
    print(f"DONE! Exported {OUT_VIDEO} ({size_mb:.2f} MB) in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
