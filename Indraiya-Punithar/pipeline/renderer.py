"""
Indraiya Punithar — Editorial Documentary 9:16 Reel Renderer (1080x1920, 30 FPS)

Faithfully translates the shared visual language analyzed from temp1.mp4–temp5.mp4:
- Alternating Accent dot-grid canvas, Luminous Ivory horizon-mist canvas, and Dark dramatic interlude
- Floating rounded art cards with hairline border, diffuse drop shadow & smooth Ken Burns motion
- Editorial condensed serif upright/italic headlines (Instrument Serif) + tracked kicker pills
- Flawless HarfBuzz/RAQM Unicode Tamil titles & subtitles (Noto Serif Tamil / Noto Sans Tamil)
- Subtle top progress bar, gentle floating bokeh motes, silky cross-dissolve chapter transitions
- Dedicated Opening Preview Poster PNG export + full H.264/AAC -14 LUFS mastered Reel MP4
"""

from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .tamil_text import (
    INSTRUMENT_ITALIC,
    INSTRUMENT_REGULAR,
    NOTO_SANS_BOLD,
    NOTO_SANS_REGULAR,
    NOTO_SANS_TAMIL_BOLD,
    NOTO_SANS_TAMIL_REGULAR,
    NOTO_SERIF_TAMIL_BOLD,
    composite_plate_animated,
    draw_tracked_text,
    hex_to_rgb,
    load_font,
    render_kicker_pill,
    render_mixed_serif_headline,
    render_tamil_plate,
)

W, H = 1080, 1920
FPS = 30


def _ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _make_canvas_bg(mode: str, theme: dict[str, str]) -> Image.Image:
    """Pre-render the three signature reference backdrop modes matching temp1-temp5."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W * 0.5) / (W * 0.55)
    ny = (yy - H * 0.45) / (H * 0.48)
    dist2 = nx * nx + ny * ny

    primary = np.array(hex_to_rgb(theme["primary"]), dtype=np.float32)
    primary_glow = np.array(hex_to_rgb(theme["primary_glow"]), dtype=np.float32)
    primary_dark = np.array(hex_to_rgb(theme["primary_dark"]), dtype=np.float32)
    ivory = np.array(hex_to_rgb(theme["ivory"]), dtype=np.float32)
    accent = np.array(hex_to_rgb(theme["accent"]), dtype=np.float32)

    if mode == "accent":
        # Rich primary color with radial spotlight glow + dark corner vignette (temp1/temp2 opening)
        glow = np.exp(-dist2 * 1.15)[:, :, None]
        vig = np.clip(dist2 * 0.22, 0.0, 0.42)[:, :, None]
        rgb = primary[None, None, :] * (1.0 - glow * 0.72) + primary_glow[None, None, :] * (glow * 0.72)
        rgb = rgb * (1.0 - vig) + primary_dark[None, None, :] * vig
        # Subtle micro halftone dot-grid pattern
        dot_mask = ((xx % 36 < 4) & (yy % 36 < 4)).astype(np.float32)[:, :, None]
        rgb = rgb + (accent[None, None, :] - rgb) * (dot_mask * 0.09)

    elif mode == "dark":
        # Dramatic dark shadow interlude with glowing colored horizon ridge (inspired by temp3_mid)
        sky_t = np.clip(yy / H, 0.0, 1.0)[:, :, None]
        base_dark = np.array([8.0, 10.0, 18.0], dtype=np.float32)
        rgb = base_dark[None, None, :] * (1.0 - sky_t * 0.35) + primary_dark[None, None, :] * (sky_t * 0.35)
        # Soft luminous curved horizon glow at lower third
        ridge = H * (0.76 - 0.06 * np.sin((xx / W) * math.pi))
        below = np.clip((yy - ridge + 260.0) / 360.0, 0.0, 1.0)
        horizon_glow = np.exp(-((yy - ridge) / 210.0) ** 2)
        rgb = rgb + primary_glow[None, None, :] * (horizon_glow[:, :, None] * 0.55)
        rgb = rgb * (1.0 - below[:, :, None] * 0.75) + primary[None, None, :] * (below[:, :, None] * 0.75)
        # Soft heavenly spotlight orb above center
        orb = np.exp(-(((xx - W * 0.5) / 340.0) ** 2 + ((yy - H * 0.42) / 360.0) ** 2))[:, :, None]
        rgb = rgb + accent[None, None, :] * (orb * 0.16)

    else:  # "ivory"
        # Clean luminous ivory canvas + soft rising accent horizon mist along bottom (temp3/temp4/temp5)
        rgb = np.broadcast_to(ivory[None, None, :], (H, W, 3)).copy()
        # Subtle micro dot-grid
        dot_mask = ((xx % 42 < 3) & (yy % 42 < 3)).astype(np.float32)[:, :, None]
        rgb = rgb + (primary[None, None, :] - rgb) * (dot_mask * 0.045)
        # Soft whisper radial aura behind centerpiece card
        aura = np.exp(-(((xx - W * 0.5) / 480.0) ** 2 + ((yy - H * 0.46) / 460.0) ** 2))[:, :, None]
        rgb = rgb + (primary_glow[None, None, :] - rgb) * (aura * 0.045)
        # Rising colored horizon mist wave at bottom edge (signature temp3/temp4/temp5 detail)
        wave = H * (0.955 - 0.025 * np.sin((xx / W) * math.pi * 1.35 + 0.5))
        mist_a = np.clip((yy - (wave - 240.0)) / 270.0, 0.0, 1.0) ** 2.1
        mist_col = primary_glow * 0.65 + primary * 0.35
        rgb = rgb * (1.0 - mist_a[:, :, None] * 0.52) + mist_col[None, None, :] * (mist_a[:, :, None] * 0.52)

    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    return img


def _build_bokeh_particles(count: int, seed: int = 42) -> list[dict[str, float]]:
    rng = np.random.default_rng(seed)
    pts = []
    for _ in range(count):
        pts.append({
            "x0": float(rng.uniform(40, W - 40)),
            "y0": float(rng.uniform(80, H - 80)),
            "r": float(rng.uniform(3.0, 11.0)),
            "vx": float(rng.uniform(-7.0, 7.0)),
            "vy": float(rng.uniform(-18.0, -5.0)),
            "alpha": float(rng.uniform(0.08, 0.28)),
            "phase": float(rng.uniform(0.0, 2 * math.pi)),
        })
    return pts


def _draw_bokeh(canvas: Image.Image, pts: list[dict[str, float]], t_sec: float, color_rgb: tuple[int, int, int]) -> None:
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for p in pts:
        x = (p["x0"] + p["vx"] * t_sec) % W
        y = (p["y0"] + p["vy"] * t_sec) % H
        twinkle = 0.72 + 0.28 * math.sin(t_sec * 1.4 + p["phase"])
        a = int(255 * p["alpha"] * twinkle)
        r = p["r"]
        d.ellipse([x - r, y - r, x + r, y + r], fill=(color_rgb[0], color_rgb[1], color_rgb[2], a))
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=1.8))
    canvas.alpha_composite(overlay)


def _rounded_mask(w: int, h: int, radius: int) -> Image.Image:
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    return mask


def _make_card_shadow(w: int, h: int, radius: int, color_rgb: tuple[int, int, int], alpha: int = 95) -> Image.Image:
    pad = 44
    sh = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(sh)
    d.rounded_rectangle(
        [pad, pad + 14, pad + w - 1, pad + h + 13],
        radius=radius,
        fill=(color_rgb[0], color_rgb[1], color_rgb[2], alpha),
    )
    return sh.filter(ImageFilter.GaussianBlur(radius=22))


def _crop_ken_burns(
    src_img: Image.Image,
    out_w: int,
    out_h: int,
    progress: float,
    zoom_start: float = 1.0,
    zoom_end: float = 1.08,
    pan_x: float = 0.0,
    pan_y: float = -0.02,
    anchor_y: float = 0.35,
    anchor_x: float = 0.50,
) -> Image.Image:
    """Aspect-preserving cover crop with smooth Ken Burns zoom/pan keeping saint faces centered."""
    p = _ease_in_out(progress)
    zoom = zoom_start + (zoom_end - zoom_start) * p
    iw, ih = src_img.size
    base_scale = max(out_w / iw, out_h / ih)
    scale = base_scale * zoom
    crop_w = out_w / scale
    crop_h = out_h / scale

    cx = iw * (anchor_x + pan_x * (p - 0.5))
    cy = ih * (anchor_y + pan_y * (p - 0.5))
    x0 = max(0.0, min(iw - crop_w, cx - crop_w * 0.5))
    y0 = max(0.0, min(ih - crop_h, cy - crop_h * 0.5))
    return src_img.crop((x0, y0, x0 + crop_w, y0 + crop_h)).resize((out_w, out_h), Image.Resampling.LANCZOS)


def render_poster_frame(
    meta: dict[str, Any],
    theme: dict[str, str],
    portrait_img: Image.Image,
    is_closing: bool = False,
    ken_burns_p: float = 0.0,
    is_preview: bool = False,
) -> Image.Image:
    """
    Build the fixed signature Opening Preview Poster (Scene 1) and Closing Poster (Scene 6).
    Layout strictly matches requirements:
      - Large framed saint portrait (main upper-center area, face never overlapped)
      - Saint's Name below portrait
      - Birth Year – Death Year below name (blank if unknown; never fabricated)
      - Preview image ONLY (is_preview=True): 'INDRAIYA PUNITHAR' (ALL CAPS English, no Tamil title)
      - Video Scene 1 & Scene 6 (is_preview=False): 'இன்றைய புனிதர்' (Tamil)
    """
    canvas = _make_canvas_bg("accent", theme)
    accent_rgb = hex_to_rgb(theme["accent"])
    accent_soft_rgb = hex_to_rgb(theme["accent_soft"])
    ivory_rgb = hex_to_rgb(theme["ivory"])
    primary_dark_rgb = hex_to_rgb(theme["primary_dark"])

    # Soft radiant halo behind portrait card
    halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    hd.ellipse([W // 2 - 440, 210, W // 2 + 440, 1180], fill=(*accent_rgb, 42))
    halo = halo.filter(ImageFilter.GaussianBlur(70))
    canvas.alpha_composite(halo)

    d = ImageDraw.Draw(canvas)

    # Top pill badge
    top_label = meta.get("closing_badge", "INDRAIYA PUNITHAR") if is_closing else meta.get("feast_badge", "FEAST DAY")
    pill = render_kicker_pill(
        top_label,
        dot_color=(*accent_rgb, 255),
        bg_color=(*primary_dark_rgb, 155),
        border_color=(*accent_rgb, 120),
        text_color=(*ivory_rgb, 240),
        font_size=22,
        tracking=4,
    )
    canvas.alpha_composite(pill, ((W - pill.width) // 2, 108))

    # Main portrait card frame
    card_w, card_h, card_r = 740, 960, 38
    card_x = (W - card_w) // 2
    card_y = 204
    sh = _make_card_shadow(card_w, card_h, card_r, primary_dark_rgb, alpha=140)
    canvas.alpha_composite(sh, (card_x - 44, card_y - 44))

    cropped = _crop_ken_burns(
        portrait_img,
        card_w,
        card_h,
        progress=ken_burns_p,
        zoom_start=1.0,
        zoom_end=1.05,
        pan_y=-0.015,
        anchor_y=0.38,
        anchor_x=0.50,
    ).convert("RGBA")
    mask = _rounded_mask(card_w, card_h, card_r)
    card_rgba = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    card_rgba.paste(cropped, (0, 0), mask)
    canvas.alpha_composite(card_rgba, (card_x, card_y))

    # Delicate double sacred gold border around portrait
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(
        [card_x, card_y, card_x + card_w - 1, card_y + card_h - 1],
        radius=card_r,
        outline=(*accent_rgb, 200),
        width=4,
    )
    d.rounded_rectangle(
        [card_x - 12, card_y - 12, card_x + card_w + 11, card_y + card_h + 11],
        radius=card_r + 10,
        outline=(*accent_soft_rgb, 75),
        width=2,
    )

    # Saint Name (English editorial condensed serif) & verified years (leave completely blank if unknown)
    raw_years = (meta.get("years_display") or "").strip()
    if any(tok in raw_years.lower() for tok in ("unknown", "n/a", "?", "tbd")):
        years = ""
    else:
        years = raw_years

    name_size = 108
    saint_name = meta["saint_name_en"]
    name_font = load_font(INSTRUMENT_REGULAR, name_size)
    while name_size > 64 and d.textlength(saint_name, font=name_font) > 900:
        name_size -= 4
        name_font = load_font(INSTRUMENT_REGULAR, name_size)
    if years:
        name_y = 1265
        div_y = 1408
        role_y = 1456
        cta_y = 1458
        follow_y = 1592
    else:
        # Balanced centered spacing when no year is shown (zero awkward gap)
        name_y = 1298
        div_y = 1392
        role_y = 1442
        cta_y = 1446
        follow_y = 1582

    d.text((W // 2, name_y), saint_name, font=name_font, fill=(*ivory_rgb, 255), anchor="mm")

    if years:
        y_font = load_font(NOTO_SANS_REGULAR, 30)
        d.text((W // 2, 1344), years, font=y_font, fill=(*accent_soft_rgb, 235), anchor="mm")

    # Subtle gold divider ornament
    d.line([(W // 2 - 170, div_y), (W // 2 - 22, div_y)], fill=(*accent_rgb, 145), width=2)
    d.line([(W // 2 + 22, div_y), (W // 2 + 170, div_y)], fill=(*accent_rgb, 145), width=2)
    # Small diamond cross center
    d.polygon(
        [(W // 2, div_y - 9), (W // 2 + 9, div_y), (W // 2, div_y + 9), (W // 2 - 9, div_y)],
        fill=(*accent_rgb, 220),
    )

    if is_closing:
        cta_plate = render_tamil_plate(
            meta.get("closing_cta_tamil", "தினமும் ஒரு புனிதரை அறிய பின்தொடருங்கள்"),
            NOTO_SANS_TAMIL_REGULAR,
            34,
            (*ivory_rgb, 238),
            max_width=860,
            pill_bg_rgba=(*primary_dark_rgb, 120),
        )
        canvas.alpha_composite(cta_plate, ((W - cta_plate.width) // 2, cta_y))
        # English follow line
        sub_f = load_font(NOTO_SANS_BOLD, 22)
        draw_tracked_text(
            d, W // 2, follow_y, "FOLLOW FOR DAILY CATHOLIC SAINT STORIES", sub_f, (*accent_soft_rgb, 225), tracking=3
        )
    else:
        # Subtitle role label on opening poster (e.g. FIRST CHRISTIAN MARTYR)
        role_text = meta.get("role_en", "")
        if role_text:
            r_font = load_font(NOTO_SANS_BOLD, 23)
            draw_tracked_text(d, W // 2, role_y, role_text, r_font, (*accent_soft_rgb, 220), tracking=4)

    # Bottom Centre title:
    #   - Preview image ONLY (is_preview=True): 'Indraiya Punithar' (English, Tamil title removed)
    #   - Video Scene 1 & Scene 6 (is_preview=False): exact Tamil 'இன்றைய புனிதர்'
    if is_preview:
        en_title_text = (meta.get("preview_title_en") or "INDRAIYA PUNITHAR").strip().upper()
        font_sz = 96
        en_title_font = load_font(INSTRUMENT_REGULAR, font_sz)
        # Keep generous horizontal safe margins for all-caps display text
        while font_sz > 60:
            bbox = en_title_font.getbbox(en_title_text)
            if (bbox[2] - bbox[0]) <= 920:
                break
            font_sz -= 2
            en_title_font = load_font(INSTRUMENT_REGULAR, font_sz)
        glow_layer = Image.new("RGBA", (W, 200), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_layer)
        gd.text((W // 2, 95), en_title_text, font=en_title_font, fill=(*accent_rgb, 110), anchor="mm")
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=14))
        canvas.alpha_composite(glow_layer, (0, 1612))
        d = ImageDraw.Draw(canvas)
        d.text((W // 2 + 2, 1710), en_title_text, font=en_title_font, fill=(*primary_dark_rgb, 195), anchor="mm")
        d.text((W // 2, 1707), en_title_text, font=en_title_font, fill=(*ivory_rgb, 255), anchor="mm")
    else:
        title_plate = render_tamil_plate(
            "இன்றைய புனிதர்",
            NOTO_SERIF_TAMIL_BOLD,
            82,
            (*ivory_rgb, 255),
            max_width=940,
            glow_rgba=(*accent_rgb, 95),
            shadow_rgba=(*primary_dark_rgb, 190),
        )
        canvas.alpha_composite(title_plate, ((W - title_plate.width) // 2, 1656))

    # Theme micro-label at very bottom (tasteful, unobtrusive)
    if not is_closing:
        p_font = load_font(INSTRUMENT_ITALIC, 34)
        d.text((W // 2, 1828), "Daily Catholic Saint Stories", font=p_font, fill=(*accent_soft_rgb, 180), anchor="mm")

    return canvas


def _render_editorial_scene(
    scene: dict[str, Any],
    scene_img: Image.Image,
    bg_canvas: Image.Image,
    theme: dict[str, str],
    local_t: float,
    scene_dur: float,
    bokeh_pts: list[dict[str, float]],
    plates_cache: dict[str, Image.Image],
) -> Image.Image:
    mode = scene.get("canvas_mode", "ivory")
    canvas = bg_canvas.copy()
    is_dark_bg = mode in ("accent", "dark")

    accent_rgb = hex_to_rgb(theme["accent"])
    primary_rgb = hex_to_rgb(theme["primary"])
    ivory_rgb = hex_to_rgb(theme["ivory"])
    ink_rgb = hex_to_rgb(theme["ink"])
    primary_dark_rgb = hex_to_rgb(theme["primary_dark"])

    # Gentle drifting bokeh particles
    bokeh_col = accent_rgb if is_dark_bg else primary_rgb
    _draw_bokeh(canvas, bokeh_pts, local_t, bokeh_col)

    progress = max(0.0, min(1.0, local_t / max(0.1, scene_dur)))
    in_p = min(1.0, local_t / 0.52)
    out_p = min(1.0, max(0.0, (scene_dur - local_t) / 0.42))

    # Kicker pill at top
    if "kicker" in plates_cache:
        composite_plate_animated(canvas, plates_cache["kicker"], W // 2, 148, in_p, out_p, drift_px=12, max_blur=3.0)

    # Editorial Hero Word (mixed upright/italic Instrument Serif)
    if "hero" in plates_cache:
        hero_in = min(1.0, max(0.0, (local_t - 0.08) / 0.58))
        composite_plate_animated(canvas, plates_cache["hero"], W // 2, 268, hero_in, out_p, drift_px=18, max_blur=5.5)

    # Main floating rounded editorial artwork card
    card_w, card_h, card_r = 860, 990, 36
    card_x = (W - card_w) // 2
    card_y = 398

    # Gentle depth float
    float_dy = int(round((1.0 - _ease_in_out(in_p)) * 24 - 10.0 * (progress - 0.5)))
    sh_col = (0, 0, 0) if mode == "dark" else primary_dark_rgb
    sh_alpha = 155 if is_dark_bg else 58
    sh = _make_card_shadow(card_w, card_h, card_r, sh_col, alpha=sh_alpha)
    canvas.alpha_composite(sh, (card_x - 44, card_y + float_dy - 44))

    cropped = _crop_ken_burns(
        scene_img,
        card_w,
        card_h,
        progress=progress,
        zoom_start=float(scene.get("zoom_start", 1.0)),
        zoom_end=float(scene.get("zoom_end", 1.09)),
        pan_x=float(scene.get("pan_x", 0.0)),
        pan_y=float(scene.get("pan_y", -0.025)),
        anchor_x=float(scene.get("anchor_x", 0.50)),
        anchor_y=float(scene.get("anchor_y", 0.42)),
    ).convert("RGBA")

    # Subtle cinematic vignette inside the painting frame on dark dramatic scene
    if mode == "dark":
        vig = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
        vd = ImageDraw.Draw(vig)
        vd.rectangle([0, card_h - 190, card_w, card_h], fill=(*primary_dark_rgb, 95))
        vig = vig.filter(ImageFilter.GaussianBlur(40))
        cropped.alpha_composite(vig)

    mask = _rounded_mask(card_w, card_h, card_r)
    card_rgba = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    card_rgba.paste(cropped, (0, 0), mask)
    canvas.alpha_composite(card_rgba, (card_x, card_y + float_dy))

    # Crisp frame outline matching reference cards
    border_col = (*accent_rgb, 185) if is_dark_bg else (*primary_rgb, 55)
    bd = ImageDraw.Draw(canvas)
    bd.rounded_rectangle(
        [card_x, card_y + float_dy, card_x + card_w - 1, card_y + card_h + float_dy - 1],
        radius=card_r,
        outline=border_col,
        width=3,
    )

    # Small optional artwork attribution / caption chip below frame
    if "caption" in plates_cache:
        composite_plate_animated(
            canvas, plates_cache["caption"], W // 2, card_y + card_h + float_dy + 42, in_p, out_p, drift_px=8, max_blur=2.0
        )

    return canvas


def _draw_progress_bar(canvas: Image.Image, overall_p: float, theme: dict[str, str], is_dark_bg: bool) -> None:
    d = ImageDraw.Draw(canvas)
    bar_h = 8
    track_col = (255, 255, 255, 42) if is_dark_bg else (*hex_to_rgb(theme["primary"]), 30)
    fill_col = (*hex_to_rgb(theme["accent"]), 245) if is_dark_bg else (*hex_to_rgb(theme["primary"]), 240)
    d.rectangle([0, 0, W, bar_h], fill=track_col)
    fill_w = int(round(W * max(0.0, min(1.0, overall_p))))
    if fill_w > 0:
        d.rectangle([0, 0, fill_w, bar_h], fill=fill_col)


def render_reel(
    config: dict[str, Any],
    theme: dict[str, str],
    narration_wav: Path,
    music_wav: Path,
    timing_data: dict[str, Any],
    out_mp4: Path,
    out_preview_png: Path,
    assets_root: Path,
) -> dict[str, Any]:
    """Render full 1080x1920 30 FPS H.264/AAC MP4 + standalone opening preview PNG."""
    scenes = config["scenes"]
    scene_timings = timing_data["scene_timings"]
    subtitle_cues = timing_data["subtitle_cues"]
    total_dur = float(timing_data["duration_sec"])
    total_frames = int(round(total_dur * FPS))

    # Load all scene images once
    scene_imgs: list[Image.Image] = []
    for sc in scenes:
        img_path = assets_root / sc["image"]
        scene_imgs.append(Image.open(img_path).convert("RGB"))

    # Export standalone Opening Preview Poster PNG ('Indraiya Punithar' in English ONLY — no Tamil title on preview image)
    preview_img = render_poster_frame(
        config["meta"], theme, scene_imgs[0], is_closing=False, ken_burns_p=0.15, is_preview=True
    )
    out_preview_png.parent.mkdir(parents=True, exist_ok=True)
    preview_img.convert("RGB").save(out_preview_png, quality=96)

    # Pre-render background canvases for each mode
    bgs = {
        "accent": _make_canvas_bg("accent", theme),
        "ivory": _make_canvas_bg("ivory", theme),
        "dark": _make_canvas_bg("dark", theme),
    }
    bokeh_pts = _build_bokeh_particles(20, seed=77)

    # Pre-compute shadows and masks ONCE (major speedup vs blurring every frame)
    card_w, card_h, card_r = 860, 990, 36
    card_mask = _rounded_mask(card_w, card_h, card_r)
    card_shadows = {
        "accent": _make_card_shadow(card_w, card_h, card_r, hex_to_rgb(theme["primary_dark"]), alpha=155),
        "ivory": _make_card_shadow(card_w, card_h, card_r, hex_to_rgb(theme["primary_dark"]), alpha=58),
        "dark": _make_card_shadow(card_w, card_h, card_r, (0, 0, 0), alpha=165),
    }
    dark_vig = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    ImageDraw.Draw(dark_vig).rectangle(
        [0, card_h - 190, card_w, card_h], fill=(*hex_to_rgb(theme["primary_dark"]), 95)
    )
    dark_vig = dark_vig.filter(ImageFilter.GaussianBlur(40))

    # Pre-render static opening & closing poster canvases (fast subtle zoom on portrait only)
    opening_poster_base = render_poster_frame(config["meta"], theme, scene_imgs[0], is_closing=False, ken_burns_p=0.15)
    closing_poster_base = render_poster_frame(config["meta"], theme, scene_imgs[-1], is_closing=True, ken_burns_p=0.15)

    # Pre-render static scene text plates (kicker, hero, artwork caption)
    primary_rgb = hex_to_rgb(theme["primary"])
    accent_rgb = hex_to_rgb(theme["accent"])
    accent_soft_rgb = hex_to_rgb(theme["accent_soft"])
    ivory_rgb = hex_to_rgb(theme["ivory"])
    ink_rgb = hex_to_rgb(theme["ink"])
    muted_rgb = hex_to_rgb(theme["muted"])
    primary_dark_rgb = hex_to_rgb(theme["primary_dark"])

    scene_plates: list[dict[str, Image.Image]] = []
    for sc in scenes:
        plates: dict[str, Image.Image] = {}
        mode = sc.get("canvas_mode", "ivory")
        is_dark_bg = mode in ("accent", "dark")
        if sc.get("kicker"):
            plates["kicker"] = render_kicker_pill(
                sc["kicker"],
                dot_color=(*accent_rgb, 255) if is_dark_bg else (*primary_rgb, 255),
                bg_color=(*primary_dark_rgb, 145) if is_dark_bg else (255, 255, 255, 235),
                border_color=(*accent_rgb, 115) if is_dark_bg else (*primary_rgb, 55),
                text_color=(*ivory_rgb, 240) if is_dark_bg else (*primary_rgb, 245),
            )
        if sc.get("hero_en"):
            plates["hero"] = render_mixed_serif_headline(
                sc["hero_en"],
                size_px=116,
                color_upright=(*ivory_rgb, 255) if is_dark_bg else (*ink_rgb, 255),
                color_italic=(*accent_soft_rgb, 255) if is_dark_bg else (*primary_rgb, 255),
                max_width=920,
                shadow_rgba=(*primary_dark_rgb, 150) if is_dark_bg else None,
            )
        # Per user rule: NEVER display image source/credit/'Public Domain' text on video frames
        if config.get("meta", {}).get("show_image_credits", False) and sc.get("caption_en"):
            cap_f = load_font(NOTO_SANS_REGULAR, 22)
            cap_img = Image.new("RGBA", (900, 44), (0, 0, 0, 0))
            cd = ImageDraw.Draw(cap_img)
            col = (*accent_soft_rgb, 195) if is_dark_bg else (*muted_rgb, 210)
            cd.text((450, 22), sc["caption_en"], font=cap_f, fill=col, anchor="mm")
            plates["caption"] = cap_img
        scene_plates.append(plates)

    # Pre-render RAQM-shaped Tamil subtitle plates (per cue)
    sub_plates: list[Image.Image] = []
    for cue in subtitle_cues:
        s_idx = cue["scene_index"]
        sc_type = scenes[s_idx].get("type", "editorial")
        mode = scenes[s_idx].get("canvas_mode", "ivory")
        is_dark_bg = mode in ("accent", "dark")
        if sc_type in ("opening_poster", "closing_poster"):
            sub_plates.append(Image.new("RGBA", (1, 1), (0, 0, 0, 0)))
            continue
        if is_dark_bg:
            plate = render_tamil_plate(
                cue["text"],
                NOTO_SANS_TAMIL_BOLD,
                46,
                (*ivory_rgb, 255),
                max_width=900,
                shadow_rgba=(0, 0, 0, 175),
                pill_bg_rgba=(*primary_dark_rgb, 145),
            )
        else:
            plate = render_tamil_plate(
                cue["text"],
                NOTO_SANS_TAMIL_BOLD,
                46,
                (*ink_rgb, 255),
                max_width=900,
                pill_bg_rgba=(255, 255, 255, 220),
            )
        sub_plates.append(plate)

    # Mix studio-warmed narration + gently carved slow unique acoustic background music (-14 LUFS)
    mixed_audio = out_mp4.parent / f".{out_mp4.stem}_mixed.wav"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    fade_out_start = max(1.0, total_dur - 2.8)
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(narration_wav),
            "-i", str(music_wav),
            "-filter_complex",
            "[0:a]highpass=f=85,"
            "equalizer=f=170:t=q:w=1.1:g=2.0,"
            "equalizer=f=2400:t=q:w=1.4:g=-1.2,"
            "equalizer=f=4800:t=q:w=1.2:g=1.8,"
            "acompressor=threshold=-20dB:ratio=2.2:attack=15:release=180:makeup=2dB,"
            "asplit=2[vo_sc][vo_mix];"
            f"[1:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,"
            "highpass=f=70,lowpass=f=8500,"
            "equalizer=f=2100:t=q:w=1.2:g=-4.0,"
            "volume=0.14,"
            "afade=t=in:st=0:d=2.0,"
            f"afade=t=out:st={fade_out_start:.3f}:d=2.8[bg];"
            "[bg][vo_sc]sidechaincompress=threshold=0.025:ratio=6:attack=35:release=420[bg_duck];"
            "[vo_mix][bg_duck]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
            "loudnorm=I=-14.0:TP=-1.2:LRA=8.5,alimiter=limit=0.90:level=disabled[aout]",
            "-map", "[aout]",
            "-ar", "48000", "-ac", "2",
            str(mixed_audio),
        ],
        check=True,
    )

    # Direct raw RGB24 pipe into FFmpeg H.264 encoder
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}",
        "-r", str(FPS),
        "-i", "-",
        "-i", str(mixed_audio),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "17",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    xfade_sec = 0.42
    p_card_w, p_card_h, p_card_r = 740, 960, 38
    p_card_x, p_card_y = (W - p_card_w) // 2, 204
    p_mask = _rounded_mask(p_card_w, p_card_h, p_card_r)

    def _render_single_scene(idx: int, t_global: float) -> Image.Image:
        sc = scenes[idx]
        st = scene_timings[idx]
        local_t = t_global - st["start_sec"]
        dur = max(0.1, st["duration_sec"])
        progress = max(0.0, min(1.0, local_t / dur))
        sc_type = sc.get("type", "editorial")

        if sc_type in ("opening_poster", "closing_poster"):
            base = (opening_poster_base if sc_type == "opening_poster" else closing_poster_base).copy()
            # Subtle alive Ken Burns drift inside the portrait frame (zero re-blur cost!)
            cropped = _crop_ken_burns(
                scene_imgs[idx], p_card_w, p_card_h, progress=progress,
                zoom_start=1.0, zoom_end=1.055, pan_y=-0.015, anchor_y=0.38, anchor_x=0.50,
            ).convert("RGBA")
            card_rgba = Image.new("RGBA", (p_card_w, p_card_h), (0, 0, 0, 0))
            card_rgba.paste(cropped, (0, 0), p_mask)
            base.alpha_composite(card_rgba, (p_card_x, p_card_y))
            pd = ImageDraw.Draw(base)
            pd.rounded_rectangle(
                [p_card_x, p_card_y, p_card_x + p_card_w - 1, p_card_y + p_card_h - 1],
                radius=p_card_r, outline=(*accent_rgb, 200), width=4,
            )
            _draw_bokeh(base, bokeh_pts, local_t, accent_rgb)
            return base

        mode = sc.get("canvas_mode", "ivory")
        canvas = bgs[mode].copy()
        is_dark_bg = mode in ("accent", "dark")
        _draw_bokeh(canvas, bokeh_pts, local_t, accent_rgb if is_dark_bg else primary_rgb)

        in_p = min(1.0, local_t / 0.50)
        out_p = min(1.0, max(0.0, (dur - local_t) / 0.40))
        plates = scene_plates[idx]

        if "kicker" in plates:
            composite_plate_animated(canvas, plates["kicker"], W // 2, 148, in_p, out_p, drift_px=12, max_blur=3.0)
        if "hero" in plates:
            hero_in = min(1.0, max(0.0, (local_t - 0.08) / 0.54))
            composite_plate_animated(canvas, plates["hero"], W // 2, 268, hero_in, out_p, drift_px=18, max_blur=5.0)

        card_x = (W - card_w) // 2
        card_y = 398
        float_dy = int(round((1.0 - _ease_in_out(in_p)) * 22 - 10.0 * (progress - 0.5)))
        canvas.alpha_composite(card_shadows[mode], (card_x - 44, card_y + float_dy - 44))

        cropped = _crop_ken_burns(
            scene_imgs[idx], card_w, card_h, progress=progress,
            zoom_start=float(sc.get("zoom_start", 1.0)),
            zoom_end=float(sc.get("zoom_end", 1.09)),
            pan_x=float(sc.get("pan_x", 0.0)),
            pan_y=float(sc.get("pan_y", -0.025)),
            anchor_x=float(sc.get("anchor_x", 0.50)),
            anchor_y=float(sc.get("anchor_y", 0.42)),
        ).convert("RGBA")
        if mode == "dark":
            cropped.alpha_composite(dark_vig)
        card_rgba = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
        card_rgba.paste(cropped, (0, 0), card_mask)
        canvas.alpha_composite(card_rgba, (card_x, card_y + float_dy))

        border_col = (*accent_rgb, 185) if is_dark_bg else (*primary_rgb, 55)
        ImageDraw.Draw(canvas).rounded_rectangle(
            [card_x, card_y + float_dy, card_x + card_w - 1, card_y + card_h + float_dy - 1],
            radius=card_r, outline=border_col, width=3,
        )
        if "caption" in plates:
            composite_plate_animated(
                canvas, plates["caption"], W // 2, card_y + card_h + float_dy + 42, in_p, out_p, drift_px=8, max_blur=2.0
            )
        return canvas

    for f_idx in range(total_frames):
        t = f_idx / float(FPS)
        # Identify active scene
        cur_idx = len(scene_timings) - 1
        for i, st in enumerate(scene_timings):
            if st["start_sec"] <= t < st["end_sec"]:
                cur_idx = i
                break

        frame = _render_single_scene(cur_idx, t)
        cur_st = scene_timings[cur_idx]

        # Smooth cross-dissolve transition into next scene
        if cur_idx > 0 and (t - cur_st["start_sec"]) < xfade_sec:
            prev_frame = _render_single_scene(cur_idx - 1, t)
            blend = _ease_in_out((t - cur_st["start_sec"]) / xfade_sec)
            frame = Image.blend(prev_frame, frame, blend)

        # Render active Tamil subtitle in lower safe zone (y=1635px ≈ 85%)
        for c_idx, cue in enumerate(subtitle_cues):
            if cue["start_sec"] - 0.08 <= t <= cue["end_sec"] + 0.12:
                plate = sub_plates[c_idx]
                if plate.width > 10:
                    cin = (t - (cue["start_sec"] - 0.08)) / 0.28
                    cout = ((cue["end_sec"] + 0.12) - t) / 0.22
                    composite_plate_animated(frame, plate, W // 2, 1618, cin, cout, drift_px=12, max_blur=4.0)
                break

        # Top progress bar
        is_dark_now = scenes[cur_idx].get("canvas_mode", "accent") in ("accent", "dark")
        _draw_progress_bar(frame, t / max(0.1, total_dur), theme, is_dark_now)

        proc.stdin.write(frame.convert("RGB").tobytes())

    proc.stdin.close()
    rc = proc.wait()
    if mixed_audio.exists():
        mixed_audio.unlink()
    if rc != 0:
        raise RuntimeError(f"FFmpeg encode failed with return code {rc}")

    return {
        "output_mp4": str(out_mp4),
        "preview_png": str(out_preview_png),
        "duration_sec": total_dur,
        "frames": total_frames,
        "resolution": f"{W}x{H}",
        "fps": FPS,
    }
