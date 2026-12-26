#!/usr/bin/env python3
"""
Debby With Christ — Signature Illustrated Tamil Lyrical Reel Renderer (9:16)

Reuses the locked brand style defined in:
  Assets/styles/debby_with_christ_style.json

Features:
- HarfBuzz/RAQM complex Tamil text shaping (zero broken vowel signs/ligatures)
- Full-line feathered left-to-right sweep + blur-to-sharp dissolve + gentle upward drift
- Two-tier stacked Tamil typography (Luminous Pearl Ivory Serif + Sacred Antique Gold Sans)
- Audio-energy & mood-preset tone-reactive golden glow bloom & subtle breathing zoom
- Floating dreamy golden bokeh orbs & drifting warm dust motes/embers
- Gentle Ken Burns camera drift & soft cinematic top atmospheric scrim
- Discreet tiny italic watermark ("Debby With Christ") in safe lower-left zone
- Direct rawvideo pipe to ffmpeg H.264 (yuv420p, CRF 17) + AAC 192k audio
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import librosa
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

STUDIO_ROOT = Path("/home/nirmal/Viral-Reel-Studio")
DEFAULT_STYLE = STUDIO_ROOT / "Assets" / "styles" / "debby_with_christ_style.json"


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_sine(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 0.5 - 0.5 * math.cos(math.pi * t)


def load_audio_envelope(audio_path: Path, fps: int, duration: float) -> np.ndarray:
    """Compute smooth normalized per-frame RMS audio energy envelope (0..1)."""
    total_frames = int(round(duration * fps))
    y, sr = librosa.load(str(audio_path), sr=22050, mono=True)
    hop = max(1, int(sr / fps))
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=hop)[0]
    if rms.size == 0:
        return np.zeros(total_frames, dtype=np.float32)
    # Normalize robustly against 95th percentile so peaks feel lively without clipping
    p95 = float(np.percentile(rms, 95)) + 1e-6
    env = np.clip(rms / p95, 0.0, 1.25)
    # Resample to exact frame count
    xs_src = np.linspace(0.0, 1.0, len(env))
    xs_dst = np.linspace(0.0, 1.0, total_frames)
    env_f = np.interp(xs_dst, xs_src, env).astype(np.float32)
    # Smooth with short Gaussian-like kernel to prevent jitter
    win = max(3, int(fps * 0.16) | 1)
    kernel = np.hanning(win)
    kernel /= kernel.sum()
    env_s = np.convolve(env_f, kernel, mode="same").astype(np.float32)
    return env_s


def prepare_poster_canvas(poster_path: Path, out_w: int, out_h: int, overscan: float = 1.12) -> np.ndarray:
    """Cover-fit poster to slightly overscaled RGB float/uint8 array for smooth Ken Burns."""
    img = Image.open(poster_path).convert("RGB")
    target_w = int(round(out_w * overscan))
    target_h = int(round(out_h * overscan))
    iw, ih = img.size
    scale = max(target_w / iw, target_h / ih)
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    # Anchor slightly toward bottom-center so upper sky stays spacious & Jesus stays framed
    left = (nw - target_w) // 2
    top = int(round((nh - target_h) * 0.55))
    cropped = resized.crop((left, top, left + target_w, top + target_h))
    return np.array(cropped, dtype=np.uint8)


def render_text_plate(
    text: str,
    spec: dict[str, Any],
    max_width: int,
) -> dict[str, Any]:
    """
    Render a fully HarfBuzz/RAQM-shaped Tamil line ONCE into separate crisp,
    glow, and shadow RGBA plates (generously padded so vowel marks never clip).
    """
    font_path = spec["font_path"]
    base_size = int(spec["font_size_px"])
    min_size = int(spec.get("min_font_size_px", 32))
    condense = float(spec.get("horizontal_condense", 1.0))

    # Auto-fit font size so condensed line stays inside safe max width
    sz = base_size
    dummy = ImageDraw.Draw(Image.new("RGBA", (32, 32)))
    var_name = spec.get("variation_name")
    while sz > min_size:
        font = ImageFont.truetype(font_path, sz, layout_engine=ImageFont.Layout.RAQM)
        if var_name:
            try:
                font.set_variation_by_name(var_name)
            except Exception:
                pass
        bbox = dummy.textbbox((0, 0), text, font=font)
        tw = (bbox[2] - bbox[0]) * condense
        if tw <= max_width:
            break
        sz -= 2
    font = ImageFont.truetype(font_path, sz, layout_engine=ImageFont.Layout.RAQM)
    if var_name:
        try:
            font.set_variation_by_name(var_name)
        except Exception:
            pass
    bbox = dummy.textbbox((0, 0), text, font=font)
    raw_w = max(1, bbox[2] - bbox[0])
    raw_h = max(1, bbox[3] - bbox[1])

    glow_r = int(spec.get("glow_radius_px", 14))
    sh_r = int(spec.get("shadow_radius_px", 8))
    sh_off_x, sh_off_y = spec.get("shadow_offset_px", [0, 4])
    pad_x = max(glow_r, sh_r) * 2 + 28
    pad_y = max(glow_r, sh_r) * 2 + 34

    canvas_w = raw_w + pad_x * 2
    canvas_h = raw_h + pad_y * 2
    draw_x = pad_x - bbox[0]
    draw_y = pad_y - bbox[1]

    # 1) Main glyph mask
    mask_img = Image.new("L", (canvas_w, canvas_h), 0)
    md = ImageDraw.Draw(mask_img)
    md.text((draw_x, draw_y), text, font=font, fill=255)

    # Subtle horizontal condense for iconic tall editorial Tamil feel
    cond_w = max(1, int(round(canvas_w * condense)))
    if abs(condense - 1.0) > 1e-3:
        mask_img = mask_img.resize((cond_w, canvas_h), Image.Resampling.LANCZOS)

    # 2) Build crisp fill, golden glow, and dark shadow RGBA plates
    fill_rgb = hex_to_rgb(spec["color_hex"])
    glow_rgb = hex_to_rgb(spec["glow_hex"])
    sh_rgb = hex_to_rgb(spec["shadow_hex"])

    fill_arr = np.zeros((canvas_h, cond_w, 4), dtype=np.uint8)
    fill_arr[:, :, 0:3] = fill_rgb
    fill_arr[:, :, 3] = np.array(mask_img, dtype=np.uint8)

    # Soft outer golden glow
    glow_mask = mask_img.filter(ImageFilter.GaussianBlur(radius=glow_r))
    # Slightly strengthen outer halo softly
    glow_alpha = np.clip(np.array(glow_mask, dtype=np.float32) * 1.45, 0, 255).astype(np.uint8)
    glow_arr = np.zeros((canvas_h, cond_w, 4), dtype=np.uint8)
    glow_arr[:, :, 0:3] = glow_rgb
    glow_arr[:, :, 3] = glow_alpha

    # Soft blurred focus version for entrance dissolve (radius 9)
    blur_mask = mask_img.filter(ImageFilter.GaussianBlur(radius=8.5))
    blur_arr = np.zeros((canvas_h, cond_w, 4), dtype=np.uint8)
    blur_arr[:, :, 0:3] = fill_rgb
    blur_arr[:, :, 3] = np.array(blur_mask, dtype=np.uint8)

    # Drop shadow
    sh_canvas = Image.new("L", (cond_w, canvas_h), 0)
    sh_canvas.paste(mask_img, (int(sh_off_x), int(sh_off_y)))
    sh_mask = sh_canvas.filter(ImageFilter.GaussianBlur(radius=sh_r))
    sh_arr = np.zeros((canvas_h, cond_w, 4), dtype=np.uint8)
    sh_arr[:, :, 0:3] = sh_rgb
    sh_arr[:, :, 3] = np.array(sh_mask, dtype=np.uint8)

    # Find horizontal ink bounds (for tight feathered left-to-right sweep)
    alpha_np = np.array(mask_img)
    col_has_ink = np.where(alpha_np.max(axis=0) > 8)[0]
    ink_x0 = int(col_has_ink[0]) if len(col_has_ink) else 0
    ink_x1 = int(col_has_ink[-1]) if len(col_has_ink) else cond_w - 1

    # Find vertical ink bounds for clean inter-line spacing
    row_has_ink = np.where(alpha_np.max(axis=1) > 8)[0]
    ink_y0 = int(row_has_ink[0]) if len(row_has_ink) else 0
    ink_y1 = int(row_has_ink[-1]) if len(row_has_ink) else canvas_h - 1

    return {
        "fill": fill_arr,
        "blur": blur_arr,
        "glow": glow_arr,
        "shadow": sh_arr,
        "w": cond_w,
        "h": canvas_h,
        "ink_x0": ink_x0,
        "ink_x1": ink_x1,
        "ink_y0": ink_y0,
        "ink_y1": ink_y1,
        "ink_h": max(1, ink_y1 - ink_y0),
        "glow_alpha_base": float(spec.get("glow_alpha_base", 0.36)),
        "shadow_alpha": float(spec.get("shadow_alpha", 0.85)),
    }


def render_watermark_plate(wm_spec: dict[str, Any]) -> np.ndarray:
    """Pre-render discreet italic watermark RGBA plate with warm golden glow + dark contrast shadow."""
    text = wm_spec["text"]
    font = ImageFont.truetype(wm_spec["font_path"], int(wm_spec["font_size_px"]))
    dummy = ImageDraw.Draw(Image.new("RGBA", (16, 16)))
    bbox = dummy.textbbox((0, 0), text, font=font)
    glow_r = float(wm_spec.get("glow_radius_px", 6.5))
    pad = max(16, int(math.ceil(glow_r * 2.5)))
    w = (bbox[2] - bbox[0]) + pad * 2
    h = (bbox[3] - bbox[1]) + pad * 2
    dx, dy = pad - bbox[0], pad - bbox[1]

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sh_rgb = hex_to_rgb(wm_spec.get("shadow_hex", "#050A14"))
    sh_r = float(wm_spec.get("shadow_radius_px", 4.5))
    sh_a = int(round(255 * float(wm_spec.get("shadow_alpha", 0.92))))

    # 1) Soft dark backing shadow so the glowing watermark stays legible over light OR dark areas
    sh1 = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(sh1).text((dx, dy + 1), text, font=font, fill=(*sh_rgb, sh_a), stroke_width=4, stroke_fill=(*sh_rgb, sh_a))
    img = Image.alpha_composite(img, sh1.filter(ImageFilter.GaussianBlur(radius=sh_r)))

    # 2) Outer & inner warm luminous glow halo ("glow text")
    gl_rgb = hex_to_rgb(wm_spec.get("glow_hex", "#F2C464"))
    gl_a = int(round(255 * float(wm_spec.get("glow_alpha", 0.85))))
    gl_outer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(gl_outer).text((dx, dy), text, font=font, fill=(*gl_rgb, gl_a), stroke_width=3, stroke_fill=(*gl_rgb, gl_a))
    img = Image.alpha_composite(img, gl_outer.filter(ImageFilter.GaussianBlur(radius=glow_r)))

    gl_inner = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(gl_inner).text((dx, dy), text, font=font, fill=(*gl_rgb, min(255, int(gl_a * 0.95))), stroke_width=1, stroke_fill=(*gl_rgb, min(255, int(gl_a * 0.95))))
    img = Image.alpha_composite(img, gl_inner.filter(ImageFilter.GaussianBlur(radius=2.2)))

    # 3) Crisp dark hairline contour + luminous ivory foreground text
    fg_rgb = hex_to_rgb(wm_spec.get("color_hex", "#FFF6E5"))
    fg_a = int(round(255 * float(wm_spec.get("alpha", 0.94))))
    ImageDraw.Draw(img).text((dx, dy), text, font=font, fill=(*fg_rgb, fg_a), stroke_width=1, stroke_fill=(*sh_rgb, int(sh_a * 0.65)))
    return np.array(img, dtype=np.uint8)


def blend_rgba_onto_rgb(dst: np.ndarray, src_rgba: np.ndarray, x: int, y: int, alpha_mult: float = 1.0) -> None:
    """In-place fast alpha blend of RGBA uint8 plate onto RGB uint8 canvas."""
    if alpha_mult <= 0.002:
        return
    dh, dw, _ = dst.shape
    sh, sw, _ = src_rgba.shape
    x0 = max(0, x)
    y0 = max(0, y)
    x1 = min(dw, x + sw)
    y1 = min(dh, y + sh)
    if x1 <= x0 or y1 <= y0:
        return
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)

    patch = src_rgba[sy0:sy1, sx0:sx1]
    a = (patch[:, :, 3:4].astype(np.float32) * (alpha_mult / 255.0))
    inv_a = 1.0 - a
    roi = dst[y0:y1, x0:x1].astype(np.float32)
    fg = patch[:, :, 0:3].astype(np.float32)
    dst[y0:y1, x0:x1] = np.clip(fg * a + roi * inv_a, 0, 255).astype(np.uint8)


def blend_plate_with_sweep(
    dst: np.ndarray,
    plate: dict[str, Any],
    cx: int,
    top_y: int,
    reveal_p: float,
    exit_alpha: float,
    glow_mult: float,
    energy: float,
    drift_px: float,
) -> None:
    """
    Composite a single Tamil line with smooth left-to-right feathered sweep,
    blur-to-sharp dissolve, tone-reactive golden glow, and upward drift.
    Never breaks Tamil Unicode shaping because the full line is pre-shaped by RAQM.
    """
    if reveal_p <= 0.0 or exit_alpha <= 0.002:
        return
    pw, ph = plate["w"], plate["h"]
    # Align horizontally on frame center using ink bounds
    x = int(round(cx - (plate["ink_x0"] + plate["ink_x1"]) * 0.5))
    # Align vertically using ink_y0 so spacing between Line 1 & Line 2 is exact
    eased = ease_out_cubic(reveal_p)
    y = int(round(top_y - plate["ink_y0"] + (1.0 - eased) * drift_px))

    # Build horizontal feathered sweep mask (soft ~22% width feather)
    xs = np.arange(pw, dtype=np.float32)
    span = max(24.0, float(plate["ink_x1"] - plate["ink_x0"]))
    feather = max(36.0, span * 0.30)
    # Sweep head travels from ink_x0 - feather*0.6 to ink_x1 + feather*1.0
    head = (plate["ink_x0"] - feather * 0.4) + eased * (span + feather * 1.45)
    sweep = np.clip((head - xs) / feather, 0.0, 1.0)[None, :, None]  # (1, pw, 1)
    # Also gently ramp overall opacity on the very first 20% for silky entrance
    global_a = exit_alpha * min(1.0, reveal_p / 0.22)

    # Crop bounds
    dh, dw, _ = dst.shape
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dw, x + pw), min(dh, y + ph)
    if x1 <= x0 or y1 <= y0:
        return
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
    sw_m = sweep[:, sx0:sx1, :]

    roi = dst[y0:y1, x0:x1].astype(np.float32)

    # 1) Drop shadow (normal alpha)
    sh = plate["shadow"][sy0:sy1, sx0:sx1]
    sh_a = (sh[:, :, 3:4].astype(np.float32) / 255.0) * sw_m * global_a * plate["shadow_alpha"]
    roi = sh[:, :, 0:3].astype(np.float32) * sh_a + roi * (1.0 - sh_a)

    # 2) Golden glow (additive screen-like bloom driven by mood + live audio energy!)
    gl = plate["glow"][sy0:sy1, sx0:sx1]
    glow_strength = plate["glow_alpha_base"] * glow_mult * (0.78 + 0.42 * energy)
    gl_a = (gl[:, :, 3:4].astype(np.float32) / 255.0) * sw_m * global_a * glow_strength
    roi = np.clip(roi + gl[:, :, 0:3].astype(np.float32) * gl_a, 0, 255)

    # 3) Main text: smoothly blend from blurred plate -> razor-sharp plate
    sharp_mix = ease_out_cubic(min(1.0, reveal_p / 0.82))
    fl = plate["fill"][sy0:sy1, sx0:sx1]
    bl = plate["blur"][sy0:sy1, sx0:sx1]
    fg_rgb = fl[:, :, 0:3].astype(np.float32)
    fg_a_sharp = (fl[:, :, 3:4].astype(np.float32) / 255.0)
    fg_a_blur = (bl[:, :, 3:4].astype(np.float32) / 255.0)
    fg_a = (fg_a_blur * (1.0 - sharp_mix) + fg_a_sharp * sharp_mix) * sw_m * global_a
    roi = fg_rgb * fg_a + roi * (1.0 - fg_a)

    dst[y0:y1, x0:x1] = np.clip(roi, 0, 255).astype(np.uint8)


def build_top_scrim_and_vignette(w: int, h: int, atmo: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """Precompute top gradient scrim overlay and subtle edge vignette multiplier."""
    scrim_rgb = np.array(hex_to_rgb(atmo.get("top_scrim_hex", "#07101F")), dtype=np.float32)
    max_a = float(atmo.get("top_scrim_max_alpha", 0.56))
    end_y = float(atmo.get("top_scrim_fade_end_y_ratio", 0.39)) * h
    ys = np.arange(h, dtype=np.float32)
    # Smooth cosine falloff down to 0
    t = np.clip(ys / max(1.0, end_y), 0.0, 1.0)
    alpha_y = max_a * (0.5 + 0.5 * np.cos(math.pi * t))
    alpha_y = alpha_y[:, None, None]  # (h, 1, 1)
    scrim = (alpha_y, scrim_rgb.reshape(1, 1, 3))

    # Subtle radial vignette
    vig_s = float(atmo.get("vignette_strength", 0.30))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - w * 0.5) / (w * 0.55)
    ny = (yy - h * 0.52) / (h * 0.58)
    dist2 = nx * nx + ny * ny
    vig = np.clip(1.0 - vig_s * np.maximum(0.0, dist2 - 0.38) ** 1.35, 0.58, 1.0)[:, :, None]
    return scrim, vig.astype(np.float32)


def make_bokeh_sprite(radius: int, color: tuple[int, int, int]) -> np.ndarray:
    """Create a soft dreamy out-of-focus bokeh disc sprite (float32 RGB additive)."""
    size = radius * 2 + 12
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    c = (size - 1) * 0.5
    d = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / max(1.0, float(radius))
    # Soft disc with delicate brighter rim typical of real cinema lens bokeh
    core = np.clip(1.0 - d * d, 0.0, 1.0) ** 0.75
    ring = np.exp(-((d - 0.80) / 0.16) ** 2) * 0.38
    profile = np.clip(core * 0.65 + ring, 0.0, 1.0) * (d < 1.15)
    profile = cv2.GaussianBlur(profile, (0, 0), max(1.5, radius * 0.18))
    rgb = np.zeros((size, size, 3), dtype=np.float32)
    for ch in range(3):
        rgb[:, :, ch] = profile * color[ch]
    return rgb


def init_particles(w: int, h: int, atmo: dict[str, Any], seed: int = 77) -> tuple[list[dict], list[dict]]:
    rng = np.random.default_rng(seed)
    bokeh_colors = [
        (255, 214, 128),  # champagne gold
        (246, 190, 92),   # warm amber
        (255, 238, 192),  # pearl gold
        (218, 162, 74),   # antique gold
    ]
    bokehs = []
    for _ in range(int(atmo.get("bokeh_count", 24))):
        r = int(rng.integers(18, 56))
        col = bokeh_colors[int(rng.integers(0, len(bokeh_colors)))]
        bokehs.append({
            "x": float(rng.uniform(0.03 * w, 0.97 * w)),
            "y": float(rng.uniform(0.02 * h, 0.78 * h)),
            "vy": float(rng.uniform(6.0, 18.0)),
            "sway_amp": float(rng.uniform(10.0, 28.0)),
            "sway_freq": float(rng.uniform(0.18, 0.45)),
            "phase": float(rng.uniform(0, 2 * math.pi)),
            "base_alpha": float(rng.uniform(0.09, 0.24)),
            "sprite": make_bokeh_sprite(r, col),
            "r": r,
        })

    embers = []
    for _ in range(int(atmo.get("ember_count", 36))):
        embers.append({
            "x": float(rng.uniform(0.04 * w, 0.96 * w)),
            "y": float(rng.uniform(0.05 * h, 0.96 * h)),
            "vy": float(rng.uniform(16.0, 42.0)),
            "sway_amp": float(rng.uniform(6.0, 20.0)),
            "sway_freq": float(rng.uniform(0.35, 0.85)),
            "phase": float(rng.uniform(0, 2 * math.pi)),
            "rad": float(rng.uniform(1.6, 3.8)),
            "alpha": float(rng.uniform(0.30, 0.72)),
        })
    return bokehs, embers


def render_particles_onto_frame(
    frame: np.ndarray,
    bokehs: list[dict],
    embers: list[dict],
    t: float,
    energy: float,
) -> None:
    h, w, _ = frame.shape
    f = frame.astype(np.float32)

    # Golden out-of-focus bokeh orbs
    e_boost = 0.82 + 0.48 * energy
    for b in bokehs:
        cy = (b["y"] - b["vy"] * t) % (h * 0.88)
        cx = b["x"] + math.sin(t * b["sway_freq"] + b["phase"]) * b["sway_amp"]
        twinkle = 0.72 + 0.28 * math.sin(t * 0.9 + b["phase"] * 2.1)
        a = b["base_alpha"] * twinkle * e_boost
        sp = b["sprite"]
        sh, sw, _ = sp.shape
        x = int(round(cx - sw * 0.5))
        y = int(round(cy - sh * 0.5))
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(w, x + sw), min(h, y + sh)
        if x1 > x0 and y1 > y0:
            sx0, sy0 = x0 - x, y0 - y
            sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
            f[y0:y1, x0:x1] += sp[sy0:sy1, sx0:sx1] * a

    # Delicate floating golden embers/dust motes
    ember_overlay = np.zeros((h, w, 3), dtype=np.uint8)
    for em in embers:
        cy = (em["y"] - em["vy"] * t) % h
        cx = em["x"] + math.sin(t * em["sway_freq"] + em["phase"]) * em["sway_amp"]
        twinkle = 0.55 + 0.45 * math.sin(t * 1.7 + em["phase"])
        val = int(round(np.clip(em["alpha"] * twinkle * e_boost * 255, 0, 255)))
        if val > 18:
            col = (val, int(val * 0.84), int(val * 0.48))
            cv2.circle(ember_overlay, (int(round(cx)), int(round(cy))), max(1, int(round(em["rad"]))), col, -1, cv2.LINE_AA)
    ember_blur = cv2.GaussianBlur(ember_overlay, (5, 5), 1.4)
    f += ember_blur.astype(np.float32) * 0.85

    frame[:] = np.clip(f, 0, 255).astype(np.uint8)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a Debby With Christ 9:16 Tamil lyrical reel.")
    parser.add_argument("--poster", required=True, help="Path to 9:16 illustrated Jesus poster image.")
    parser.add_argument("--audio", required=True, help="Path to audio file (WAV/MP3).")
    parser.add_argument("--lyrics", required=True, help="Path to verified lyrics timeline JSON.")
    parser.add_argument("--out", required=True, help="Output MP4 path.")
    parser.add_argument("--style", default=str(DEFAULT_STYLE), help="Style profile JSON path.")
    parser.add_argument("--preview-dir", default="", help="Optional directory to save QA keyframes.")
    args = parser.parse_args()

    style_path = Path(args.style)
    poster_path = Path(args.poster)
    audio_path = Path(args.audio)
    lyrics_path = Path(args.lyrics)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    style = json.loads(style_path.read_text(encoding="utf-8"))
    lyrics_data = json.loads(lyrics_path.read_text(encoding="utf-8"))

    W = int(style["canvas"]["width"])
    H = int(style["canvas"]["height"])
    FPS = int(style["canvas"]["fps"])
    duration = float(lyrics_data["duration_sec"])
    total_frames = int(round(duration * FPS))

    print(f"[Debby With Christ] Loading poster: {poster_path.name}")
    poster_big = prepare_poster_canvas(poster_path, W, H, overscan=1.12)
    ph_big, pw_big, _ = poster_big.shape

    print(f"[Debby With Christ] Analyzing audio energy: {audio_path.name} ({duration:.2f}s)")
    energy_env = load_audio_envelope(audio_path, FPS, duration)

    # Pre-render RAQM-shaped lyric cards
    typo = style["typography"]
    place = typo["placement"]
    max_txt_w = int(round(W * float(place["max_width_ratio"])))
    line_gap = int(place["line_gap_px"])
    block_top_y = int(round(H * float(place["block_top_y_ratio"])))
    center_x = int(round(W * float(place["center_x_ratio"])))

    anim = style["animation"]
    tone_presets = anim["tone_presets"]
    l1_rev_base = float(anim["line1_reveal_sec"])
    l2_rev_base = float(anim["line2_reveal_sec"])
    exit_fade_sec = float(anim["exit_fade_sec"])
    drift_px = float(anim["vertical_drift_px"])
    cam = anim["camera_drift"]
    zoom_start = float(cam["zoom_start"])
    zoom_end = float(cam["zoom_end"])
    pan_y_ratio = float(cam.get("pan_y_ratio", -0.012))

    cards = []
    for c in lyrics_data["cards"]:
        l1_plate = render_text_plate(c["line1"], typo["line1"], max_txt_w)
        l2_plate = render_text_plate(c["line2"], typo["line2"], max_txt_w) if c.get("line2") else None
        mood = tone_presets.get(c.get("mood", "tender"), tone_presets["tender"])
        cards.append({
            **c,
            "l1_plate": l1_plate,
            "l2_plate": l2_plate,
            "mood_cfg": mood,
        })
    print(f"[Debby With Christ] Pre-rendered {len(cards)} HarfBuzz/RAQM Tamil lyric cards.")

    watermark_plate = render_watermark_plate(typo["watermark"])
    wm_x = int(typo["watermark"]["position"]["x_px"])
    wm_y = int(typo["watermark"]["position"]["y_px"])

    (scrim_alpha, scrim_rgb), vignette = build_top_scrim_and_vignette(W, H, anim["atmosphere"])
    bokehs, embers = init_particles(W, H, anim["atmosphere"])

    # Precompute subtle warm radial aura mask centered behind Jesus' upper chest/shoulders
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    aura_d = ((xx - W * 0.50) / (W * 0.58)) ** 2 + ((yy - H * 0.52) / (H * 0.34)) ** 2
    aura_mask = np.exp(-aura_d * 1.35)[:, :, None].astype(np.float32)
    aura_col = np.array([255.0, 198.0, 102.0], dtype=np.float32).reshape(1, 1, 3)

    # Preview capture frames (midpoint of key cards)
    preview_dir = Path(args.preview_dir) if args.preview_dir else None
    preview_targets: dict[int, str] = {}
    if preview_dir:
        preview_dir.mkdir(parents=True, exist_ok=True)
        for c in cards:
            mid_t = min(c["end"] - 0.5, max(c["line2_start"] + 0.65, (c["start"] + c["end"]) * 0.55))
            preview_targets[int(round(mid_t * FPS))] = f"card_{c['id']:02d}.jpg"
        # Also grab an early sweep frame to verify zero broken shaping mid-animation!
        preview_targets[int(round(10.55 * FPS))] = "sweep_check.jpg"

    # Launch ffmpeg rawvideo encoder with audio fade-in/fade-out
    fade_out_start = max(0.0, duration - 1.65)
    ffmpeg_cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "pipe:0",
        "-i", str(audio_path),
        "-filter_complex",
        f"[1:a]afade=t=in:st=0:d=0.10,afade=t=out:st={fade_out_start:.2f}:d=1.60[aout]",
        "-map", "0:v", "-map", "[aout]",
        "-c:v", style["canvas"]["codec"],
        "-preset", style["canvas"]["preset"],
        "-crf", str(style["canvas"]["crf"]),
        "-pix_fmt", style["canvas"]["pix_fmt"],
        "-movflags", "+faststart",
        "-c:a", style["canvas"]["audio_codec"],
        "-b:a", style["canvas"]["audio_bitrate"],
        "-ar", str(style["canvas"]["audio_sample_rate"]),
        "-shortest",
        str(out_path),
    ]
    print(f"[Debby With Christ] Rendering {total_frames} frames @ {FPS}fps -> {out_path}")
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    t0 = time.time()
    for fi in range(total_frames):
        t = fi / FPS
        prog = fi / max(1, total_frames - 1)
        energy = float(energy_env[fi]) if fi < len(energy_env) else 0.0

        # Active card lookup
        active_card = None
        for c in cards:
            if c["start"] <= t <= c["end"] + 0.05:
                active_card = c
                break
        mood_cfg = active_card["mood_cfg"] if active_card else {"glow_mult": 1.0, "reveal_mult": 1.0, "zoom_pulse": 0.004}

        # Smooth camera Ken Burns zoom + gentle breathing pulse synced to tone & energy
        base_zoom = zoom_start + (zoom_end - zoom_start) * ease_in_out_sine(prog)
        breathe = math.sin(t * 0.55) * 0.005 + energy * float(mood_cfg["zoom_pulse"])
        cur_zoom = min(1.115, base_zoom + breathe)
        crop_w = int(round(pw_big / cur_zoom))
        crop_h = int(round(ph_big / cur_zoom))
        max_dx = max(0, pw_big - crop_w)
        max_dy = max(0, ph_big - crop_h)
        cx_crop = max_dx // 2 + int(round(math.sin(t * 0.22) * min(max_dx * 0.16, 12.0)))
        cy_base = int(round(max_dy * 0.55))
        cy_shift = int(round(pan_y_ratio * H * prog))
        cy_crop = int(np.clip(cy_base + cy_shift, 0, max_dy))
        frame = cv2.resize(poster_big[cy_crop:cy_crop + crop_h, cx_crop:cx_crop + crop_w], (W, H), interpolation=cv2.INTER_LINEAR)

        # Gentle golden aura bloom behind Jesus reacting softly to audio energy
        aura_strength = (0.045 + 0.095 * energy) * float(mood_cfg["glow_mult"]) * 0.72
        frame_f = frame.astype(np.float32)
        frame_f += aura_mask * aura_col * min(0.18, aura_strength)

        # Soft top atmospheric gradient scrim (ensures lyrics pop cleanly every frame)
        frame_f = scrim_rgb * scrim_alpha + frame_f * (1.0 - scrim_alpha)

        # Subtle edge vignette
        frame_f *= vignette
        frame = np.clip(frame_f, 0, 255).astype(np.uint8)

        # Dreamy floating golden bokeh orbs & drifting dust motes
        render_particles_onto_frame(frame, bokehs, embers, t, energy)

        # Signature two-line HarfBuzz/RAQM Tamil lyric reveal
        if active_card is not None:
            l1_dur = l1_rev_base * float(mood_cfg["reveal_mult"])
            l2_dur = l2_rev_base * float(mood_cfg["reveal_mult"])
            l1_p = max(0.0, min(1.0, (t - active_card["start"]) / max(0.15, l1_dur)))
            l2_p = max(0.0, min(1.0, (t - active_card["line2_start"]) / max(0.15, l2_dur)))
            # Soft exit fade
            rem = active_card["end"] - t
            exit_a = ease_in_out_sine(rem / exit_fade_sec) if rem < exit_fade_sec else 1.0
            exit_lift = (1.0 - exit_a) * -10.0

            l1_plate = active_card["l1_plate"]
            l2_plate = active_card["l2_plate"]
            glow_mult = float(mood_cfg["glow_mult"])

            # Slight extra lift for shorter single-line heights to stay balanced in sky space
            card_top_y = block_top_y + int(round(exit_lift))
            blend_plate_with_sweep(frame, l1_plate, center_x, card_top_y, l1_p, exit_a, glow_mult, energy, drift_px)
            if l2_plate is not None and l2_p > 0.0:
                l2_top_y = card_top_y + l1_plate["ink_h"] + line_gap
                blend_plate_with_sweep(frame, l2_plate, center_x, l2_top_y, l2_p, exit_a, glow_mult * 0.92, energy, drift_px * 0.85)

        # Discreet tiny watermark: "Debby With Christ"
        blend_rgba_onto_rgb(frame, watermark_plate, wm_x, wm_y, 1.0)

        # Gentle fade-in (0.45s) & fade-out (1.35s) synced to music
        if t < 0.45:
            fade_m = ease_in_out_sine(t / 0.45)
            frame = (frame.astype(np.float32) * fade_m).astype(np.uint8)
        elif t > duration - 1.35:
            fade_m = ease_in_out_sine((duration - t) / 1.35)
            frame = (frame.astype(np.float32) * max(0.0, fade_m)).astype(np.uint8)

        if preview_dir and fi in preview_targets:
            cv2.imwrite(str(preview_dir / preview_targets[fi]), cv2.cvtColor(frame, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 92])

        proc.stdin.write(frame.tobytes())

        if fi % 150 == 0 or fi == total_frames - 1:
            elapsed = time.time() - t0
            rate = (fi + 1) / max(1e-3, elapsed)
            print(f"  frame {fi + 1}/{total_frames} ({100.0 * (fi + 1) / total_frames:5.1f}%) | {rate:.1f} fps | {elapsed:.1f}s")

    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        print(f"ERROR: ffmpeg exited with code {rc}", file=sys.stderr)
        return rc
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"[Debby With Christ] DONE! Saved {out_path} ({size_mb:.2f} MB) in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
