"""Depth-layer segmentation and full-screen 9:16 scene preparation for poster 3D reels."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import cv2
import numpy as np
from PIL import Image, ImageFilter


def _horizontal_gradient_fill(img_bgr: np.ndarray, mask_bin: np.ndarray) -> np.ndarray:
    """Fill masked region by row-wise interpolation between left & right unmasked neighbors."""
    out = img_bgr.copy()
    h, w = mask_bin.shape
    for y in range(h):
        cols = np.where(mask_bin[y] > 0)[0]
        if len(cols) == 0:
            continue
        c0 = max(0, int(cols[0]) - 22)
        c1 = min(w - 1, int(cols[-1]) + 22)
        left_px = out[y, max(0, c0 - 16) : max(1, c0)].mean(axis=0) if c0 > 4 else out[y, min(w - 1, c1 + 4)]
        right_px = out[y, min(w - 1, c1 + 1) : min(w, c1 + 18)].mean(axis=0) if c1 < w - 5 else left_px
        t = np.linspace(0.0, 1.0, len(cols), dtype=np.float32)[:, None]
        filled = left_px[None, :] * (1.0 - t) + right_px[None, :] * t
        out[y, cols] = np.clip(filled, 0, 255).astype(np.uint8)
    return out


def build_testimage_depth_layers(
    poster_path: str | Path,
    out_dir: str | Path,
    canvas_w: int = 1080,
    canvas_h: int = 1920,
) -> dict[str, Any]:
    """Segment poster into clean (1) 9:16 sky/mountain BG, (2) character RGBA, (3) foliage RGBA."""
    out_p = Path(out_dir).expanduser().resolve()
    out_p.mkdir(parents=True, exist_ok=True)

    bgr = cv2.imread(str(poster_path))
    if bgr is None:
        raise FileNotFoundError(f"Could not read poster: {poster_path}")

    # Trim torn-paper outer edges and cream bottom poster block cleanly
    h0, w0 = bgr.shape[:2]
    scene_crop = bgr[int(h0 * 0.015) : int(h0 * 0.69), int(w0 * 0.075) : int(w0 * 0.92)]

    work_w = 1280
    sh = int(round(scene_crop.shape[0] * (work_w / float(scene_crop.shape[1]))))
    pil_scene = Image.fromarray(cv2.cvtColor(scene_crop, cv2.COLOR_BGR2RGB)).resize(
        (work_w, sh), Image.Resampling.LANCZOS
    )
    pil_scene = pil_scene.filter(ImageFilter.UnsharpMask(radius=1.3, percent=110, threshold=2))
    scene_bgr = cv2.cvtColor(np.asarray(pil_scene), cv2.COLOR_RGB2BGR)
    sw = work_w

    # 1. Precise GrabCut character cutout (strictly interior seeds so sunlit nose/shoulder stay intact)
    gc_mask = np.full((sh, sw), cv2.GC_PR_BGD, dtype=np.uint8)
    gc_mask[0 : int(sh * 0.09), :] = cv2.GC_BGD
    gc_mask[:, 0 : int(sw * 0.04)] = cv2.GC_BGD
    gc_mask[:, int(sw * 0.65) :] = cv2.GC_BGD
    gc_mask[int(sh * 0.91) :, :] = cv2.GC_BGD

    # Interior foreground seeds strictly inside shirt, backpack, and hair/face
    gc_mask[int(sh * 0.45) : int(sh * 0.87), int(sw * 0.37) : int(sw * 0.56)] = cv2.GC_FGD
    gc_mask[int(sh * 0.54) : int(sh * 0.87), int(sw * 0.14) : int(sw * 0.36)] = cv2.GC_FGD
    gc_mask[int(sh * 0.12) : int(sh * 0.27), int(sw * 0.46) : int(sw * 0.60)] = cv2.GC_FGD
    # Soft probable-foreground halo over face/neck/shoulder so bright highlights aren't clipped
    gc_mask[int(sh * 0.11) : int(sh * 0.36), int(sw * 0.43) : int(sw * 0.63)] = np.where(
        gc_mask[int(sh * 0.11) : int(sh * 0.36), int(sw * 0.43) : int(sw * 0.63)] == cv2.GC_FGD,
        cv2.GC_FGD,
        cv2.GC_PR_FGD,
    )

    bgd_model = np.zeros((1, 65), dtype=np.float64)
    fgd_model = np.zeros((1, 65), dtype=np.float64)
    cv2.grabCut(scene_bgr, gc_mask, None, bgd_model, fgd_model, 7, cv2.GC_INIT_WITH_MASK)

    char_bin = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    num_lbl, labels, stats, _ = cv2.connectedComponentsWithStats(char_bin, connectivity=8)
    if num_lbl > 1:
        largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        char_bin = np.where(labels == largest, 255, 0).astype(np.uint8)

    char_bin = cv2.morphologyEx(char_bin, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    char_bin = cv2.morphologyEx(char_bin, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    char_erode = cv2.erode(char_bin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    char_alpha = cv2.GaussianBlur(char_erode, (7, 7), 1.6)

    # 2. Clean mountain/sky background via row-wise atmospheric gradient + soft blur
    inpaint_mask = cv2.dilate(char_bin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (33, 33)))
    # Exclude white backpack tag area cleanly by extending mask to left margin so left-side misty green fills it
    inpaint_mask[int(sh * 0.65) :, 0 : int(sw * 0.14)] = 255
    bg_filled = _horizontal_gradient_fill(scene_bgr, inpaint_mask)
    bg_blur = cv2.GaussianBlur(bg_filled, (39, 39), 0)
    mask_soft = cv2.GaussianBlur(inpaint_mask, (29, 29), 0).astype(np.float32)[:, :, None] / 255.0
    bg_clean = np.clip(
        bg_blur.astype(np.float32) * mask_soft + scene_bgr.astype(np.float32) * (1.0 - mask_soft),
        0,
        255,
    ).astype(np.uint8)

    # 3. Extend pure top sky smoothly upward and meadow downward -> 1340x2240 full-screen 9:16
    bg_full_w, bg_full_h = 1340, 2240
    top_sky_row = np.mean(bg_clean[0 : max(4, int(sh * 0.03)), :], axis=0, keepdims=True)
    sky_ext_h = int(bg_full_h * 0.40)
    sky_up = np.repeat(top_sky_row, sky_ext_h, axis=0).astype(np.float32)
    v_grad = np.linspace(0.84, 1.0, sky_ext_h, dtype=np.float32)[:, None, None]
    sky_up = np.clip(sky_up * v_grad, 0, 255).astype(np.uint8)

    meadow_strip = bg_clean[int(sh * 0.90) :, :]
    bot_ext_h = max(20, bg_full_h - sky_ext_h - sh)
    bot_down = cv2.resize(meadow_strip, (sw, bot_ext_h), interpolation=cv2.INTER_CUBIC)
    bot_down = cv2.GaussianBlur(bot_down, (35, 35), 0)

    stacked = np.vstack([sky_up, bg_clean, bot_down])
    seam = sky_ext_h
    stacked[seam - 36 : seam + 36] = cv2.GaussianBlur(stacked[seam - 36 : seam + 36], (31, 31), 0)
    bg_oversized = cv2.resize(stacked, (bg_full_w, bg_full_h), interpolation=cv2.INTER_CUBIC)

    # 4. Pure leafy foreground bushes layer (below jacket, strictly green/gold foliage!)
    bush_y0 = int(sh * 0.875)
    bush_strip = scene_bgr[bush_y0:, :].copy()
    bh, bw = bush_strip.shape[:2]
    bhsv = cv2.cvtColor(bush_strip, cv2.COLOR_BGR2HSV)

    # Replace any non-leaf background/jacket gaps at top with vertical leaf sampling from lower lush row
    non_leaf = ((bhsv[:, :, 0] > 75) | (bhsv[:, :, 1] < 38)) & (np.arange(bh)[:, None] < int(bh * 0.65))
    leaf_src_row = bush_strip[int(bh * 0.65) : int(bh * 0.85), :].mean(axis=0, keepdims=True)
    for y in range(bh):
        bad_cols = np.where(non_leaf[y])[0]
        if len(bad_cols) > 0:
            bush_strip[y, bad_cols] = leaf_src_row[0, bad_cols]
    bhsv = cv2.cvtColor(bush_strip, cv2.COLOR_BGR2HSV)

    foliage_a = np.where((bhsv[:, :, 0] >= 12) & (bhsv[:, :, 0] <= 75) & (bhsv[:, :, 1] > 38), 255, 0).astype(
        np.uint8
    )
    foliage_a[int(bh * 0.42) :, :] = 255
    foliage_a[: int(bh * 0.08), :] = 0
    foliage_a = cv2.GaussianBlur(foliage_a, (11, 11), 2.2)

    # Smooth non-symmetrical shallow-DOF meadow bokeh extension (horizontal roll + heavy blur)
    ext_h = 560
    pure_leaf_band = bush_strip[int(bh * 0.35) : int(bh * 0.88), :]
    b1 = np.roll(pure_leaf_band, bw // 4, axis=1)
    b2 = np.roll(pure_leaf_band, -bw // 3, axis=1)
    b3 = np.roll(pure_leaf_band, bw // 2, axis=1)
    tiled = np.vstack([pure_leaf_band, b1, b2, b3, b1])
    bush_ext = cv2.resize(tiled, (bw, ext_h), interpolation=cv2.INTER_CUBIC)
    bush_ext = cv2.GaussianBlur(bush_ext, (55, 55), 0)
    dark_grad = np.linspace(0.95, 0.38, ext_h, dtype=np.float32)[:, None, None]
    bush_ext = np.clip(bush_ext.astype(np.float32) * dark_grad, 0, 255).astype(np.uint8)

    bush_rgb_full = np.vstack([bush_strip, bush_ext])
    join_y = bush_strip.shape[0]
    bush_rgb_full[join_y - 26 : join_y + 26] = cv2.GaussianBlur(
        bush_rgb_full[join_y - 26 : join_y + 26], (25, 25), 0
    )
    bush_a_full = np.vstack([foliage_a, np.full((ext_h, bw), 255, dtype=np.uint8)])
    bush_bgra = np.dstack([bush_rgb_full, bush_a_full])

    char_bgra = np.dstack([scene_bgr, char_alpha])

    bg_path = out_p / "bg_sky_mountain.png"
    char_path = out_p / "character_puppet.png"
    bush_path = out_p / "foreground_bushes.png"

    cv2.imwrite(str(bg_path), bg_oversized)
    cv2.imwrite(str(char_path), char_bgra)
    cv2.imwrite(str(bush_path), bush_bgra)

    return {
        "bg_path": str(bg_path),
        "char_path": str(char_path),
        "bush_path": str(bush_path),
        "scene_y_in_bg": int(round(sky_ext_h * (bg_full_h / float(stacked.shape[0])))),
        "scene_h_in_bg": int(round(sh * (bg_full_h / float(stacked.shape[0])))),
    }
