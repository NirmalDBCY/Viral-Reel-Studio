"""Assemble Valli character-replacement video with all Peppyvisuals.ai watermarks
and outro text replaced cleanly by Nirmal.ai."""

import os
import subprocess
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SRC_VIDEO = "/home/nirmal/Viral-Reel-Studio/Style-Reference/valli.mp4"
GEN_DIR = "/home/nirmal/Viral-Reel-Studio/Assets/cache/valli_replace/gen_keyframes"
OUT_VIDEO = "/home/nirmal/Viral-Reel-Studio/Export/Valli_Replaced_Character.mp4"
FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"

os.makedirs(os.path.dirname(OUT_VIDEO), exist_ok=True)


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2


def fit_cover(img: np.ndarray, target_w: int, target_h: int) -> np.ndarray:
    ih, iw = img.shape[:2]
    scale = max(target_w / iw, target_h / ih)
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LANCZOS4)
    x0 = (nw - target_w) // 2
    y0 = (nh - target_h) // 2
    return resized[y0:y0 + target_h, x0:x0 + target_w]


def inpaint_corner_wm(img: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    """Remove bottom-right yellow/red-shadow Peppyvisuals.ai watermark (fast ROI inpaint)."""
    x1, y1, x2, y2 = box
    h, w = img.shape[:2]
    px1, py1 = max(0, x1 - 12), max(0, y1 - 12)
    px2, py2 = min(w, x2 + 12), min(h, y2 + 12)
    patch = img[py1:py2, px1:px2]
    roi = img[y1:y2, x1:x2]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    yellow = (hsv[:, :, 0] >= 12) & (hsv[:, :, 0] <= 42) & (hsv[:, :, 1] >= 100) & (hsv[:, :, 2] >= 120)
    red_sh = ((hsv[:, :, 0] <= 18) | (hsv[:, :, 0] >= 165)) & (hsv[:, :, 1] >= 95) & (hsv[:, :, 2] >= 55)
    m = (yellow | red_sh).astype(np.uint8) * 255
    m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)), iterations=1)
    pmask = np.zeros(patch.shape[:2], dtype=np.uint8)
    pmask[y1 - py1:y2 - py1, x1 - px1:x2 - px1] = m
    out = img.copy()
    out[py1:py2, px1:px2] = cv2.inpaint(patch, pmask, 4, cv2.INPAINT_TELEA)
    return out


def build_corner_nirmal_overlay(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    """Pre-render crisp golden Nirmal.ai bottom-right watermark as (BGR, alpha[0..1])."""
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = ImageFont.truetype(FONT_BOLD, 25)
    text = "Nirmal.ai"
    bb = draw.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    x = w - tw - 38
    y = h - th - 20
    draw.text((x + 2, y + 2), text, font=font, fill=(115, 24, 8, 235))
    draw.text((x + 1, y + 1), text, font=font, fill=(140, 35, 10, 220))
    for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
        draw.text((x + dx, y + dy), text, font=font, fill=(95, 25, 8, 120))
    draw.text((x, y), text, font=font, fill=(255, 214, 38, 255))
    arr = np.array(overlay, dtype=np.float32)
    bgr = arr[:, :, [2, 1, 0]]
    alpha = arr[:, :, 3:4] / 255.0
    return bgr, alpha


def build_outro_nirmal_overlay(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    """Pre-render luminous metallic-gold 'Nirmal.ai' + ethereal sunset mist for outro."""
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # Subtle sunset-cloud atmospheric glow right behind the text band
    mist = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(mist).ellipse((205, 222, 760, 316), fill=(255, 198, 132, 76))
    canvas = Image.alpha_composite(
        canvas, Image.fromarray(cv2.GaussianBlur(np.array(mist), (79, 55), 25))
    )

    text = "Nirmal.ai"
    font = ImageFont.truetype(FONT_BOLD, 88)
    tmp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bb = ImageDraw.Draw(tmp).textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tx = (w - tw) // 2 - bb[0]
    ty = 230 - bb[1]

    # Outer golden glow
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).text((tx, ty + 2), text, font=font, fill=(255, 200, 80, 150))
    canvas = Image.alpha_composite(
        canvas, Image.fromarray(cv2.GaussianBlur(np.array(glow), (29, 29), 9))
    )

    # Warm drop shadow
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((tx + 2, ty + 5), text, font=font, fill=(85, 30, 10, 230))
    canvas = Image.alpha_composite(
        canvas, Image.fromarray(cv2.GaussianBlur(np.array(sh), (11, 11), 3))
    )

    # Thin warm bronze outline
    outline = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(outline).text(
        (tx, ty), text, font=font, fill=(132, 62, 16, 235),
        stroke_width=3, stroke_fill=(98, 40, 10, 240),
    )
    canvas = Image.alpha_composite(canvas, outline)

    # Metallic gold vertical gradient fill
    txt_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(txt_mask).text((tx, ty), text, font=font, fill=255)
    grad = np.zeros((h, w, 4), dtype=np.uint8)
    y_idx = np.clip((np.arange(h) - (ty + bb[1])) / max(1, th), 0, 1)
    grad[:, :, 0] = np.interp(y_idx, [0.0, 0.42, 1.0], [255, 252, 210])[:, None]
    grad[:, :, 1] = np.interp(y_idx, [0.0, 0.42, 1.0], [248, 208, 126])[:, None]
    grad[:, :, 2] = np.interp(y_idx, [0.0, 0.42, 1.0], [198, 102, 42])[:, None]
    grad[:, :, 3] = np.array(txt_mask)
    canvas = Image.alpha_composite(canvas, Image.fromarray(grad))

    arr = np.array(canvas, dtype=np.float32)
    return arr[:, :, [2, 1, 0]], arr[:, :, 3:4] / 255.0


def replace_outro_frame(
    frame: np.ndarray,
    outro_bgr: np.ndarray,
    outro_alpha: np.ndarray,
) -> np.ndarray:
    """Cleanly erase full 'peppyvisuals.ai' width (x=220..744) on fast ROI and composite Nirmal.ai."""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = 220, 236, 744, 309
    px1, py1, px2, py2 = 200, 222, 764, 326
    patch = frame[py1:py2, px1:px2]
    roi = frame[y1:y2, x1:x2]
    bg = cv2.GaussianBlur(roi, (0, 0), 16).astype(np.float32)
    diff = np.linalg.norm(roi.astype(np.float32) - bg, axis=2)
    edges = cv2.Canny(roi, 40, 115) > 0
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    warm = (hsv[:, :, 0] >= 8) & (hsv[:, :, 0] <= 42) & (hsv[:, :, 1] >= 65)
    m_roi = ((diff > 18) | edges | (warm & (diff > 11))).astype(np.uint8) * 255
    m_roi = cv2.dilate(m_roi, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)), iterations=1)

    pmask = np.zeros(patch.shape[:2], dtype=np.uint8)
    pmask[y1 - py1:y2 - py1, x1 - px1:x2 - px1] = m_roi
    inp = cv2.inpaint(patch, pmask, 5, cv2.INPAINT_TELEA)
    inp_blur = cv2.GaussianBlur(inp, (29, 29), 9)
    m_soft = cv2.GaussianBlur(pmask.astype(np.float32) / 255.0, (21, 21), 7)
    cleaned_f = frame.astype(np.float32)
    cleaned_f[py1:py2, px1:px2] = (
        patch.astype(np.float32) * (1.0 - m_soft[..., None]) + inp_blur.astype(np.float32) * m_soft[..., None]
    )
    out = cleaned_f * (1.0 - outro_alpha) + outro_bgr * outro_alpha
    return np.clip(out, 0, 255).astype(np.uint8)


def apply_overlay(frame: np.ndarray, ov_bgr: np.ndarray, ov_alpha: np.ndarray) -> np.ndarray:
    # Fast ROI blend in bottom-right corner
    h, w = frame.shape[:2]
    y0, x0 = h - 72, w - 210
    roi = frame[y0:h, x0:w].astype(np.float32)
    a = ov_alpha[y0:h, x0:w]
    b = ov_bgr[y0:h, x0:w]
    out = frame.copy()
    out[y0:h, x0:w] = np.clip(roi * (1.0 - a) + b * a, 0, 255).astype(np.uint8)
    return out


def render_motion_frame(
    base: np.ndarray,
    t: float,
    motion: str,
    target_w: int,
    target_h: int,
    frame_idx: int,
) -> np.ndarray:
    bh, bw = base.shape[:2]
    e = ease_in_out_cubic(t)

    if motion == "zoom_in":
        z = 1.00 + 0.085 * e
        cx, cy = 0.50, 0.48
    elif motion == "zoom_in_hero":
        z = 1.02 + 0.11 * e
        cx, cy = 0.50, 0.46
    elif motion == "zoom_out":
        z = 1.08 - 0.08 * e
        cx, cy = 0.50, 0.48
    elif motion == "pan_right":
        z = 1.07
        cx, cy = 0.47 + 0.06 * e, 0.50
    elif motion == "pan_left":
        z = 1.07
        cx, cy = 0.53 - 0.06 * e, 0.49
    elif motion == "drift_r":
        z = 1.05 + 0.03 * e
        cx, cy = 0.485 + 0.03 * e, 0.485
    elif motion == "shake_in":
        z = 1.02 + 0.075 * e
        amp = max(0.0, 1.0 - t * 3.2)
        dx = np.sin(frame_idx * 1.9) * 0.008 * amp
        dy = np.cos(frame_idx * 2.4) * 0.006 * amp
        cx, cy = 0.50 + dx, 0.49 + dy
    elif motion == "smile_push":
        z = 1.01 + 0.075 * e
        cx, cy = 0.50, 0.46
    else:
        z = 1.03 + 0.03 * e
        cx, cy = 0.50, 0.50

    cw = bw / z
    ch = bh / z
    x0 = max(0.0, min(bw - cw, cx * bw - cw * 0.5))
    y0 = max(0.0, min(bh - ch, cy * bh - ch * 0.5))
    crop = base[int(y0):int(y0 + ch), int(x0):int(x0 + cw)]
    return cv2.resize(crop, (target_w, target_h), interpolation=cv2.INTER_LINEAR)


def make_particles(seed: int, count: int, w: int, h: int):
    rng = np.random.default_rng(seed)
    return {
        "x": rng.uniform(0, w, count),
        "y": rng.uniform(0, h, count),
        "vx": rng.uniform(-14.0, 18.0, count),
        "vy": rng.uniform(-22.0, -7.0, count),
        "r": rng.uniform(1.8, 5.2, count),
        "alpha": rng.uniform(0.18, 0.48, count),
        "phase": rng.uniform(0, 2 * np.pi, count),
    }


def add_ambient_glow(
    frame: np.ndarray,
    particles: dict,
    t_sec: float,
    color_bgr: tuple[int, int, int],
    w: int,
    h: int,
) -> np.ndarray:
    overlay = np.zeros_like(frame, dtype=np.float32)
    for i in range(len(particles["x"])):
        px = (particles["x"][i] + particles["vx"][i] * t_sec) % w
        py = (particles["y"][i] + particles["vy"][i] * t_sec) % h
        twinkle = 0.65 + 0.35 * np.sin(t_sec * 3.2 + particles["phase"][i])
        rad = max(2, int(round(particles["r"][i] * 2.2)))
        a = float(particles["alpha"][i] * twinkle)
        cv2.circle(
            overlay,
            (int(px), int(py)),
            rad,
            (color_bgr[0] * a, color_bgr[1] * a, color_bgr[2] * a),
            -1,
            lineType=cv2.LINE_AA,
        )
    overlay = cv2.GaussianBlur(overlay, (9, 9), 2.5)
    return np.clip(frame.astype(np.float32) + overlay, 0, 255).astype(np.uint8)


def main():
    cap = cv2.VideoCapture(SRC_VIDEO)
    fps = cap.get(cv2.CAP_PROP_FPS)
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    print(f"Source: {w}x{h} @ {fps} fps, {total} frames ({total / fps:.2f}s)")

    base_w, base_h = int(w * 1.18), int(h * 1.18)

    # Which generated keyframes actually carry the corner Peppyvisuals.ai watermark
    clean_corner_keys = {"rep_01.jpg", "rep_02.jpg", "rep_03.jpg", "rep_04.jpg", "rep_06.jpg", "rep_13.jpg"}

    def load_base(name: str) -> np.ndarray:
        path = os.path.join(GEN_DIR, name)
        img = cv2.imread(path)
        if img is None:
            raise FileNotFoundError(f"Missing generated frame: {path}")
        if name in clean_corner_keys:
            ih, iw = img.shape[:2]
            box = (int(iw * 0.76), int(ih * 0.935), int(iw * 0.972), int(ih * 0.990))
            img = inpaint_corner_wm(img, box)
        return fit_cover(img, base_w, base_h)

    bases = {
        k: load_base(f"{k}.jpg")
        for k in [
            "rep_01", "rep_02", "rep_03", "rep_04", "rep_05", "rep_06",
            "rep_07", "rep_08", "rep_10a", "rep_10b", "rep_11", "rep_12", "rep_13",
        ]
    }

    corner_bgr, corner_alpha = build_corner_nirmal_overlay(w, h)
    outro_bgr, outro_alpha = build_outro_nirmal_overlay(w, h)

    rep_specs = [
        (76,   136, "rep_01", "zoom_in",      (170, 225, 255), 1, 0, 0),
        (136,  189, "rep_02", "pan_right",    (230, 175, 255), 2, 0, 0),
        (273,  354, "rep_03", "zoom_in",      (150, 220, 255), 3, 0, 0),
        (354,  408, "rep_04", "pan_left",     (155, 220, 255), 4, 0, 0),
        (408,  450, "rep_05", "shake_in",     (160, 225, 255), 5, 0, 0),
        (450,  498, "rep_06", "zoom_out",     (160, 220, 255), 6, 0, 0),
        (1190, 1278,"rep_07", "zoom_in_hero", (140, 215, 255), 7, 0, 0),
        (1278, 1321,"rep_08", "drift_r",      (150, 195, 255), 8, 0, 0),
        (1358, 1400,"rep_10", "smile_push",   (240, 175, 255), 10, 0, 0),
        (1400, 1448,"rep_11", "pan_left",     (225, 165, 255), 11, 0, 0),
        (1448, 1495,"rep_12", "zoom_in",      (215, 175, 255), 12, 0, 0),
        (1495, 1557,"rep_13", "zoom_out",     (165, 200, 255), 13, 0, 8),
    ]

    particles_map = {
        s[2]: make_particles(s[5], 24 if s[2] in ("rep_07", "rep_10", "rep_12") else 16, w, h)
        for s in rep_specs
    }

    frame_lookup = {}
    for spec in rep_specs:
        for fi in range(spec[0], spec[1]):
            frame_lookup[fi] = spec

    OUTRO_START = 1557
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{w}x{h}", "-r", str(fps),
        "-i", "-",
        "-i", SRC_VIDEO,
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        OUT_VIDEO,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    idx = 0
    while True:
        ret, orig_frame = cap.read()
        if not ret:
            break

        if idx >= OUTRO_START:
            out_frame = replace_outro_frame(orig_frame, outro_bgr, outro_alpha)
        else:
            spec = frame_lookup.get(idx)
            if spec is None:
                cleaned_orig = inpaint_corner_wm(orig_frame, (740, 672, 938, 712))
                if 540 <= idx <= 565:
                    cropped = cleaned_orig[int(h * 0.08):h, int(w * 0.16):w]
                    out_frame = cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LANCZOS4)
                else:
                    out_frame = cleaned_orig
            else:
                sf, ef, key, motion, color_bgr, _, fade_in, fade_out = spec
                dur_f = max(1, ef - sf - 1)
                t = (idx - sf) / dur_f
                t_sec = idx / fps

                if key == "rep_10":
                    fa = render_motion_frame(bases["rep_10a"], t, motion, w, h, idx)
                    fb = render_motion_frame(bases["rep_10b"], t, motion, w, h, idx)
                    if t < 0.35:
                        blend = 0.0
                    elif t > 0.72:
                        blend = 1.0
                    else:
                        blend = ease_in_out_cubic((t - 0.35) / 0.37)
                    rep_frame = cv2.addWeighted(fa, 1.0 - blend, fb, blend, 0.0)
                else:
                    rep_frame = render_motion_frame(bases[key], t, motion, w, h, idx)

                rep_frame = add_ambient_glow(rep_frame, particles_map[key], t_sec, color_bgr, w, h)

                if fade_out > 0 and (ef - 1 - idx) < fade_out:
                    alpha = (ef - idx) / (fade_out + 1)
                    # Blend into cleaned outro frame so no 'peppyvisuals.ai' flashes during dissolve
                    clean_target = replace_outro_frame(orig_frame, outro_bgr, outro_alpha)
                    out_frame = cv2.addWeighted(clean_target, 1.0 - alpha, rep_frame, alpha, 0.0)
                else:
                    out_frame = rep_frame

            # Apply crisp Nirmal.ai bottom-right watermark across all main frames (0..1556)
            out_frame = apply_overlay(out_frame, corner_bgr, corner_alpha)

        proc.stdin.write(out_frame.tobytes())
        idx += 1
        if idx % 300 == 0:
            print(f"  rendered {idx}/{total} frames...", flush=True)

    cap.release()
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed with exit code {rc}")
    print(f"Done! Wrote {idx} frames with Nirmal.ai watermark & outro -> {OUT_VIDEO}")


if __name__ == "__main__":
    main()
