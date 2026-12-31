"""HarfBuzz/RAQM-mandatory Tamil & editorial serif typography utilities."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

PROJECT_DIR = Path(__file__).resolve().parents[1]
FONTS_DIR = PROJECT_DIR / "assets" / "fonts"

# Verified SIL OFL 1.1 Unicode fonts
INSTRUMENT_REGULAR = str(FONTS_DIR / "InstrumentSerif-Regular.ttf")
INSTRUMENT_ITALIC = str(FONTS_DIR / "InstrumentSerif-Italic.ttf")
NOTO_SERIF_TAMIL_BOLD = "/usr/share/fonts/truetype/noto/NotoSerifTamil-Bold.ttf"
NOTO_SERIF_TAMIL_REGULAR = "/usr/share/fonts/truetype/noto/NotoSerifTamil-Regular.ttf"
NOTO_SANS_TAMIL_BOLD = "/usr/share/fonts/truetype/noto/NotoSansTamil-Bold.ttf"
NOTO_SANS_TAMIL_REGULAR = "/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf"
NOTO_SANS_REGULAR = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
NOTO_SANS_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    """Always use RAQM/HarfBuzz so Tamil vowel signs and pulli shape flawlessly."""
    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)


def draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    center_x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    tracking: int = 3,
) -> tuple[int, int]:
    """Draw Latin uppercase kicker text with clean editorial letter-spacing."""
    widths = []
    for ch in text:
        bb = draw.textbbox((0, 0), ch, font=font)
        widths.append(max(4, bb[2] - bb[0]))
    total_w = sum(widths) + tracking * max(0, len(text) - 1)
    x = center_x - total_w / 2.0
    max_h = 0
    for ch, w in zip(text, widths):
        bb = draw.textbbox((0, 0), ch, font=font)
        max_h = max(max_h, bb[3] - bb[1])
        draw.text((x, y), ch, font=font, fill=fill)
        x += w + tracking
    return (total_w, max_h)


def wrap_tamil_lines(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """Word-wrap Tamil text on whitespace boundaries only (never break Unicode clusters)."""
    dummy = ImageDraw.Draw(Image.new("RGBA", (16, 16)))
    words = text.strip().split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        cand = f"{cur} {word}"
        bb = dummy.textbbox((0, 0), cand, font=font)
        if (bb[2] - bb[0]) <= max_width:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def render_mixed_serif_headline(
    markup: str,
    size_px: int,
    color_upright: tuple[int, int, int, int],
    color_italic: tuple[int, int, int, int],
    max_width: int,
    shadow_rgba: tuple[int, int, int, int] | None = None,
) -> Image.Image:
    """
    Render editorial headline like 'First *Martyr.*' mixing Instrument Serif Regular
    and Instrument Serif Italic (matching temp1-temp5 signature style).
    """
    tokens = re.split(r"(\*[^*]+\*)", markup.strip())
    segments = []
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("*") and tok.endswith("*"):
            segments.append((tok[1:-1], True))
        else:
            segments.append((tok, False))

    dummy = ImageDraw.Draw(Image.new("RGBA", (16, 16)))
    sz = size_px
    while sz >= 42:
        f_reg = load_font(INSTRUMENT_REGULAR, sz)
        f_ita = load_font(INSTRUMENT_ITALIC, sz)
        total_w = 0
        advs = []
        max_asc, max_desc = 0, 0
        for txt, is_it in segments:
            f = f_ita if is_it else f_reg
            asc, desc = f.getmetrics()
            max_asc = max(max_asc, asc)
            max_desc = max(max_desc, desc)
            adv = dummy.textlength(txt, font=f)
            advs.append(adv)
            total_w += adv
        if total_w <= max_width:
            break
        sz -= 4

    pad_x, pad_y = 32, 26
    canvas_w = int(total_w) + pad_x * 2
    canvas_h = int(max_asc + max_desc) + pad_y * 2
    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x = float(pad_x)
    baseline_y = pad_y + max_asc
    for (txt, is_it), adv in zip(segments, advs):
        f = f_ita if is_it else f_reg
        col = color_italic if is_it else color_upright
        draw.text((x, baseline_y), txt, font=f, fill=col, anchor="ls")
        x += adv

    if shadow_rgba and shadow_rgba[3] > 0:
        alpha = layer.split()[3]
        sh = Image.new("RGBA", layer.size, (shadow_rgba[0], shadow_rgba[1], shadow_rgba[2], 0))
        sh.putalpha(alpha.point(lambda a: int(a * (shadow_rgba[3] / 255.0))))
        sh = sh.filter(ImageFilter.GaussianBlur(8))
        out = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        out.alpha_composite(sh, (0, 4))
        out.alpha_composite(layer, (0, 0))
        return out
    return layer


def render_tamil_plate(
    text: str,
    font_path: str,
    size_px: int,
    color_rgba: tuple[int, int, int, int],
    max_width: int,
    line_spacing: float = 1.28,
    shadow_rgba: tuple[int, int, int, int] | None = None,
    glow_rgba: tuple[int, int, int, int] | None = None,
    pill_bg_rgba: tuple[int, int, int, int] | None = None,
    min_size: int = 28,
) -> Image.Image:
    """
    Render full HarfBuzz/RAQM-shaped Tamil Unicode text block ONCE into a padded RGBA plate.
    Never clips top/bottom vowel signs (உ, ஊ, இ, ஈ, ெ, ே, ை).
    """
    sz = size_px
    lines: list[str] = []
    font = load_font(font_path, sz)
    while sz >= min_size:
        font = load_font(font_path, sz)
        lines = wrap_tamil_lines(text, font, max_width)
        if len(lines) <= 2:
            break
        sz -= 2

    dummy = ImageDraw.Draw(Image.new("RGBA", (16, 16)))
    line_metrics = []
    block_w = 0
    for ln in lines:
        bb = dummy.textbbox((0, 0), ln, font=font)
        lw = bb[2] - bb[0]
        lh = bb[3] - bb[1]
        line_metrics.append((ln, lw, lh, bb[0], bb[1]))
        block_w = max(block_w, lw)

    asc, desc = font.getmetrics()
    step_y = int((asc + desc) * line_spacing)
    block_h = step_y * max(0, len(lines) - 1) + (asc + desc)
    pad_x = 38 if pill_bg_rgba else 28
    pad_y = 24 if pill_bg_rgba else 22

    cw = int(block_w + pad_x * 2)
    ch = int(block_h + pad_y * 2)
    out = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))

    if pill_bg_rgba and pill_bg_rgba[3] > 0:
        bg = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bg)
        bd.rounded_rectangle([2, 2, cw - 3, ch - 3], radius=24, fill=pill_bg_rgba)
        out.alpha_composite(bg)

    fg = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg)
    y = pad_y
    for ln, lw, _, _, _ in line_metrics:
        x = (cw - lw) / 2.0
        fd.text((x, y + asc), ln, font=font, fill=color_rgba, anchor="ls")
        y += step_y

    if glow_rgba and glow_rgba[3] > 0:
        alpha = fg.split()[3]
        gl = Image.new("RGBA", (cw, ch), (glow_rgba[0], glow_rgba[1], glow_rgba[2], 0))
        gl.putalpha(alpha.point(lambda a: int(a * (glow_rgba[3] / 255.0))))
        gl = gl.filter(ImageFilter.GaussianBlur(10))
        out.alpha_composite(gl)

    if shadow_rgba and shadow_rgba[3] > 0:
        alpha = fg.split()[3]
        sh = Image.new("RGBA", (cw, ch), (shadow_rgba[0], shadow_rgba[1], shadow_rgba[2], 0))
        sh.putalpha(alpha.point(lambda a: int(a * (shadow_rgba[3] / 255.0))))
        sh = sh.filter(ImageFilter.GaussianBlur(5))
        out.alpha_composite(sh, (0, 3))

    out.alpha_composite(fg)
    return out


def render_kicker_pill(
    text: str,
    dot_color: tuple[int, int, int, int],
    bg_color: tuple[int, int, int, int],
    border_color: tuple[int, int, int, int],
    text_color: tuple[int, int, int, int],
    font_size: int = 23,
    tracking: int = 3,
) -> Image.Image:
    """Render the signature editorial pill kicker tag seen in temp3-temp5."""
    font = load_font(NOTO_SANS_BOLD, font_size)
    dummy = ImageDraw.Draw(Image.new("RGBA", (16, 16)))
    widths = [max(4, dummy.textbbox((0, 0), ch, font=font)[2] - dummy.textbbox((0, 0), ch, font=font)[0]) for ch in text]
    tw = sum(widths) + tracking * max(0, len(text) - 1)
    pad_l, pad_r, pad_y = 48, 28, 13
    cw = int(tw + pad_l + pad_r)
    ch = int(font_size + pad_y * 2 + 4)

    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([1, 1, cw - 2, ch - 2], radius=ch // 2, fill=bg_color, outline=border_color, width=2)
    # Supersampled 2x dot for crisp circular anti-aliasing
    dot_layer = Image.new("RGBA", (cw * 2, ch * 2), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dot_layer)
    dr = 12
    dcx, dcy = 52, ch
    dd.ellipse([dcx - dr, dcy - dr, dcx + dr, dcy + dr], fill=dot_color)
    img.alpha_composite(dot_layer.resize((cw, ch), Image.Resampling.LANCZOS))
    # Tracked label
    x = float(pad_l)
    for ch_s, w in zip(text, widths):
        d.text((x, ch / 2.0 + 1), ch_s, font=font, fill=text_color, anchor="lm")
        x += w + tracking
    return img


def composite_plate_animated(
    canvas: Image.Image,
    plate: Image.Image,
    center_x: int,
    center_y: int,
    progress_in: float,
    progress_out: float = 1.0,
    drift_px: int = 16,
    max_blur: float = 6.0,
) -> None:
    """
    Signature smooth blur-to-sharp dissolve + gentle upward lift (matching temp1-temp5)
    applied to an already RAQM-shaped plate so Tamil glyphs are NEVER distorted.
    """
    pin = max(0.0, min(1.0, progress_in))
    pout = max(0.0, min(1.0, progress_out))
    # Ease out cubic
    ein = 1.0 - (1.0 - pin) ** 3
    eout = pout * pout * (3.0 - 2.0 * pout)
    alpha_mult = ein * eout
    if alpha_mult <= 0.01:
        return

    src = plate
    blur_r = (1.0 - ein) * max_blur + (1.0 - eout) * (max_blur * 0.5)
    if blur_r > 0.35:
        src = src.filter(ImageFilter.GaussianBlur(radius=blur_r))

    if alpha_mult < 0.995:
        r, g, b, a = src.split()
        a = a.point(lambda px: int(px * alpha_mult))
        src = Image.merge("RGBA", (r, g, b, a))

    dy = int(round((1.0 - ein) * drift_px - (1.0 - eout) * (drift_px * 0.45)))
    px = int(round(center_x - src.width / 2.0))
    py = int(round(center_y - src.height / 2.0 + dy))
    canvas.alpha_composite(src, (px, py))
