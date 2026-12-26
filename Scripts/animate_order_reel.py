#!/usr/bin/env python3
"""
High-precision Pixar-3D Facial Rig & Lip-Sync Animator for noorder.png
Inspired by Style-Reference/order.mp4 — upgraded with:
  - Syllable-accurate lip-sync tied to exact order_audio.wav RMS + pitch
  - Two-speaker turn delivery (Jesus calm deep voice left, Boy frantic right)
  - Auto-extracted pixel-exact 4-eye socket masks (ZERO blink spillover!)
  - Boy mouth morphs his ACTUAL original Pixar 3D teeth/tongue/cavity (no sticker look!)
  - Jesus mouth opens strictly UNDERNEATH his preserved real sculpted brown mustache
  - Jaw & beard mesh-warp articulation so chins/beards move naturally with speech
  - Eyebrow expression warps (shock, furrow, double-take, knowing smile)
  - Subtle pupil gaze micro-shifts & natural head/body breathing & micro-nods
  - Crisp 1080x1920 (9:16) output preserving 100% of both characters cleanly
"""

import argparse
import math
import subprocess
from pathlib import Path

import cv2
import numpy as np

# Paths
STUDIO_ROOT = Path("/home/nirmal/Viral-Reel-Studio")
SRC_IMAGE = STUDIO_ROOT / "Raw-Footage" / "noorder.png"
REF_VIDEO = STUDIO_ROOT / "Style-Reference" / "order.mp4"
OUT_DIR = STUDIO_ROOT / "Export"
TEST_DIR = STUDIO_ROOT / "Assets" / "cache" / "order_rig_test"

FPS = 30
TARGET_W, TARGET_H = 1080, 1920


# ---------------------------------------------------------------------------
# 1. Dialogue Keyframes (aligned to order_audio.wav RMS + pitch analysis)
#    Mouth tuple: (open, width, round, smile, teeth)
# ---------------------------------------------------------------------------

def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _eval_kf(keyframes, t: float, default):
    if not keyframes:
        return default
    if t <= keyframes[0][0]:
        return keyframes[0][1:]
    if t >= keyframes[-1][0]:
        return keyframes[-1][1:]
    for i in range(len(keyframes) - 1):
        t0, *v0 = keyframes[i]
        t1, *v1 = keyframes[i + 1]
        if t0 <= t <= t1:
            u = _ease((t - t0) / max(1e-6, t1 - t0))
            return tuple(a + (b - a) * u for a, b in zip(v0, v1))
    return keyframes[-1][1:]


# Boy (Right) — frantic Tamil comedy dialogue
BOY_MOUTH_KF = [
    (0.00, 0.30, 0.96, 0.05, -0.10, 0.50),
    (0.24, 0.06, 0.94, 0.00, -0.15, 0.00),

    # 0.30-1.10s: "Naan order pannala!"
    (0.30, 0.06, 0.96, 0.00, -0.15, 0.00),
    (0.39, 0.92, 1.04, 0.05, -0.10, 0.90),   # Naa-
    (0.49, 0.42, 0.98, 0.00, -0.10, 0.50),   # -n
    (0.56, 0.86, 0.72, 0.82, -0.10, 0.30),   # or-
    (0.67, 0.30, 0.96, 0.10, -0.15, 0.60),   # -der
    (0.75, 0.00, 0.90, 0.00, -0.18, 0.00),   # p- (lips press!)
    (0.83, 0.88, 1.06, 0.00, -0.08, 0.88),   # -a-
    (0.91, 0.34, 1.02, 0.00, -0.08, 0.55),   # -nn-
    (0.99, 0.95, 1.10, 0.00, -0.04, 0.92),   # -a-
    (1.07, 0.40, 1.10, 0.00, -0.04, 0.70),   # -la
    (1.16, 0.10, 0.94, 0.00, -0.18, 0.00),

    # 1.35-1.85s: comedic gasp / "Ah?!" reaction
    (1.33, 0.14, 0.90, 0.10, -0.22, 0.15),
    (1.44, 0.98, 0.74, 0.82, -0.18, 0.32),
    (1.62, 0.62, 0.84, 0.55, -0.18, 0.40),
    (1.76, 0.88, 0.90, 0.35, -0.15, 0.70),
    (1.90, 0.22, 0.94, 0.10, -0.20, 0.15),
    (2.18, 0.06, 0.94, 0.00, -0.20, 0.00),

    # 2.25-3.05s: "Naan order pannala!" (2nd emphatic time)
    (2.26, 0.04, 0.95, 0.00, -0.20, 0.00),
    (2.34, 0.94, 1.06, 0.05, -0.14, 0.90),   # Naa-
    (2.44, 0.46, 0.96, 0.10, -0.14, 0.50),   # -n
    (2.53, 0.86, 0.72, 0.85, -0.14, 0.28),   # or-
    (2.65, 0.28, 0.95, 0.05, -0.16, 0.48),   # -der
    (2.74, 0.00, 0.90, 0.00, -0.20, 0.00),   # p-
    (2.83, 0.84, 1.06, 0.00, -0.14, 0.84),   # -anna-
    (2.97, 0.62, 1.10, 0.00, -0.10, 0.78),   # -la!
    (3.10, 0.10, 0.94, 0.00, -0.22, 0.00),

    # 3.85-4.25s: "Ees!" / "Yes!"
    (3.82, 0.10, 0.95, 0.00, -0.20, 0.00),
    (3.94, 0.68, 1.12, 0.00, -0.05, 0.95),
    (4.12, 0.36, 1.16, 0.00, 0.00, 0.95),
    (4.28, 0.08, 0.94, 0.00, -0.18, 0.00),

    # 4.55-5.00s: listening startled to Jesus's deep "Ah?"
    (4.52, 0.12, 0.90, 0.05, -0.20, 0.10),
    (4.65, 0.42, 0.84, 0.35, -0.22, 0.25),
    (4.95, 0.14, 0.92, 0.05, -0.20, 0.00),

    # 5.75-6.05s: "Boss!"
    (5.72, 0.00, 0.88, 0.00, -0.18, 0.00),   # B-
    (5.83, 0.90, 0.74, 0.80, -0.10, 0.35),   # -oo-
    (5.97, 0.38, 1.14, 0.00, -0.04, 0.92),   # -ss!
    (6.08, 0.08, 0.94, 0.00, -0.18, 0.00),

    # 6.35-7.25s: Listening stunned while Jesus calmly says "Yes boss!"
    (6.40, 0.06, 0.92, 0.00, -0.22, 0.00),
    (6.95, 0.24, 0.88, 0.18, -0.25, 0.18),
    (7.25, 0.08, 0.92, 0.00, -0.24, 0.00),

    # 7.50-8.08s: "Order!"
    (7.50, 0.08, 0.92, 0.05, -0.20, 0.00),
    (7.63, 0.96, 0.72, 0.85, -0.16, 0.28),   # OR-
    (7.80, 0.44, 0.96, 0.15, -0.18, 0.58),   # -d-
    (7.97, 0.78, 1.04, 0.10, -0.18, 0.84),   # -er!
    (8.10, 0.06, 0.92, 0.00, -0.26, 0.00),

    # 8.15-8.82s: Rhythmic woodblock/tap meme beat — tight annoyed frown (NO flapping!)
    (8.45, 0.02, 0.88, 0.00, -0.30, 0.00),
    (8.85, 0.06, 0.92, 0.00, -0.26, 0.00),

    # 8.90-9.60s: "Nahi!"
    (8.98, 0.98, 1.06, 0.08, -0.20, 0.90),   # Naa-
    (9.18, 0.66, 1.14, 0.00, -0.14, 0.95),   # -hi!
    (9.32, 0.92, 1.12, 0.02, -0.16, 0.92),   # -iii!
    (9.50, 0.46, 1.14, 0.00, -0.16, 0.82),
    (9.64, 0.06, 0.94, 0.00, -0.24, 0.00),

    # 9.88-10.68s: "This property!"
    (9.94, 0.38, 1.14, 0.00, -0.16, 0.90),   # This
    (10.09, 0.06, 0.94, 0.00, -0.22, 0.00),
    (10.28, 0.00, 0.86, 0.00, -0.20, 0.00),  # p-
    (10.38, 0.86, 0.74, 0.80, -0.16, 0.32),  # -ro-
    (10.48, 0.00, 0.86, 0.00, -0.18, 0.00),  # -p-
    (10.56, 0.84, 1.06, 0.05, -0.14, 0.88),  # -er-
    (10.66, 0.38, 1.14, 0.00, -0.08, 0.92),  # -ty!
    (10.80, 0.06, 0.92, 0.00, -0.22, 0.00),

    # 11.45-12.24s: "Nahi order!" (final punchline!)
    (11.46, 0.05, 0.92, 0.00, -0.22, 0.00),
    (11.58, 0.96, 1.06, 0.05, -0.18, 0.92),  # Na-
    (11.72, 0.62, 1.14, 0.00, -0.10, 0.95),  # -hi!
    (11.88, 0.16, 0.94, 0.05, -0.22, 0.18),
    (12.06, 1.05, 0.76, 0.82, -0.20, 0.32),  # OR-
    (12.18, 0.68, 1.02, 0.18, -0.20, 0.80),  # -der!
    (12.30, 0.08, 0.94, 0.00, -0.26, 0.00),

    # 12.58-12.90s: final stunned hit!
    (12.56, 0.08, 0.94, 0.00, -0.26, 0.00),
    (12.68, 1.02, 0.88, 0.42, -0.22, 0.68),
    (12.82, 0.76, 0.94, 0.30, -0.20, 0.58),
    (12.98, 0.45, 0.96, 0.18, -0.18, 0.45),
    (13.35, 0.38, 0.96, 0.14, -0.16, 0.40),
]

# Jesus (Left) — serene warm smile, speaks at deep-voice beats (4.55-4.95s, 6.38-7.25s)
JESUS_MOUTH_KF = [
    (0.00, 0.00, 1.00, 0.00, 0.45, 0.00),
    (4.48, 0.00, 1.00, 0.00, 0.45, 0.00),

    # 4.55-4.97s: calm deep "Ah?" / "Mm?"
    (4.60, 0.48, 0.90, 0.35, 0.35, 0.55),
    (4.74, 0.06, 0.96, 0.00, 0.42, 0.00),
    (4.88, 0.32, 0.92, 0.22, 0.40, 0.38),
    (5.02, 0.00, 1.00, 0.00, 0.45, 0.00),

    # 6.36-7.25s: "Yes boss!" (matches order.mp4 LEFT active segment!)
    (6.35, 0.00, 1.00, 0.00, 0.45, 0.00),
    (6.45, 0.80, 1.04, 0.08, 0.55, 0.90),  # "Yes"
    (6.58, 0.12, 1.00, 0.00, 0.50, 0.25),
    (6.74, 0.55, 1.08, 0.00, 0.62, 0.95),  # "-es" warm teeth smile
    (6.88, 0.00, 0.92, 0.00, 0.48, 0.00),  # "B-" closed lip pop
    (7.00, 0.82, 0.78, 0.78, 0.42, 0.35),  # "-o-"
    (7.13, 0.38, 1.08, 0.00, 0.60, 0.90),  # "-ss!"
    (7.28, 0.00, 1.00, 0.00, 0.50, 0.00),
    (13.35, 0.00, 1.00, 0.00, 0.50, 0.00),
]

BOY_EXPR_KF = [
    (0.00, 0.25, 0.0, 0.0),
    (0.35, 0.85, -2.5, -2.0),
    (1.10, 0.50, -1.0, 0.0),
    (1.42, 1.00, -3.5, -3.0),
    (1.90, 0.45, 0.5, 0.5),
    (2.30, 0.90, -3.0, -2.0),
    (3.10, 0.30, 0.0, 1.0),
    (3.92, 0.65, 1.8, -1.5),
    (4.60, 0.80, -2.0, -1.0),
    (5.82, 0.55, 2.2, -2.0),
    (6.45, 0.20, -1.5, 1.5),
    (7.05, 0.70, -2.8, 0.0),
    (7.65, 0.90, 2.5, -3.0),
    (8.18, -0.58, -2.2, 2.5),
    (8.30, -0.32, 1.6, -1.0),
    (8.45, -0.62, -2.2, 2.6),
    (8.60, -0.32, 1.6, -1.0),
    (8.76, -0.68, -2.4, 2.8),
    (9.05, 1.00, -3.5, -3.0),
    (9.65, 0.40, 0.0, 0.0),
    (10.00, -0.25, 2.0, -1.0),
    (10.45, 0.85, -3.0, -2.5),
    (10.85, 0.30, 0.0, 1.0),
    (11.60, 0.95, 2.8, -2.5),
    (12.10, 1.00, -4.0, -3.5),
    (12.68, 1.00, -5.0, -4.0),
    (13.35, 0.85, -4.0, -2.5),
]

JESUS_EXPR_KF = [
    (0.00, 0.00, 0.0, 0.0),
    (0.60, 0.18, 0.8, 1.0),
    (1.45, 0.42, 1.8, -1.0),
    (2.50, 0.12, -0.5, 1.5),
    (3.95, 0.25, 1.2, -0.5),
    (4.62, 0.58, 2.2, -2.0),
    (5.10, 0.15, 0.5, 0.5),
    (5.85, 0.30, 1.5, 0.0),
    (6.48, 0.52, 2.0, -2.2),
    (6.76, 0.35, 1.0, 1.2),
    (7.02, 0.62, 2.4, -2.0),
    (7.35, 0.22, 0.8, 0.5),
    (8.30, 0.18, 0.6, 1.2),
    (9.10, 0.40, 1.8, -1.0),
    (10.45, 0.25, 1.0, 0.5),
    (12.10, 0.48, 2.2, -1.0),
    (12.75, 0.38, 1.8, 0.0),
    (13.35, 0.30, 1.2, 0.5),
]

JESUS_BLINKS = [1.85, 4.30, 6.18, 8.85, 11.15]
BOY_BLINKS = [1.22, 3.35, 5.30, 7.36, 9.75, 11.10]

JESUS_GAZE_KF = [
    (0.00, 0.0, 0.0),
    (2.20, 0.0, 0.0),
    (2.60, -1.0, 2.2),
    (3.30, -1.0, 2.2),
    (3.70, 1.2, -0.5),
    (6.40, 0.5, -0.8),
    (8.40, 0.0, 1.5),
    (9.10, 1.2, 0.0),
    (13.35, 0.5, 0.0),
]

BOY_GAZE_KF = [
    (0.00, 0.0, 0.0),
    (0.55, -2.0, 2.2),
    (1.25, -2.0, 2.2),
    (1.45, -1.4, -1.4),
    (4.20, -1.4, -1.0),
    (4.70, -1.8, 1.8),
    (5.60, -1.0, -1.2),
    (8.20, -2.2, 2.2),
    (9.00, -1.0, -1.0),
    (10.35, -2.0, 1.8),
    (11.45, -1.0, -1.0),
    (13.35, -1.0, -1.0),
]


def _blink_amt(t: float, blink_times, half_dur=0.075) -> float:
    b = 0.0
    for bt in blink_times:
        d = abs(t - bt)
        if d < half_dur:
            u = 1.0 - d / half_dur
            u = u ** (0.78 if t > bt else 1.15)
            b = max(b, _ease(u))
    return b


# ---------------------------------------------------------------------------
# 2. Seamless 9:16 Extension (1080x1920) — zero watermark duplicate!
# ---------------------------------------------------------------------------

def build_9x16_canvas(src_bgr: np.ndarray) -> tuple[np.ndarray, float, int, int]:
    sh, sw = src_bgr.shape[:2]
    scale = TARGET_W / sw
    new_w, new_h = TARGET_W, int(round(sh * scale))  # 1080 x 1620
    resized = cv2.resize(src_bgr, (new_w, new_h), interpolation=cv2.INTER_LANCZOS4)

    pad_total = TARGET_H - new_h  # 300
    pad_top = 180
    pad_bot = pad_total - pad_top  # 120

    canvas = np.zeros((TARGET_H, TARGET_W, 3), dtype=np.uint8)
    canvas[pad_top:pad_top + new_h, :] = resized

    # Top: smooth peach wall extension
    top_strip = resized[:40, :].astype(np.float32)
    top_row = cv2.GaussianBlur(top_strip, (1, 31), 0)[0:1, :, :]
    wall_ext = np.repeat(top_row, pad_top, axis=0)
    y_grad = np.linspace(0.955, 1.0, pad_top, dtype=np.float32)[:, None, None]
    canvas[:pad_top, :] = np.clip(wall_ext * y_grad, 0, 255).astype(np.uint8)
    blend_h = 16
    for i in range(blend_h):
        a = i / blend_h
        canvas[pad_top - blend_h + i] = (
            canvas[pad_top - blend_h + i].astype(np.float32) * (1 - a)
            + resized[0].astype(np.float32) * a
        ).astype(np.uint8)

    # Bottom: clean glossy floor extension WITHOUT mirroring shoe reflections or watermark!
    # Smoothly extend the very bottom edge row with gentle vertical darkening & horizontal sheen
    edge_strip = resized[new_h - 14:new_h - 2, :].astype(np.float32)
    edge_strip = cv2.GaussianBlur(edge_strip, (61, 11), 0)
    # Remove the watermark influence from the right edge of the reference strip
    wm_x0 = int(new_w * 0.72)
    ref_right = np.median(resized[new_h - 210:new_h - 165, wm_x0:new_w].astype(np.float32), axis=0, keepdims=True)
    ref_right = cv2.GaussianBlur(ref_right, (61, 1), 0)
    edge_row = np.mean(edge_strip, axis=0, keepdims=True)
    wx = np.clip(np.arange(new_w - wm_x0, dtype=np.float32) / 140.0, 0.0, 1.0)[None, :, None]
    edge_row[:, wm_x0:] = edge_row[:, wm_x0:] * (1.0 - wx) + ref_right * wx
    edge_row = cv2.GaussianBlur(edge_row, (41, 1), 0)

    bot_ext = np.repeat(edge_row, pad_bot, axis=0)
    y_dark = np.linspace(1.0, 0.92, pad_bot, dtype=np.float32)[:, None, None]
    canvas[pad_top + new_h:, :] = np.clip(bot_ext * y_dark, 0, 255).astype(np.uint8)
    # Seamless feather across the bottom border
    for i in range(18):
        a = i / 18.0
        canvas[pad_top + new_h + i] = (
            resized[-1].astype(np.float32) * (1 - a)
            + canvas[pad_top + new_h + i].astype(np.float32) * a
        ).astype(np.uint8)

    return canvas, scale, 0, pad_top


# ---------------------------------------------------------------------------
# 3. Exact Auto Eye-Socket Masks (0.0px spillover!)
# ---------------------------------------------------------------------------

def build_eye_mask(canvas: np.ndarray, sc: float, ox: int, oy: int,
                   search_box, clip_ellipse) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """
    Combines tight clip_ellipse (cx, cy, rx, ry, angle_deg) in original 1024x1536 coords
    with auto-detected bright sclera + dark iris hull so blinks NEVER touch hair, skin, or brows!
    """
    x1, y1, x2, y2 = [int(round(ox + v * sc)) if i % 2 == 0 else int(round(oy + v * sc))
                      for i, v in enumerate(search_box)]
    cx, cy, rx, ry, ang = clip_ellipse
    cx_s, cy_s, rx_s, ry_s = ox + cx * sc, oy + cy * sc, rx * sc, ry * sc

    sub = canvas[y1:y2, x1:x2]
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    # Bright neutral sclera OR deep dark iris/pupil
    sclera = (hsv[:, :, 1] < 65) & (hsv[:, :, 2] > 165)
    dark = (hsv[:, :, 2] < 80) & (sub[:, :, 2] < 105)
    cand = (sclera | dark).astype(np.uint8) * 255

    # Clip strictly to the safe almond ellipse FIRST (prevents hair bleeding in!)
    yy, xx = np.mgrid[y1:y2, x1:x2].astype(np.float32)
    th = math.radians(ang)
    ct, st = math.cos(th), math.sin(th)
    dx, dy = xx - cx_s, yy - cy_s
    ux = (dx * ct + dy * st) / rx_s
    uy = (-dx * st + dy * ct) / ry_s
    clip_m = (ux * ux + uy * uy <= 1.02).astype(np.uint8) * 255
    cand = cv2.bitwise_and(cand, clip_m)

    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    num, labels, stats, _ = cv2.connectedComponentsWithStats(cand)
    if num > 1:
        best = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
        ys, xs = np.where(labels == best)
        hull = cv2.convexHull(np.stack([xs, ys], axis=1).astype(np.int32))
        mask = np.zeros((y2 - y1, x2 - x1), dtype=np.uint8)
        cv2.fillConvexPoly(mask, hull, 255)
        # Mildly dilate by 1px to cover crisp inner black lash edge seamlessly
        mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)
        # Re-clip safely
        mask = cv2.bitwise_and(mask, clip_m)
    else:
        mask = clip_m

    return mask.astype(np.float32) / 255.0, (x1, y1, x2, y2)


# ---------------------------------------------------------------------------
# 4. Seamless Boy Closed-Mouth Base + Real Original Mouth Extraction
# ---------------------------------------------------------------------------

def build_boy_mouth_assets(canvas: np.ndarray, sc: float, ox: int, oy: int):
    """
    Boy starts with an AMAZING Pixar 3D open mouth!
    We extract:
      1) Tightly masked open-mouth cavity polygon (zero cheek/door bleed!)
      2) Clean closed-mouth base (only inside x=803..845, y=465..487!)
      3) The real original mouth patch so speaking MORPHS his real teeth/tongue/lip!
    """
    def pt(x, y):
        return (int(round(ox + x * sc)), int(round(oy + y * sc)))

    # Tight inner cavity traced directly from debug_b_boxes.png yellow 10px grid!
    cavity_pts = np.array([
        pt(805, 466),
        pt(814, 468),
        pt(828, 472),
        pt(841, 476),
        pt(844, 479),
        pt(842, 484),
        pt(833, 486),
        pt(819, 485),
        pt(808, 480),
        pt(804, 473),
    ], dtype=np.int32)

    mask = np.zeros(canvas.shape[:2], dtype=np.uint8)
    cv2.fillPoly(mask, [cavity_pts], 255)
    k = max(3, int(round(3.5 * sc)))
    mask_dil = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)), iterations=1)

    # Inpaint cavity cleanly using Telea for continuous skin/stubble tones
    inp = cv2.inpaint(canvas, mask_dil, inpaintRadius=max(4, int(round(6 * sc))), flags=cv2.INPAINT_TELEA)

    # Sample warm lower-lip skin color right beneath mouth (812..834, 487..492)
    s_patch = canvas[int(oy + 486 * sc):int(oy + 492 * sc), int(ox + 812 * sc):int(ox + 834 * sc)]
    lip_col = np.median(s_patch.reshape(-1, 3), axis=0).astype(np.float32)

    x1, y1, w, h = cv2.boundingRect(mask_dil)
    m_soft = cv2.GaussianBlur(mask_dil.astype(np.float32) / 255.0, (0, 0), sigmaX=1.6 * sc)

    # Warm vertical lip gradient (subtle shaded upper lip -> natural skin lower lip)
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    up_tint = lip_col * np.array([0.86, 0.89, 1.00], dtype=np.float32)
    lo_tint = lip_col * np.array([0.97, 0.98, 1.02], dtype=np.float32)
    grad = up_tint * (1 - yy) + lo_tint * yy

    closed = canvas.copy()
    inp_roi = inp[y1:y1 + h, x1:x1 + w].astype(np.float32)
    blended = np.clip(inp_roi * 0.74 + grad * 0.26, 0, 255)
    alpha = m_soft[y1:y1 + h, x1:x1 + w, None]
    closed[y1:y1 + h, x1:x1 + w] = np.clip(
        canvas[y1:y1 + h, x1:x1 + w].astype(np.float32) * (1 - alpha) + blended * alpha, 0, 255
    ).astype(np.uint8)

    # Soft natural closed-lip crease matching Pixar shading
    crease_pts = np.array([
        pt(805, 471),
        pt(817, 475),
        pt(831, 479),
        pt(842, 480),
    ], dtype=np.float32)
    t_in = np.linspace(0, 1, len(crease_pts))
    t_out = np.linspace(0, 1, 36)
    cx_p = np.poly1d(np.polyfit(t_in, crease_pts[:, 0], 2))(t_out)
    cy_p = np.poly1d(np.polyfit(t_in, crease_pts[:, 1], 2))(t_out)
    curve = np.stack([cx_p, cy_p], axis=1).astype(np.int32)

    lip_line = (int(lip_col[0] * 0.34), int(lip_col[1] * 0.32), int(lip_col[2] * 0.48))
    cm = np.zeros(canvas.shape[:2], dtype=np.float32)
    cv2.polylines(cm, [curve], False, 1.0, max(2, int(round(2.4 * sc))), cv2.LINE_AA)
    cm_soft = cv2.GaussianBlur(cm, (0, 0), sigmaX=1.2 * sc)
    closed = np.clip(
        closed.astype(np.float32) * (1 - cm_soft[..., None] * 0.60)
        + np.array(lip_line, dtype=np.float32) * (cm_soft[..., None] * 0.60),
        0, 255
    ).astype(np.uint8)
    cv2.polylines(closed, [curve], False, lip_line, max(1, int(round(1.3 * sc))), cv2.LINE_AA)

    return closed, mask_dil, (x1, y1, w, h)


def morph_boy_real_mouth(
    frame: np.ndarray,
    orig_canvas: np.ndarray,
    mouth_mask_u8: np.ndarray,
    mouth_bbox: tuple[int, int, int, int],
    center: tuple[float, float],
    angle_deg: float,
    openness: float,
    width_scale: float,
    roundness: float,
    smile: float,
):
    """
    Morphs the Boy's ACTUAL original Pixar 3D open mouth onto his closed-mouth base!
    - openness=0.0  -> pure seamless closed-mouth base
    - openness=1.0  -> 100% authentic original Pixar open mouth (real teeth, tongue, AO!)
    - roundness>0.5 -> pinches horizontally & deepens oral cavity slightly for real 'O'/'U'
    - smile>0       -> slight upward lift at mouth corners
    """
    if openness < 0.045:
        return

    x1, y1, w, h = mouth_bbox
    pad = int(round(14))
    px1, py1 = max(0, x1 - pad), max(0, y1 - pad)
    px2, py2 = min(frame.shape[1], x1 + w + pad), min(frame.shape[0], y1 + h + pad)
    rw, rh = px2 - px1, py2 - py1

    orig_roi = orig_canvas[py1:py2, px1:px2].astype(np.float32)
    mask_roi = (mouth_mask_u8[py1:py2, px1:px2].astype(np.float32) / 255.0)
    mask_roi = cv2.GaussianBlur(mask_roi, (0, 0), sigmaX=1.35)

    # Local rotated mouth coordinate scaling anchored at the UPPER lip (so mustache never shifts!)
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    lcx = center[0] - px1
    lcy = center[1] - py1
    th = math.radians(angle_deg)
    ct, st = math.cos(th), math.sin(th)
    dx = xx - lcx
    dy = yy - lcy
    u = dx * ct + dy * st
    v = -dx * st + dy * ct  # negative = upper lip, positive = lower lip

    # Scale mouth opening relative to upper anchor v_top = -0.35 * h
    sy = max(0.18, 0.20 + 0.90 * openness)
    sx = max(0.60, width_scale * (1.0 - 0.22 * roundness))

    # Inverse map back to original mouth texture
    u_src = u / sx
    v_anchor = -h * 0.26
    v_src = (v - v_anchor) / sy + v_anchor

    # Rotate back to ROI pixel coords
    map_x = u_src * ct - v_src * st + lcx
    map_y = u_src * st + v_src * ct + lcy

    warped_rgb = cv2.remap(orig_roi, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    warped_mask = cv2.remap(mask_roi, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)

    # On strong round 'O' shapes, gently darken lower-mid cavity for richer roundness contrast
    if roundness > 0.35:
        r_amt = (roundness - 0.35) * 0.45
        dark_spot = np.exp(-((u / (w * 0.30)) ** 2 + ((v - h * 0.05) / (h * 0.36)) ** 2))
        warped_rgb *= (1.0 - r_amt * dark_spot[..., None])

    # Smooth reveal fade-in from 0.045 -> 0.24
    fade = min(1.0, (openness - 0.045) / 0.195)
    a = np.clip(warped_mask * fade, 0.0, 1.0)[..., None]

    # Blend seamlessly onto frame
    dst = frame[py1:py2, px1:px2].astype(np.float32)
    frame[py1:py2, px1:px2] = np.clip(dst * (1 - a) + warped_rgb * a, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# 5. Jesus Mustache-Preserving Pixar 3D Mouth Renderer
# ---------------------------------------------------------------------------

def draw_jesus_mouth(
    frame: np.ndarray,
    orig_canvas: np.ndarray,
    mustache_mask_f: np.ndarray,
    center: tuple[float, float],
    base_rx: float,
    base_ry: float,
    angle_deg: float,
    openness: float,
    width_scale: float,
    roundness: float,
    smile: float,
    teeth_vis: float,
    lip_bgr: tuple[int, int, int],
):
    """
    Renders a crisp, warm 3D Pixar talking mouth strictly UNDERNEATH Jesus's
    preserved real sculpted brown mustache so his mustache NEVER gets overwritten!
    """
    if openness < 0.05:
        return

    cx, cy = center
    ss = 4
    pad = int(round(max(base_rx, base_ry) * 2.8))
    pw = ph = pad * 2
    x1, y1 = int(round(cx - pad)), int(round(cy - pad))
    x2, y2 = x1 + pw, y1 + ph
    if x1 < 0 or y1 < 0 or x2 > frame.shape[1] or y2 > frame.shape[0]:
        return

    rx = base_rx * width_scale * (1.0 - 0.22 * roundness)
    ry = max(1.5, base_ry * (0.14 + 1.12 * openness) * (1.0 + 0.14 * roundness))

    L = pw * ss
    lc = L * 0.5
    W = rx * ss
    H = ry * ss

    u = np.linspace(-1.0, 1.0, 48)
    corner_lift = -smile * base_ry * 0.20 * ss
    upper_x = u * W
    upper_y = -H * 0.22 * (1.0 - u * u) ** 0.70 + corner_lift * (u * u)
    lower_x = u[::-1] * W
    lower_y = H * (0.85 + 0.18 * roundness) * (1.0 - (u[::-1]) ** 2) ** 0.65 + corner_lift * (u[::-1] ** 2)
    y_shift = openness * base_ry * 0.18 * ss

    pts_local = np.stack([
        np.concatenate([upper_x, lower_x]),
        np.concatenate([upper_y, lower_y]) + y_shift,
    ], axis=1)

    th = math.radians(angle_deg)
    ct, st = math.cos(th), math.sin(th)
    poly = np.stack([
        pts_local[:, 0] * ct - pts_local[:, 1] * st + lc,
        pts_local[:, 0] * st + pts_local[:, 1] * ct + lc,
    ], axis=1).astype(np.int32)

    cav_m = np.zeros((L, L), dtype=np.uint8)
    cv2.fillPoly(cav_m, [poly], 255)

    # Interior shading: warm deep burgundy cavity
    yy_l, xx_l = np.mgrid[0:L, 0:L].astype(np.float32)
    dx_l, dy_l = xx_l - lc, yy_l - lc
    ux = (dx_l * ct + dy_l * st) / max(1.0, W)
    uy = (-dx_l * st + dy_l * ct - y_shift) / max(1.0, H)

    depth = np.clip(1.0 - 0.55 * (ux * ux + np.maximum(0.0, uy - 0.10) ** 2), 0.25, 1.0)
    cav_rgb = np.stack([
        16.0 + 16.0 * (1 - depth),
        12.0 + 14.0 * (1 - depth),
        44.0 + 36.0 * (1 - depth),
    ], axis=-1)

    # Warm pink tongue
    if openness > 0.20:
        td = ((ux) / 0.68) ** 2 + ((uy - 0.58) / 0.50) ** 2
        ta = np.clip((1.0 - td) * 4.5, 0.0, 1.0) * np.clip((openness - 0.18) / 0.30, 0.0, 1.0)
        hi = np.clip(1.0 - ((ux + 0.05) ** 2 * 1.4 + (uy - 0.42) ** 2 * 2.2), 0.0, 1.0)
        t_rgb = np.stack([72.0 + 28.0 * hi, 68.0 + 34.0 * hi, 178.0 + 44.0 * hi], axis=-1)
        cav_rgb = cav_rgb * (1 - ta[..., None]) + t_rgb * ta[..., None]

    # Soft warm ivory upper teeth (tuck away smoothly on round 'O' shapes!)
    round_suppress = np.clip(1.0 - max(0.0, roundness - 0.35) / 0.32, 0.0, 1.0)
    t_vis = teeth_vis * round_suppress * np.clip((openness - 0.12) / 0.22, 0.0, 1.0)
    if t_vis > 0.05:
        t_top = -0.45
        t_bot = 0.02 + 0.22 * (1.0 - roundness)
        tw = 0.82 if roundness < 0.45 else 0.58
        in_x = np.clip((tw - np.abs(ux)) * 6.5, 0.0, 1.0)
        bot_c = t_bot - 0.08 * (ux * ux)
        in_y = np.clip((uy - t_top) * 9.0, 0.0, 1.0) * np.clip((bot_c - uy) * 14.0, 0.0, 1.0)
        sh = (1.0 - 0.18 * (ux * ux)) * np.clip(0.84 + 0.18 * (uy - t_top) / max(0.05, t_bot - t_top), 0.78, 1.0)
        teeth_rgb = np.stack([220.0 * sh, 228.0 * sh, 238.0 * sh], axis=-1)
        a_t = (in_x * in_y * min(1.0, t_vis * 1.15))[..., None]
        cav_rgb = cav_rgb * (1 - a_t) + teeth_rgb * a_t

    # Upper lip inner AO shadow
    ao = np.clip(1.0 - (uy + 0.20) / 0.20, 0.0, 1.0) * np.clip((uy + 0.55) * 6.0, 0.0, 1.0)
    cav_rgb *= (1.0 - 0.35 * ao[..., None])

    cav_small = cv2.resize(np.clip(cav_rgb, 0, 255).astype(np.uint8), (pw, ph), interpolation=cv2.INTER_AREA)
    m_small = cv2.resize(cav_m.astype(np.float32) / 255.0, (pw, ph), interpolation=cv2.INTER_AREA)
    m_soft = cv2.GaussianBlur(m_small, (0, 0), sigmaX=0.65)

    # Subtract mustache mask so Jesus's REAL sculpted mustache ALWAYS sits cleanly on TOP!
    mus_roi = mustache_mask_f[y1:y2, x1:x2]
    m_final = np.clip(m_soft * (1.0 - mus_roi), 0.0, 1.0)

    # Smooth soft outer lower-lip tint rim
    rim_out = cv2.dilate(cav_m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(2.4 * ss), int(2.4 * ss))))
    rim_small = cv2.resize(np.clip((rim_out.astype(np.float32) - cav_m.astype(np.float32)) / 255.0, 0.0, 1.0),
                           (pw, ph), interpolation=cv2.INTER_AREA)
    rim_small = cv2.GaussianBlur(rim_small, (0, 0), sigmaX=0.9) * (1.0 - mus_roi)

    roi = frame[y1:y2, x1:x2].astype(np.float32)
    lip_col = np.array([lip_bgr[0] * 0.78, lip_bgr[1] * 0.74, lip_bgr[2] * 0.90], dtype=np.float32)
    ra = np.clip(rim_small * 0.45, 0.0, 0.55)[..., None]
    roi = roi * (1 - ra) + lip_col * ra
    ca = m_final[..., None]
    roi = roi * (1 - ca) + cav_small.astype(np.float32) * ca
    frame[y1:y2, x1:x2] = np.clip(roi, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# 6. Pixel-Exact Masked Eyelid Blink & Pupil Gaze
# ---------------------------------------------------------------------------

def draw_masked_eyelid_blink(
    frame: np.ndarray,
    eye_mask_f: np.ndarray,
    bbox: tuple[int, int, int, int],
    angle_deg: float,
    blink_amt: float,
    skin_bgr: tuple[int, int, int],
    shadow_bgr: tuple[int, int, int],
    lash_bgr: tuple[int, int, int],
):
    """
    Pixel-exact Pixar eyelid blink strictly clipped to the real auto-extracted eye mask!
    ZERO spillover onto nose, brows, hair, or cheeks!
    """
    if blink_amt < 0.02:
        return
    x1, y1, x2, y2 = bbox
    h, w = y2 - y1, x2 - x1
    ys, xs = np.where(eye_mask_f > 0.3)
    if len(xs) == 0:
        return
    ex1, ex2 = xs.min(), xs.max()
    ey1, ey2 = ys.min(), ys.max()
    ecx = (ex1 + ex2) * 0.5
    ecy = (ey1 + ey2) * 0.5
    erx = max(1.0, (ex2 - ex1) * 0.5)
    ery = max(1.0, (ey2 - ey1) * 0.5)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    th = math.radians(angle_deg)
    ct, st = math.cos(th), math.sin(th)
    dx = xx - ecx
    dy = yy - ecy
    ux = (dx * ct + dy * st) / erx
    uy = (-dx * st + dy * ct) / ery

    # Upper lid sweeps cleanly from top (-1.05) down to +0.62; lower lid rises gently to +0.58
    upper_edge = -1.05 + blink_amt * 1.66 - 0.14 * (ux * ux)
    lower_edge = 1.05 - blink_amt * 0.44 + 0.10 * (ux * ux)

    upper_lid = np.clip((upper_edge - uy) * 9.0, 0.0, 1.0) * eye_mask_f
    lower_lid = np.clip((uy - lower_edge) * 9.0, 0.0, 1.0) * eye_mask_f
    lid_m = np.clip(upper_lid + lower_lid, 0.0, 1.0)

    skin = np.array(skin_bgr, dtype=np.float32)
    shd = np.array(shadow_bgr, dtype=np.float32)
    hi = np.exp(-((ux) ** 2 * 1.6 + (uy + 0.18) ** 2 * 2.8))
    shade = np.clip((uy + 1.0) / 1.9, 0.0, 1.0)
    lid_rgb = skin * (0.86 + 0.16 * hi[..., None]) + shd * (0.14 * (1 - shade[..., None]))

    # Natural crisp curved dark lash line along the closing upper eyelid edge
    lash_dist = np.abs(uy - upper_edge)
    lash_band = np.exp(-(lash_dist / 0.115) ** 2) * eye_mask_f * np.clip(blink_amt * 2.4, 0.0, 1.0)
    lash_col = np.array(lash_bgr, dtype=np.float32)

    roi = frame[y1:y2, x1:x2].astype(np.float32)
    roi = roi * (1 - lid_m[..., None]) + lid_rgb * lid_m[..., None]
    roi = roi * (1 - lash_band[..., None] * 0.88) + lash_col * (lash_band[..., None] * 0.88)
    frame[y1:y2, x1:x2] = np.clip(roi, 0, 255).astype(np.uint8)


def apply_masked_pupil_gaze(
    frame: np.ndarray,
    eye_mask_f: np.ndarray,
    bbox: tuple[int, int, int, int],
    dx: float,
    dy: float,
):
    if abs(dx) < 0.15 and abs(dy) < 0.15:
        return
    x1, y1, x2, y2 = bbox
    roi = frame[y1:y2, x1:x2]
    h, w = roi.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # Only shift strictly inside the eroded inner eye aperture!
    inner = cv2.erode((eye_mask_f > 0.5).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1).astype(np.float32)
    inner = cv2.GaussianBlur(inner, (0, 0), sigmaX=1.8)
    map_x = xx - dx * inner
    map_y = yy - dy * inner
    frame[y1:y2, x1:x2] = cv2.remap(roi, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


# ---------------------------------------------------------------------------
# 7. Smooth Local Mesh Warps (Brows, Jaw/Beard Drop, Subtle Head Tilt/Nod)
# ---------------------------------------------------------------------------

def apply_gaussian_warp(frame, roi_box, entries):
    x1, y1, x2, y2 = [max(0, v) if i < 2 else min(frame.shape[1 - (i % 2)], v) for i, v in enumerate(roi_box)]
    h, w = y2 - y1, x2 - x1
    if h <= 2 or w <= 2:
        return
    yy, xx = np.mgrid[y1:y2, x1:x2].astype(np.float32)
    dx = np.zeros((h, w), dtype=np.float32)
    dy = np.zeros((h, w), dtype=np.float32)
    for cx, cy, dxi, dyi, rx, ry in entries:
        if abs(dxi) < 0.05 and abs(dyi) < 0.05:
            continue
        g = np.exp(-0.5 * (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2))
        dx += dxi * g
        dy += dyi * g
    frame[y1:y2, x1:x2] = cv2.remap(
        frame[y1:y2, x1:x2], xx - x1 - dx, yy - y1 - dy,
        interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )


def apply_head_motion(frame, pivot, mask_box, angle_deg, dx, dy, soft_sigma=26.0):
    if abs(angle_deg) < 0.03 and abs(dx) < 0.05 and abs(dy) < 0.05:
        return
    x1, y1, x2, y2 = mask_box
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(frame.shape[1], x2), min(frame.shape[0], y2)
    roi = frame[y1:y2, x1:x2]
    h, w = roi.shape[:2]
    M = cv2.getRotationMatrix2D((pivot[0] - x1, pivot[1] - y1), angle_deg, 1.0)
    M[0, 2] += dx
    M[1, 2] += dy
    warped = cv2.warpAffine(roi, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = ((xx - w * 0.5) / (w * 0.40)) ** 2 + ((yy - h * 0.44) / (h * 0.42)) ** 2
    alpha = np.clip(1.0 - np.maximum(0.0, d - 0.35) / 0.65, 0.0, 1.0)
    bot_taper = np.clip((h - yy) / (h * 0.25), 0.0, 1.0)
    alpha = cv2.GaussianBlur((alpha * bot_taper) ** 1.4, (0, 0), sigmaX=soft_sigma * 0.35)
    frame[y1:y2, x1:x2] = np.clip(
        roi.astype(np.float32) * (1 - alpha[..., None]) + warped.astype(np.float32) * alpha[..., None], 0, 255
    ).astype(np.uint8)


# ---------------------------------------------------------------------------
# 8. Main Rig Class
# ---------------------------------------------------------------------------

class NoOrderAnimator:
    def __init__(self):
        src = cv2.imread(str(SRC_IMAGE))
        if src is None:
            raise FileNotFoundError(f"Could not read {SRC_IMAGE}")
        self.base_canvas, self.sc, self.ox, self.oy = build_9x16_canvas(src)
        self.boy_closed_canvas, self.boy_mouth_mask_u8, self.boy_mouth_bbox = build_boy_mouth_assets(
            self.base_canvas, self.sc, self.ox, self.oy
        )

        # Build auto pixel-exact 4-eye masks (clipped tightly so ZERO hair leaks in!)
        self.j_le_mask, self.j_le_box = build_eye_mask(
            self.base_canvas, self.sc, self.ox, self.oy,
            search_box=(200, 344, 255, 388), clip_ellipse=(228.0, 366.0, 21.5, 17.5, -14.0)
        )
        self.j_re_mask, self.j_re_box = build_eye_mask(
            self.base_canvas, self.sc, self.ox, self.oy,
            search_box=(273, 330, 304, 372), clip_ellipse=(288.0, 351.0, 10.5, 15.8, -8.0)
        )
        self.b_le_mask, self.b_le_box = build_eye_mask(
            self.base_canvas, self.sc, self.ox, self.oy,
            search_box=(794, 388, 832, 434), clip_ellipse=(812.0, 412.0, 13.5, 17.2, 8.0)
        )
        self.b_re_mask, self.b_re_box = build_eye_mask(
            self.base_canvas, self.sc, self.ox, self.oy,
            search_box=(850, 405, 898, 448), clip_ellipse=(875.0, 427.5, 19.5, 16.8, 12.0)
        )

        # Build Jesus's REAL sculpted brown mustache protection mask!
        # Located strictly above his mouth slit (x=242..298, y=402..422)
        h, w = self.base_canvas.shape[:2]
        self.j_mustache_mask = np.zeros((h, w), dtype=np.float32)
        mx1, my1 = int(round(self.ox + 240 * self.sc)), int(round(self.oy + 402 * self.sc))
        mx2, my2 = int(round(self.ox + 298 * self.sc)), int(round(self.oy + 425 * self.sc))
        sub = self.base_canvas[my1:my2, mx1:mx2]
        hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
        # Mustache is dark warm brown (V < 120) above the lower lip curve
        yy_m, xx_m = np.mgrid[my1:my2, mx1:mx2].astype(np.float32)
        # Diagonal line separating bottom edge of mustache from upper teeth/opening
        ox_orig = (xx_m - self.ox) / self.sc
        oy_orig = (yy_m - self.oy) / self.sc
        mus_line = 420.5 - (ox_orig - 252.0) * 0.22
        is_mus = (hsv[:, :, 2] < 128) & (oy_orig < mus_line)
        mus_u8 = is_mus.astype(np.uint8) * 255
        self.j_mustache_mask[my1:my2, mx1:mx2] = cv2.GaussianBlur(mus_u8.astype(np.float32) / 255.0, (0, 0), sigmaX=0.9)

        # Sample exact local Pixar skin & lash tones
        def sample(x, y, r=5):
            cx, cy = int(round(self.ox + x * self.sc)), int(round(self.oy + y * self.sc))
            patch = self.base_canvas[cy - r:cy + r + 1, cx - r:cx + r + 1]
            return tuple(int(v) for v in np.median(patch.reshape(-1, 3), axis=0))

        self.j_skin = sample(242, 390, 6)
        self.j_shadow = sample(205, 392, 5)
        self.j_lip = (108, 128, 198)
        self.j_lash = (22, 24, 38)

        self.b_skin = sample(842, 462, 6)
        self.b_shadow = sample(796, 444, 4)
        self.b_lash = (20, 20, 28)

    def p(self, x: float, y: float) -> tuple[float, float]:
        return (self.ox + x * self.sc, self.oy + y * self.sc)

    def s(self, v: float) -> float:
        return v * self.sc

    def render_frame(self, t: float, override=None) -> np.ndarray:
        frame = self.boy_closed_canvas.copy()

        b_open, b_w, b_rnd, b_sml, b_tth = _eval_kf(BOY_MOUTH_KF, t, (0, 1, 0, 0, 0))
        j_open, j_w, j_rnd, j_sml, j_tth = _eval_kf(JESUS_MOUTH_KF, t, (0, 1, 0, 0, 0))
        b_brow, b_tilt, b_dy = _eval_kf(BOY_EXPR_KF, t, (0, 0, 0))
        j_brow, j_tilt, j_dy = _eval_kf(JESUS_EXPR_KF, t, (0, 0, 0))
        b_blink = _blink_amt(t, BOY_BLINKS)
        j_blink = _blink_amt(t, JESUS_BLINKS)
        j_gx, j_gy = _eval_kf(JESUS_GAZE_KF, t, (0, 0))
        b_gx, b_gy = _eval_kf(BOY_GAZE_KF, t, (0, 0))

        if override:
            b_open, b_w, b_rnd, b_sml, b_tth = override.get("boy_mouth", (b_open, b_w, b_rnd, b_sml, b_tth))
            j_open, j_w, j_rnd, j_sml, j_tth = override.get("jesus_mouth", (j_open, j_w, j_rnd, j_sml, j_tth))
            b_brow = override.get("boy_brow", b_brow)
            j_brow = override.get("jesus_brow", j_brow)
            b_blink = override.get("boy_blink", b_blink)
            j_blink = override.get("jesus_blink", j_blink)

        j_breath = math.sin(t * 2.1) * 1.4
        b_breath = math.sin(t * 2.4 + 0.9) * 1.6

        # 1) Subtle pupil gaze shifts strictly inside auto eye masks
        apply_masked_pupil_gaze(frame, self.j_le_mask, self.j_le_box, self.s(j_gx), self.s(j_gy))
        apply_masked_pupil_gaze(frame, self.j_re_mask, self.j_re_box, self.s(j_gx * 0.7), self.s(j_gy))
        apply_masked_pupil_gaze(frame, self.b_le_mask, self.b_le_box, self.s(b_gx * 0.7), self.s(b_gy))
        apply_masked_pupil_gaze(frame, self.b_re_mask, self.b_re_box, self.s(b_gx), self.s(b_gy))

        # 2) Eyebrow expression + lower jaw/beard mesh warps
        j_jaw = self.s(j_open * 6.0)
        apply_gaussian_warp(
            frame,
            (int(self.p(165, 275)[0]), int(self.p(165, 275)[1]), int(self.p(335, 488)[0]), int(self.p(335, 488)[1])),
            [
                (*self.p(220, 326), self.s(j_brow * -1.2), self.s(j_brow * -6.5), self.s(28), self.s(15)),
                (*self.p(284, 308), self.s(j_brow * 0.8), self.s(j_brow * -5.8), self.s(20), self.s(13)),
                (*self.p(272, 444), self.s(j_open * 0.8), j_jaw, self.s(28), self.s(20)),
                (*self.p(246, 446), 0.0, j_jaw * 0.55, self.s(22), self.s(20)),
            ],
        )

        b_jaw = self.s(b_open * 6.5)
        apply_gaussian_warp(
            frame,
            (int(self.p(752, 355)[0]), int(self.p(752, 355)[1]), int(self.p(916, 536)[0]), int(self.p(916, 536)[1])),
            [
                (*self.p(804, 384), self.s(b_brow * 1.0), self.s(b_brow * -6.2), self.s(20), self.s(14)),
                (*self.p(864, 398), self.s(b_brow * -1.4), self.s(b_brow * -7.2), self.s(28), self.s(16)),
                (*self.p(824, 500), 0.0, b_jaw, self.s(26), self.s(18)),
                (*self.p(846, 498), 0.0, b_jaw * 0.65, self.s(22), self.s(16)),
            ],
        )

        # 3) Mouth animation
        # Jesus: original serene smile when closed, mustache-preserved 3D Pixar mouth when speaking!
        if j_open >= 0.05:
            draw_jesus_mouth(
                frame,
                self.base_canvas,
                self.j_mustache_mask,
                center=self.p(270, 423),
                base_rx=self.s(18.5),
                base_ry=self.s(10.5),
                angle_deg=-13.0,
                openness=j_open,
                width_scale=j_w,
                roundness=j_rnd,
                smile=j_sml,
                teeth_vis=j_tth,
                lip_bgr=self.j_lip,
            )

        # Boy: morphs his ACTUAL original Pixar 3D mouth onto seamless closed base!
        morph_boy_real_mouth(
            frame,
            self.base_canvas,
            self.boy_mouth_mask_u8,
            self.boy_mouth_bbox,
            center=self.p(824, 476),
            angle_deg=11.0,
            openness=b_open,
            width_scale=b_w,
            roundness=b_rnd,
            smile=b_sml,
        )

        # 4) Pixel-exact masked eyelid blinks (ZERO spillover!)
        draw_masked_eyelid_blink(frame, self.j_le_mask, self.j_le_box, -12.0, j_blink, self.j_skin, self.j_shadow, self.j_lash)
        draw_masked_eyelid_blink(frame, self.j_re_mask, self.j_re_box, -8.0, j_blink, self.j_skin, self.j_shadow, self.j_lash)
        draw_masked_eyelid_blink(frame, self.b_le_mask, self.b_le_box, 8.0, b_blink, self.b_skin, self.b_shadow, self.b_lash)
        draw_masked_eyelid_blink(frame, self.b_re_mask, self.b_re_box, 12.0, b_blink, self.b_skin, self.b_shadow, self.b_lash)

        # 5) Subtle head tilt / nod / breathing (door & walls 100% locked!)
        apply_head_motion(
            frame,
            pivot=self.p(235, 475),
            mask_box=(int(self.p(20, 175)[0]), int(self.p(20, 175)[1]), int(self.p(395, 535)[0]), int(self.p(395, 535)[1])),
            angle_deg=j_tilt,
            dx=self.s(j_tilt * 0.4),
            dy=self.s(j_dy + j_breath),
            soft_sigma=26.0,
        )
        apply_head_motion(
            frame,
            pivot=self.p(855, 520),
            mask_box=(int(self.p(730, 240)[0]), int(self.p(730, 240)[1]), int(self.p(1022, 570)[0]), int(self.p(1022, 570)[1])),
            angle_deg=b_tilt * 0.72,
            dx=self.s(b_tilt * -0.3),
            dy=self.s(b_dy + b_breath),
            soft_sigma=20.0,
        )

        # 6) Subtle breathing & punchline zoom
        zoom = 1.0 + 0.008 * math.sin(t * 0.55)
        if t > 11.4:
            zoom += 0.030 * _ease((t - 11.4) / 1.3)
        if zoom > 1.001:
            M = cv2.getRotationMatrix2D((TARGET_W * 0.5, TARGET_H * 0.40), 0.0, zoom)
            frame = cv2.warpAffine(frame, M, (TARGET_W, TARGET_H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT101)

        return frame


# ---------------------------------------------------------------------------
# 9. CLI: --test-rig & Full Render
# ---------------------------------------------------------------------------

def save_rig_test_sheet(anim: NoOrderAnimator):
    TEST_DIR.mkdir(parents=True, exist_ok=True)
    tests = [
        ("closed", dict(boy_mouth=(0.0, 0.94, 0.0, -0.15, 0.0), jesus_mouth=(0.0, 1.0, 0.0, 0.45, 0.0), boy_brow=0.0, jesus_brow=0.0, boy_blink=0.0, jesus_blink=0.0)),
        ("open_aa", dict(boy_mouth=(0.95, 1.04, 0.05, -0.10, 0.90), jesus_mouth=(0.80, 1.04, 0.08, 0.55, 0.90), boy_brow=0.9, jesus_brow=0.5, boy_blink=0.0, jesus_blink=0.0)),
        ("round_o", dict(boy_mouth=(0.90, 0.72, 0.85, -0.15, 0.28), jesus_mouth=(0.80, 0.78, 0.78, 0.42, 0.35), boy_brow=0.6, jesus_brow=0.35, boy_blink=0.0, jesus_blink=0.0)),
        ("teeth_e", dict(boy_mouth=(0.55, 1.14, 0.00, -0.05, 0.95), jesus_mouth=(0.52, 1.08, 0.00, 0.62, 0.95), boy_brow=-0.5, jesus_brow=0.25, boy_blink=0.0, jesus_blink=0.0)),
        ("blink_50", dict(boy_mouth=(0.30, 0.94, 0.10, -0.18, 0.30), jesus_mouth=(0.0, 1.0, 0.0, 0.45, 0.0), boy_brow=0.2, jesus_brow=0.1, boy_blink=0.55, jesus_blink=0.55)),
        ("blink_98", dict(boy_mouth=(0.20, 0.94, 0.05, -0.18, 0.20), jesus_mouth=(0.0, 1.0, 0.0, 0.45, 0.0), boy_brow=0.2, jesus_brow=0.1, boy_blink=0.98, jesus_blink=0.98)),
    ]

    rows = []
    for label, ov in tests:
        fr = anim.render_frame(0.5, override=ov)
        jx1, jy1 = int(anim.p(150, 275)[0]), int(anim.p(150, 275)[1])
        jx2, jy2 = int(anim.p(345, 480)[0]), int(anim.p(345, 480)[1])
        bx1, by1 = int(anim.p(735, 335)[0]), int(anim.p(735, 335)[1])
        bx2, by2 = int(anim.p(930, 540)[0]), int(anim.p(930, 540)[1])
        jc = cv2.resize(fr[jy1:jy2, jx1:jx2], (340, 340), interpolation=cv2.INTER_LINEAR)
        bc = cv2.resize(fr[by1:by2, bx1:bx2], (340, 340), interpolation=cv2.INTER_LINEAR)
        pair = np.hstack([jc, np.full((340, 6, 3), 255, np.uint8), bc])
        cv2.putText(pair, label.upper(), (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)
        rows.append(pair)

    sheet = np.vstack(rows)
    out_path = TEST_DIR / "rig_test_v2.jpg"
    cv2.imwrite(str(out_path), sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    cv2.imwrite(str(TEST_DIR / "full_frame_v2.jpg"), anim.render_frame(6.48), [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    print(f"Saved {out_path}")


def render_full_video(anim: NoOrderAnimator, out_mp4: Path):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(REF_VIDEO)],
        capture_output=True, text=True, check=True
    )
    duration = float(probe.stdout.strip())
    n_frames = int(round(duration * FPS))
    print(f"Rendering {n_frames} frames ({duration:.2f}s @ {FPS}fps) -> {out_mp4}")

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{TARGET_W}x{TARGET_H}", "-r", str(FPS),
        "-i", "-",
        "-i", str(REF_VIDEO),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
        "-profile:v", "high", "-level", "4.1",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-movflags", "+faststart",
        "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    for i in range(n_frames):
        t = i / FPS
        fr = anim.render_frame(t)
        proc.stdin.write(fr.tobytes())
        if (i + 1) % 60 == 0 or i == n_frames - 1:
            print(f"  Frame {i+1}/{n_frames} ({t:.2f}s)")
    proc.stdin.close()
    stderr = proc.stderr.read().decode("utf-8", errors="ignore")
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg failed (rc={rc}):\n{stderr[-2000:]}")
    print(f"SUCCESS: {out_mp4} ({out_mp4.stat().st_size / (1024*1024):.2f} MB)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-rig", action="store_true")
    parser.add_argument("--output", type=str, default=str(OUT_DIR / "Vaddakucouple_NoOrder_LipSync.mp4"))
    args = parser.parse_args()

    anim = NoOrderAnimator()
    if args.test_rig:
        save_rig_test_sheet(anim)
    else:
        render_full_video(anim, Path(args.output))


if __name__ == "__main__":
    main()
