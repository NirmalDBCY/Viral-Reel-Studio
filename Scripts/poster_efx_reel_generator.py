#!/usr/bin/env python3
"""Full-screen 9:16 3D Depth-Parallax, Puppet Animation, Moving Objects, EFX & SFX Reel generator."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

import cv2
import librosa
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import soundfile as sf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.analyzers.media_inspector import inspect_media  # noqa: E402
from Scripts.audio_mastering import build_mastering_chain  # noqa: E402
from Scripts.beat_analyzer import _load_mono_audio  # noqa: E402
from Scripts.config.paths import CACHE_DIR, EXPORT_DIR  # noqa: E402
from Scripts.final_renderer import verify_final_export  # noqa: E402
from Scripts.poster_depth_segmenter import build_testimage_depth_layers  # noqa: E402

FONT_HERO_CONDENSED = "/usr/share/fonts/opentype/urw-base35/NimbusSansNarrow-Bold.otf"
FONT_SUB_CONDENSED = "/usr/share/fonts/truetype/liberation/LiberationSansNarrow-Regular.ttf"
FONT_BRAND_BOLD = "/usr/share/fonts/truetype/lato/Lato-Bold.ttf"
FONT_BRAND_LIGHT = "/usr/share/fonts/truetype/lato/Lato-Light.ttf"


@dataclass(frozen=True)
class LyricCue:
    """Timed 3D kinetic lyric cue with hero text and optional echo sub-line."""

    hero: str
    sub: str
    start_sec: float
    end_sec: float


def _synthesize_sfx_wav(
    dest_wav: Path,
    duration_sec: float,
    whip_times: list[float],
    impact_times: list[float],
    sr: int = 48000,
) -> Path:
    """Synthesize whip-pan air whooshes and sub-bass cinematic beat impacts as stereo WAV."""
    n_samples = max(1, int(round(duration_sec * sr)))
    audio = np.zeros(n_samples, dtype=np.float32)
    rng = np.random.default_rng(42)

    for wt in whip_times:
        w_dur = 0.44
        start = max(0, int(round((wt - 0.19) * sr)))
        length = min(int(round(w_dur * sr)), n_samples - start)
        if length <= 16:
            continue
        t_local = np.linspace(0.0, 1.0, length, dtype=np.float32)
        env = np.maximum(0.0, np.sin(np.pi * t_local)) ** 1.6
        noise = rng.normal(0.0, 1.0, length).astype(np.float32)
        kernel = np.ones(18, dtype=np.float32) / 18.0
        smooth_n = np.convolve(noise, kernel, mode="same")
        sweep_tone = 0.25 * np.sin(
            2.0 * np.pi * (120.0 + 380.0 * np.sin(np.pi * t_local)) * t_local * w_dur
        )
        audio[start : start + length] += 0.24 * env * (smooth_n + sweep_tone)

    for it in impact_times:
        i_dur = 0.36
        start = max(0, int(round(it * sr)))
        length = min(int(round(i_dur * sr)), n_samples - start)
        if length <= 16:
            continue
        tau = np.arange(length, dtype=np.float32) / float(sr)
        env = np.exp(-tau * 9.5)
        freq = 92.0 * np.exp(-tau * 4.0) + 38.0
        phase = 2.0 * np.pi * np.cumsum(freq) / float(sr)
        audio[start : start + length] += 0.34 * env * np.sin(phase)

    audio = np.nan_to_num(np.clip(audio, -0.95, 0.95), nan=0.0)
    sf.write(str(dest_wav), np.stack([audio, audio], axis=-1), sr)
    return dest_wav


def _extract_energy_curve(audio_source: Path, fps: float, duration_sec: float) -> np.ndarray:
    total_frames = max(1, int(round(duration_sec * fps)))
    try:
        y, sr = _load_mono_audio(audio_source, target_sr=22050)
        hop = max(256, int(round(sr / fps)))
        rms = librosa.feature.rms(y=y, hop_length=hop)[0]
        if len(rms) == 0:
            return np.full(total_frames, 0.4, dtype=np.float32)
        p95 = float(np.percentile(rms, 95)) or 1.0
        norm = np.clip(rms / p95, 0.1, 1.0)
        return np.interp(np.linspace(0.0, 1.0, total_frames), np.linspace(0.0, 1.0, len(norm)), norm).astype(
            np.float32
        )
    except Exception:
        return np.full(total_frames, 0.4, dtype=np.float32)


def _compute_camera_pose(
    t: float,
    total_dur: float,
    beat_energy: float,
    whip_times: list[float],
    impact_times: list[float],
) -> tuple[float, float, float, float, float, float, float]:
    """3-act cinematic camera matching annakiliye.mp4 (wide -> whip-pan closeup -> wide -> bokeh outro)."""
    if t < 8.05:
        p = t / 8.05
        zoom = 1.04 + 0.10 * p
        pan_x = 16.0 * math.sin(t * 0.52)
        pan_y = -18.0 * p
    elif t < 14.80:
        # Act 2 close-up framing focusing on subject & occluded 3D lyrics
        p = (t - 8.05) / (14.80 - 8.05)
        zoom = 1.28 + 0.08 * math.sin(p * math.pi)
        pan_x = -38.0 + 26.0 * math.sin(p * math.pi)
        pan_y = 65.0 - 25.0 * p
    else:
        # Act 3 pull-back wide shot -> gentle outro settle
        p = (t - 14.80) / max(0.1, total_dur - 14.80)
        zoom = 1.08 - 0.04 * min(1.0, p)
        pan_x = 14.0 * math.sin(t * 0.4) * (1.0 - min(1.0, p))
        pan_y = 0.0

    for it in impact_times:
        dt = t - it
        if 0.0 <= dt <= 0.35:
            zoom += 0.05 * math.exp(-dt * 11.0)
            pan_y += 7.0 * math.sin(dt * 42.0) * math.exp(-dt * 9.0)

    outro_fade = min(1.0, max(0.0, (t - 18.5) / 2.0))
    yaw = (1.0 - outro_fade * 0.6) * (6.8 * math.sin(t * 0.55))
    pitch = (1.0 - outro_fade * 0.6) * (4.0 * math.cos(t * 0.42))
    roll = (1.0 - outro_fade * 0.6) * (1.5 * math.sin(t * 0.34))

    whip_blur = 0.0
    for wt in whip_times:
        dt = abs(t - wt)
        if dt < 0.25:
            whip_blur = max(whip_blur, 1.0 - (dt / 0.25))
            pan_x += (1.0 if t < wt else -1.0) * 165.0 * (1.0 - dt / 0.25)
            yaw += (1.0 if t < wt else -1.0) * 12.0 * (1.0 - dt / 0.25)

    zoom += 0.015 * beat_energy
    return yaw, pitch, roll, zoom, pan_x, pan_y, whip_blur


def _build_3d_homography(
    src_w: int,
    src_h: int,
    canvas_w: int,
    canvas_h: int,
    yaw_deg: float,
    pitch_deg: float,
    roll_deg: float,
    zoom: float,
    pan_x: float,
    pan_y: float,
    center_y_offset: float = 0.0,
) -> np.ndarray:
    yaw, pitch, roll = math.radians(yaw_deg), math.radians(pitch_deg), math.radians(roll_deg)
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

    focal = 1550.0
    cam_z = focal / max(0.45, zoom)
    hw, hh = src_w / 2.0, src_h / 2.0
    corners_3d = np.array(
        [[-hw, -hh, 0.0], [hw, -hh, 0.0], [hw, hh, 0.0], [-hw, hh, 0.0]],
        dtype=np.float64,
    )
    rotated = (rot @ corners_3d.T).T

    dst_pts = np.zeros((4, 2), dtype=np.float32)
    out_cx = canvas_w / 2.0 + pan_x
    out_cy = canvas_h / 2.0 + center_y_offset + pan_y
    for i in range(4):
        x3, y3, z3 = rotated[i]
        denom = max(200.0, cam_z + z3)
        dst_pts[i, 0] = float(out_cx + (x3 * focal) / denom)
        dst_pts[i, 1] = float(out_cy + (y3 * focal) / denom)

    src_pts = np.float32([[0, 0], [src_w, 0], [src_w, src_h], [0, src_h]])
    return cv2.getPerspectiveTransform(src_pts, dst_pts)


def _alpha_composite_roi(dst_bgr: np.ndarray, warped_bgra: np.ndarray) -> None:
    """In-place fast uint16 bounding-box alpha composite."""
    a = warped_bgra[:, :, 3]
    ys, xs = np.nonzero(a)
    if len(ys) == 0:
        return
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    a16 = a[y0:y1, x0:x1].astype(np.uint16)[:, :, None]
    inv_a = 255 - a16
    fg = warped_bgra[y0:y1, x0:x1, :3].astype(np.uint16)
    bg = dst_bgr[y0:y1, x0:x1].astype(np.uint16)
    dst_bgr[y0:y1, x0:x1] = ((fg * a16 + bg * inv_a) // 255).astype(np.uint8)


def _apply_puppet_mesh(
    char_bgra: np.ndarray,
    base_xx: np.ndarray,
    base_yy: np.ndarray,
    head_mask: np.ndarray,
    torso_mask: np.ndarray,
    pack_mask: np.ndarray,
    t: float,
    beat_energy: float,
) -> np.ndarray:
    """Animate character cutout via smooth skeletal mesh displacement (head nod, breathing, sway)."""
    h, w = char_bgra.shape[:2]
    # 1. Breathing expansion + shoulder sway
    breath = math.sin(t * 2.1) * (1.0 + 0.25 * beat_energy)
    sway_x = 4.5 * math.sin(t * 1.15)
    head_nod_y = 4.2 * math.sin(t * 1.65 + 0.4)
    head_turn_x = 5.5 * math.sin(t * 0.95)
    pack_lag_x = 3.5 * math.sin(t * 1.15 - 0.55)

    # Head tilt around neck pivot (x=0.52*w, y=0.31*h)
    angle_rad = math.radians(1.9 * math.sin(t * 1.1))
    px, py = w * 0.52, h * 0.31
    dx_p = base_xx - px
    dy_p = base_yy - py
    rot_dx = (dx_p * math.cos(angle_rad) - dy_p * math.sin(angle_rad)) - dx_p
    rot_dy = (dx_p * math.sin(angle_rad) + dy_p * math.cos(angle_rad)) - dy_p

    disp_x = (
        head_mask * (head_turn_x - rot_dx)
        + torso_mask * (sway_x - 2.0 * breath * ((base_xx - w * 0.45) / (w * 0.25)))
        + pack_mask * pack_lag_x
    )
    disp_y = (
        head_mask * (head_nod_y - rot_dy)
        + torso_mask * (-4.5 * breath)
        + pack_mask * (-2.8 * breath)
    )

    map_x = (base_xx - disp_x).astype(np.float32)
    map_y = (base_yy - disp_y).astype(np.float32)
    return cv2.remap(char_bgra, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))


def _apply_wind_foliage_mesh(
    bush_bgra: np.ndarray,
    b_xx: np.ndarray,
    b_yy: np.ndarray,
    wind_weight: np.ndarray,
    t: float,
) -> np.ndarray:
    """Animate sunlit bushes with organic wind breeze ripple."""
    wave_x = wind_weight * (
        11.0 * np.sin(t * 2.2 + b_xx * 0.008) + 4.5 * np.sin(t * 4.1 + b_xx * 0.019)
    )
    wave_y = wind_weight * (3.5 * np.cos(t * 2.5 + b_xx * 0.011))
    map_x = (b_xx - wave_x).astype(np.float32)
    map_y = (b_yy - wave_y).astype(np.float32)
    return cv2.remap(bush_bgra, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _render_3d_lyric_plane(
    cue: LyricCue | None,
    t: float,
    plane_w: int,
    plane_h: int,
    f_hero: ImageFont.FreeTypeFont,
    f_sub: ImageFont.FreeTypeFont,
    y_center_offset: int,
) -> np.ndarray | None:
    """Render two-layer condensed golden lyric onto a 3D RGBA plane for depth occlusion."""
    if cue is None:
        return None
    cue_dur = max(0.2, cue.end_sec - cue.start_sec)
    dt_in = t - cue.start_sec
    dt_out = cue.end_sec - t
    alpha_env = min(1.0, dt_in / 0.16, dt_out / 0.16)
    if alpha_env <= 0.01:
        return None

    reveal_frac = min(1.0, dt_in / min(0.55, cue_dur * 0.55))
    n_chars = max(1, int(math.ceil(reveal_frac * len(cue.hero))))
    hero_show = cue.hero[:n_chars]

    img = Image.new("RGBA", (plane_w, plane_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    hw_full = draw.textlength(cue.hero, font=f_hero)
    hx = int((plane_w - hw_full) / 2)
    hy = int(plane_h * 0.30) + y_center_offset
    a_hero = int(round(238 * alpha_env))

    draw.text((hx + 4, hy + 6), hero_show, font=f_hero, fill=(25, 20, 10, int(a_hero * 0.35)))
    draw.text((hx, hy), hero_show, font=f_hero, fill=(232, 168, 56, a_hero))

    if cue.sub and dt_in >= 0.22:
        sub_alpha = int(round(205 * min(1.0, (dt_in - 0.22) / 0.25) * alpha_env))
        sw = draw.textlength(cue.sub, font=f_sub)
        sx = int((plane_w - sw) / 2)
        sy = hy + 165
        draw.text((sx + 2, sy + 2), cue.sub, font=f_sub, fill=(15, 15, 12, int(sub_alpha * 0.35)))
        draw.text((sx, sy), cue.sub, font=f_sub, fill=(248, 244, 232, sub_alpha))

    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGBA2BGRA)


def _draw_mist_and_bokeh(
    frame_bgr: np.ndarray,
    particles: list[tuple[float, float, float, float, float]],
    t: float,
    beat_energy: float,
) -> np.ndarray:
    """Add drifting volumetric mist wisps + floating golden dust particles."""
    h, w = frame_bgr.shape[:2]
    overlay = np.zeros_like(frame_bgr, dtype=np.uint8)
    for x0, y0, vx, vy, rad in particles:
        px = int(((x0 + vx * t) % 1.0) * w)
        py = int(((y0 - vy * t) % 1.0) * h)
        r = max(2, int(round(rad * (0.85 + 0.35 * beat_energy))))
        cv2.circle(overlay, (px, py), r + 4, (35, 115, 175), -1)
        cv2.circle(overlay, (px, py), r, (145, 218, 255), -1)
    overlay = cv2.GaussianBlur(overlay, (13, 13), 0)
    return cv2.addWeighted(frame_bgr, 1.0, overlay, 0.52, 0)


def _draw_whip_swoosh_and_blur(frame_bgr: np.ndarray, t: float, whip_times: list[float], whip_blur: float) -> np.ndarray:
    out = frame_bgr
    for wt in whip_times:
        dt = abs(t - wt)
        if dt < 0.22:
            # Smooth quadratic Bezier arc swoosh matching reference 8.0s frame
            p = (t - (wt - 0.22)) / 0.44
            h, w = out.shape[:2]
            p0 = np.array([w * (-0.15 + 0.9 * p), h * 0.65])
            p1 = np.array([w * (0.30 + 0.6 * p), h * 0.44])
            p2 = np.array([w * (0.85 + 0.4 * p), h * 0.46])
            ts_b = np.linspace(0.0, 1.0, 24)[:, None]
            curve = ((1 - ts_b) ** 2) * p0 + 2 * (1 - ts_b) * ts_b * p1 + (ts_b**2) * p2
            cv2.polylines(out, [curve.astype(np.int32)], False, (105, 145, 165), 8, cv2.LINE_AA)

    k = int(round(whip_blur * 37))
    if k >= 3:
        if k % 2 == 0:
            k += 1
        kernel = np.zeros((k, k), dtype=np.float32)
        kernel[k // 2, :] = 1.0 / float(k)
        out = cv2.filter2D(out, -1, kernel)
    return out


def _draw_outro_infinity_loop(
    frame_bgr: np.ndarray,
    canvas_w: int,
    canvas_h: int,
    t: float,
    outro_start: float,
    brand_name: str,
    font_brand: ImageFont.FreeTypeFont,
) -> None:
    dt = t - outro_start
    if dt < 0.0:
        return

    ov = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    cx = canvas_w // 2
    cy = int(canvas_h * 0.44)

    if dt < 2.2:
        progress = min(1.0, dt / 1.55)
        alpha_curve = 255 if dt < 1.6 else int(round(255 * max(0.0, 1.0 - (dt - 1.6) / 0.6)))
        n_pts = max(8, int(round(progress * 90)))
        a = 120.0
        pts: list[tuple[float, float]] = []
        for i in range(n_pts):
            theta = (i / 89.0) * 2.0 * math.pi
            denom = 1.0 + math.sin(theta) ** 2
            pts.append((cx + (a * math.cos(theta)) / denom, cy + (a * math.sin(theta) * math.cos(theta)) / denom))
        if len(pts) >= 2 and alpha_curve > 0:
            draw.line(pts, fill=(255, 250, 235, alpha_curve), width=13, joint="curve")

    if dt >= 1.55:
        fade_in = min(1.0, (dt - 1.55) / 0.65)
        txt = f"@{brand_name}"
        tw = draw.textlength(txt, font=font_brand)
        tx = int((canvas_w - tw) / 2)
        ty = cy - 34
        alpha = int(round(248 * fade_in))
        draw.text((tx + 2, ty + 3), txt, font=font_brand, fill=(0, 0, 0, int(alpha * 0.45)))
        draw.text((tx, ty), txt, font=font_brand, fill=(255, 248, 232, alpha))

    _alpha_composite_roi(frame_bgr, cv2.cvtColor(np.asarray(ov), cv2.COLOR_RGBA2BGRA))


def generate_poster_efx_reel(
    poster_path: str | Path,
    audio_source_path: str | Path,
    lyrics_json_path: str | Path,
    beats_json_path: str | Path | None = None,
    output_path: str | Path = EXPORT_DIR / "Vaddakucouple_Annakiliye_Poster_3D.mp4",
    brand_name: str = "Vaddakucouple",
    preview_mode: bool = False,
    music_volume: float = 0.90,
    run_qa: bool = True,
) -> dict[str, Any]:
    """Render full-screen 9:16 3D depth-layered puppet + object motion + occluded lyrics Reel."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found on PATH")

    p_path = Path(poster_path).expanduser().resolve()
    a_path = Path(audio_source_path).expanduser().resolve()
    l_path = Path(lyrics_json_path).expanduser().resolve()
    if not p_path.is_file():
        raise FileNotFoundError(f"Poster image not found: {p_path}")
    if not l_path.is_file():
        raise FileNotFoundError(f"Lyrics JSON not found: {l_path}")

    info = inspect_media(a_path)
    if not info.has_audio or info.duration <= 0.0:
        raise ValueError(f"Audio source has no valid audio stream: {a_path}")

    lyrics_data = json.loads(l_path.read_text(encoding="utf-8"))
    cues = [
        LyricCue(str(it["hero"]), str(it.get("sub") or ""), float(it["start_sec"]), float(it["end_sec"]))
        for it in (lyrics_data.get("lyrics") or [])
    ]
    outro_start = float(lyrics_data.get("outro_start_sec") or (info.duration - 4.0))
    whip_times = [float(x) for x in (lyrics_data.get("whip_pan_times_sec") or [8.05])]
    impact_times = [float(x) for x in (lyrics_data.get("beat_punch_times_sec") or [0.07, 8.24, 14.90])]

    duration_sec = round(info.duration, 3)
    fps = 30
    total_frames = max(1, int(round(duration_sec * fps)))
    canvas_w, canvas_h = 1080, 1920
    out_w, out_h = (540, 960) if preview_mode else (1080, 1920)
    enc_preset = "ultrafast" if preview_mode else "medium"
    enc_crf = 25 if preview_mode else 18

    # Segment depth layers (cached cleanly in Assets/cache/poster_layers/<stem>)
    layers = build_testimage_depth_layers(
        poster_path=p_path,
        out_dir=CACHE_DIR / "poster_layers" / p_path.stem,
        canvas_w=canvas_w,
        canvas_h=canvas_h,
    )
    bg_bgr = cv2.imread(layers["bg_path"])
    char_bgra = cv2.imread(layers["char_path"], cv2.IMREAD_UNCHANGED)
    bush_bgra = cv2.imread(layers["bush_path"], cv2.IMREAD_UNCHANGED)
    assert bg_bgr is not None and char_bgra is not None and bush_bgra is not None

    bg_h, bg_w = bg_bgr.shape[:2]
    ch, cw = char_bgra.shape[:2]
    bh, bw = bush_bgra.shape[:2]

    # Pre-compute puppet weight maps (smooth Gaussian zones so deformation never tears)
    cy_grid, cx_grid = np.mgrid[0:ch, 0:cw].astype(np.float32)
    head_mask = np.clip((ch * 0.34 - cy_grid) / (ch * 0.08), 0.0, 1.0)
    torso_mask = np.clip((cy_grid - ch * 0.28) / (ch * 0.10), 0.0, 1.0) * np.clip(
        (cx_grid - cw * 0.28) / (cw * 0.10), 0.0, 1.0
    )
    pack_mask = np.clip((cy_grid - ch * 0.35) / (ch * 0.12), 0.0, 1.0) * np.clip(
        (cw * 0.38 - cx_grid) / (cw * 0.12), 0.0, 1.0
    )

    by_grid, bx_grid = np.mgrid[0:bh, 0:bw].astype(np.float32)
    wind_weight = np.clip(1.0 - (by_grid / max(bh * 0.65, 1.0)), 0.05, 1.0)

    energy_curve = _extract_energy_curve(a_path, float(fps), duration_sec)
    rng = np.random.default_rng(7)
    particles = [
        (
            float(rng.uniform(0.0, 1.0)),
            float(rng.uniform(0.0, 1.0)),
            float(rng.uniform(0.01, 0.035)),
            float(rng.uniform(0.025, 0.075)),
            float(rng.uniform(2.0, 6.0)),
        )
        for _ in range(44)
    ]

    ys = np.linspace(0.0, 1.0, canvas_h, dtype=np.float32)[:, None]
    xs = np.linspace(0.0, 1.0, canvas_w, dtype=np.float32)[None, :]
    flare_dist = ((xs - 0.84) ** 2) * 2.1 + ((ys - 0.24) ** 2) * 1.4
    flare_mask = np.exp(-flare_dist * 4.5)[:, :, None]
    flare_color = np.array([[[88.0, 185.0, 255.0]]], dtype=np.float32)

    f_hero = ImageFont.truetype(FONT_HERO_CONDENSED, 175)
    f_sub = ImageFont.truetype(FONT_SUB_CONDENSED, 48)
    f_brand = ImageFont.truetype(FONT_BRAND_BOLD, 66)
    f_watermark = ImageFont.truetype(FONT_BRAND_LIGHT, 26)

    out_path = Path(output_path).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp_dir:
        sfx_wav = _synthesize_sfx_wav(
            Path(tmp_dir) / "sfx.wav",
            duration_sec=duration_sec,
            whip_times=whip_times,
            impact_times=impact_times,
        )
        mix_graph = (
            f"[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume={music_volume:.3f}[song];"
            f"[2:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.85[sfx];"
            f"[song][sfx]amix=inputs=2:duration=first:normalize=0[mixed];"
            + build_mastering_chain(
                input_label="mixed",
                output_label="aout",
                duration_sec=duration_sec,
                volume=1.0,
                fade_in_sec=0.15,
                fade_out_sec=0.50,
            )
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
            str(a_path),
            "-t",
            f"{duration_sec:.3f}",
            "-i",
            str(sfx_wav),
            "-filter_complex",
            f"{vf_out};{mix_graph}",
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

        try:
            for frame_idx in range(total_frames):
                t = frame_idx / float(fps)
                amp = float(energy_curve[frame_idx])
                yaw, pitch, roll, zoom, pan_x, pan_y, whip_blur = _compute_camera_pose(
                    t, duration_sec, amp, whip_times, impact_times
                )

                # LAYER 0: Full-screen 9:16 sky/mountain backdrop (deep parallax + subtle cloud drift)
                cloud_drift_x = 18.0 * math.sin(t * 0.22)
                bg_m = _build_3d_homography(
                    bg_w,
                    bg_h,
                    canvas_w,
                    canvas_h,
                    yaw * 0.35,
                    pitch * 0.35,
                    roll * 0.4,
                    0.96 + (zoom - 1.0) * 0.50,
                    pan_x * 0.45 + cloud_drift_x,
                    pan_y * 0.45 - 60.0,
                )
                frame = cv2.warpPerspective(
                    bg_bgr, bg_m, (canvas_w, canvas_h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
                )

                # LAYER 1: 3D Perspective Lyrics IN THE SKY (high sky in Act 1/3, occluded behind hiker in Act 2!)
                active_cue = next((c for c in cues if c.start_sec <= t <= c.end_sec), None)
                lyric_y_off = 230 if (8.05 <= t <= 14.80) else -40
                lyric_plane = _render_3d_lyric_plane(
                    active_cue, t, 1280, 1200, f_hero, f_sub, y_center_offset=lyric_y_off
                )
                if lyric_plane is not None:
                    lyr_m = _build_3d_homography(
                        1280,
                        1200,
                        canvas_w,
                        canvas_h,
                        yaw * 0.65,
                        pitch * 0.65,
                        roll * 0.5,
                        1.0 + (zoom - 1.0) * 0.72,
                        pan_x * 0.68,
                        pan_y * 0.68,
                        center_y_offset=-330.0,
                    )
                    warped_lyr = cv2.warpPerspective(
                        lyric_plane,
                        lyr_m,
                        (canvas_w, canvas_h),
                        flags=cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_CONSTANT,
                        borderValue=(0, 0, 0, 0),
                    )
                    _alpha_composite_roi(frame, warped_lyr)

                # LAYER 2: Puppet-Animated Foreground Character (occludes Layer 1 3D lyrics!)
                puppet_bgra = _apply_puppet_mesh(
                    char_bgra, cx_grid, cy_grid, head_mask, torso_mask, pack_mask, t, amp
                )
                char_m = _build_3d_homography(
                    cw,
                    ch,
                    canvas_w,
                    canvas_h,
                    yaw * 0.90,
                    pitch * 0.90,
                    roll * 0.85,
                    1.02 + (zoom - 1.0) * 1.0,
                    pan_x * 1.0,
                    pan_y * 1.0,
                    center_y_offset=160.0,
                )
                warped_char = cv2.warpPerspective(
                    puppet_bgra,
                    char_m,
                    (canvas_w, canvas_h),
                    flags=cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_CONSTANT,
                    borderValue=(0, 0, 0, 0),
                )
                _alpha_composite_roi(frame, warped_char)

                # LAYER 3: Wind-Blown Foreground Bushes (closest parallax + shallow-DOF bottom fill)
                wind_bush = _apply_wind_foliage_mesh(bush_bgra, bx_grid, by_grid, wind_weight, t)
                bush_m = _build_3d_homography(
                    bw,
                    bh,
                    canvas_w,
                    canvas_h,
                    yaw * 1.05,
                    pitch * 0.85,
                    roll * 0.95,
                    1.08 + (zoom - 1.0) * 1.15,
                    pan_x * 1.28,
                    pan_y * 1.12,
                    center_y_offset=690.0,
                )
                warped_bush = cv2.warpPerspective(
                    wind_bush,
                    bush_m,
                    (canvas_w, canvas_h),
                    flags=cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_CONSTANT,
                    borderValue=(0, 0, 0, 0),
                )
                _alpha_composite_roi(frame, warped_bush)

                # EFX: Sunflare + Floating Golden Dust Bokeh + Whip-Pan Swoosh & Directional Blur
                flare_strength = 0.16 + 0.28 * amp + (0.35 * whip_blur if whip_blur > 0.2 else 0.0)
                frame = np.clip(
                    frame.astype(np.float32) + flare_mask * flare_color * flare_strength, 0, 255
                ).astype(np.uint8)
                frame = _draw_mist_and_bokeh(frame, particles, t, amp)
                frame = _draw_whip_swoosh_and_blur(frame, t, whip_times, whip_blur)

                # Act 4 Outro: Cinematic DOF Bokeh Blur + Infinity Loop -> @Vaddakucouple
                if t >= outro_start:
                    blur_p = min(1.0, (t - outro_start) / 1.2)
                    k_blur = int(round(blur_p * 33))
                    if k_blur >= 3:
                        if k_blur % 2 == 0:
                            k_blur += 1
                        frame = cv2.GaussianBlur(frame, (k_blur, k_blur), 0)
                else:
                    # Subtle @Vaddakucouple watermark in top-safe zone with soft shadow
                    wm_ov = Image.new("RGBA", (canvas_w, 80), (0, 0, 0, 0))
                    wd = ImageDraw.Draw(wm_ov)
                    wm_txt = f"@{brand_name}"
                    wm_w = wd.textlength(wm_txt, font=f_watermark)
                    wx = int((canvas_w - wm_w) / 2)
                    wd.text((wx + 1, 19), wm_txt, font=f_watermark, fill=(20, 20, 15, 110))
                    wd.text((wx, 18), wm_txt, font=f_watermark, fill=(255, 248, 232, 205))
                    wm_bgra = cv2.cvtColor(np.asarray(wm_ov), cv2.COLOR_RGBA2BGRA)
                    roi = frame[210:290, 0:canvas_w]
                    _alpha_composite_roi(roi, wm_bgra)

                _draw_outro_infinity_loop(frame, canvas_w, canvas_h, t, outro_start, brand_name, f_brand)
                proc.stdin.write(frame.tobytes())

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
        "poster_path": str(p_path),
        "audio_source": str(a_path),
        "brand_name": brand_name,
        "mode": "Full-Screen 9:16 3D Depth-Puppet + Occluded Lyrics",
        "resolution": f"{out_w}x{out_h}",
        "duration_sec": out_info.duration,
        "render_time_sec": elapsed,
        "size_bytes": out_info.size_bytes,
        "qa": qa_report,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render full-screen 9:16 3D puppet + depth-occluded lyric poster Reel."
    )
    parser.add_argument("--poster", required=True, help="Input poster image path")
    parser.add_argument("--audio-source", required=True, help="Reference song/video audio path")
    parser.add_argument("--lyrics-json", required=True, help="Timed lyrics JSON path")
    parser.add_argument("--beats-json", help="Optional audio_beats.json path")
    parser.add_argument("--brand-name", default="Vaddakucouple")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--output", default=str(EXPORT_DIR / "Vaddakucouple_Annakiliye_Poster_3D.mp4"))
    parser.add_argument("--music-volume", type=float, default=0.90)
    parser.add_argument("--skip-qa", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        res = generate_poster_efx_reel(
            poster_path=args.poster,
            audio_source_path=args.audio_source,
            lyrics_json_path=args.lyrics_json,
            beats_json_path=args.beats_json,
            output_path=args.output,
            brand_name=args.brand_name,
            preview_mode=args.preview,
            music_volume=args.music_volume,
            run_qa=not args.skip_qa,
        )
    except Exception as exc:
        print(f"Poster EFX Reel Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        qa = res.get("qa") or {}
        qa_txt = f"QA={'PASS' if qa.get('passed') else 'FAIL'}" if qa else "QA=skipped"
        print(
            f"Poster 3D Puppet Reel [ok]: {res['output_path']} "
            f"({res['resolution']}, {res['duration_sec']}s, {res['render_time_sec']}s, {qa_txt})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
