#!/usr/bin/env python3
"""Animated ASS subtitle & kinetic typography generator supporting Tamil and English."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.config.paths import CACHE_DIR  # noqa: E402
from Scripts.config.reels_presets import REELS_FINAL_SAFE_ZONE, SafeZone  # noqa: E402

DEFAULT_LYRICS_JSON = CACHE_DIR / "lyrics.json"
DEFAULT_TIMELINE_JSON = CACHE_DIR / "timeline.json"
DEFAULT_ASS_OUTPUT = CACHE_DIR / "subtitles.ass"

TAMIL_CHAR_RE = re.compile(r"[\u0B80-\u0BFF]")


def hex_to_ass_color(hex_color: str, alpha_hex: str = "00") -> str:
    """Convert #RRGGBB CSS hex into ASS &HAABBGGRR format."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6 or not all(c in "0123456789abcdefABCDEF" for c in cleaned):
        raise ValueError(f"Invalid hex color '{hex_color}'; expected #RRGGBB")
    r, g, b = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    return f"&H{alpha_hex.upper()}{b.upper()}{g.upper()}{r.upper()}"


def format_ass_timestamp(seconds: float) -> str:
    """Format seconds into ASS H:MM:SS.CC timestamp."""
    s = max(0.0, float(seconds))
    total_cs = int(round(s * 100.0))
    cs = total_cs % 100
    total_sec = total_cs // 100
    sec = total_sec % 60
    total_min = total_sec // 60
    mins = total_min % 60
    hrs = total_min // 60
    return f"{hrs}:{mins:02d}:{sec:02d}.{cs:02d}"


def resolve_unicode_font(
    lyrics_data: dict[str, Any],
    requested_font: str | None = None,
    language: str = "auto",
) -> str:
    """Select Tamil-capable or English bold font based on script and installed system fonts."""
    if requested_font and requested_font.strip():
        return requested_font.strip()

    all_text = " ".join(str(seg.get("text") or "") for seg in (lyrics_data.get("segments") or []))
    has_tamil = language == "ta" or lyrics_data.get("language") == "ta" or bool(TAMIL_CHAR_RE.search(all_text))
    preferred = "Noto Sans Tamil" if has_tamil else "Lato"

    fc_match = shutil.which("fc-match")
    if fc_match:
        proc = subprocess.run([fc_match, "-f", "%{family[0]}", preferred], capture_output=True, text=True, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    return preferred


def _get_subject_y_for_interval(
    timeline_data: dict[str, Any] | None,
    start_sec: float,
    end_sec: float,
    canvas_height: int,
) -> int | None:
    if not timeline_data:
        return None
    mid = (start_sec + end_sec) * 0.5
    scale_y = canvas_height / 1920.0
    for seg in timeline_data.get("segments") or []:
        if float(seg.get("beat_start_sec", 0.0)) <= mid <= float(seg.get("beat_end_sec", 0.0)):
            crop = seg.get("crop") or {}
            final_crop = crop.get("final_1080x1920") or {}
            subj_y = final_crop.get("subject_y_px")
            if subj_y is not None:
                return int(round(float(subj_y) * scale_y))
    return None


def _choose_segment_placement(
    position_mode: str,
    safe_zone: SafeZone,
    subject_y_px: int | None,
) -> tuple[int, int, int]:
    """Return (alignment_an, x, y) inside Reels safe zone avoiding subject overlap."""
    cx = safe_zone.center_x
    bottom_y = safe_zone.y + safe_zone.height - max(24, int(round(safe_zone.height * 0.05)))
    top_y = safe_zone.y + max(30, int(round(safe_zone.height * 0.06)))
    center_y = safe_zone.center_y

    if position_mode == "top":
        return 8, cx, top_y
    if position_mode == "center":
        return 5, cx, center_y
    if position_mode == "bottom":
        return 2, cx, bottom_y

    # Auto mode: place in lower third unless subject occupies the lower subtitle band
    sub_band = safe_zone.subtitle_band()
    if subject_y_px is not None and (sub_band["y"] - 40) <= subject_y_px <= (sub_band["y"] + sub_band["height"] + 40):
        return 8, cx, top_y
    return 2, cx, bottom_y


def _escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _build_karaoke_body(seg: dict[str, Any]) -> str:
    words = seg.get("words") or []
    if not words:
        return _escape_ass_text(str(seg.get("text") or "").strip())

    parts: list[str] = []
    seg_start = float(seg.get("start_sec") or 0.0)
    cursor = seg_start

    for idx, w in enumerate(words):
        w_text = _escape_ass_text(str(w.get("word") or "").strip())
        if not w_text:
            continue
        w_st = float(w.get("start_sec") or cursor)
        w_en = float(w.get("end_sec") or (w_st + 0.2))
        gap_cs = int(round(max(0.0, w_st - cursor) * 100.0))
        if gap_cs > 0:
            parts.append(f"{{\\k{gap_cs}}}")
        dur_cs = max(5, int(round(max(0.05, w_en - w_st) * 100.0)))
        suffix = " " if idx < len(words) - 1 else ""
        parts.append(f"{{\\kf{dur_cs}}}{w_text}{suffix}")
        cursor = max(cursor, w_en)
    return "".join(parts)


def generate_ass_subtitles(
    lyrics_path: str | Path = DEFAULT_LYRICS_JSON,
    timeline_path: str | Path | None = DEFAULT_TIMELINE_JSON,
    output_path: str | Path = DEFAULT_ASS_OUTPUT,
    canvas_width: int = 1080,
    canvas_height: int = 1920,
    font_family: str | None = None,
    font_size: int = 64,
    primary_color: str = "#FFFFFF",
    highlight_color: str = "#FFD400",
    outline_color: str = "#000000",
    glow_color: str = "#00E5FF",
    animation_style: str = "karaoke_pop",
    position: str = "auto",
    language: str = "auto",
    fade_in_ms: int = 150,
    fade_out_ms: int = 130,
) -> dict[str, Any]:
    """Generate an animated ASS subtitle file from lyrics.json respecting Reels safe zones."""
    l_path = Path(lyrics_path).expanduser().resolve()
    if not l_path.is_file():
        raise FileNotFoundError(f"lyrics.json not found: {l_path}")
    lyrics_data = json.loads(l_path.read_text(encoding="utf-8"))

    timeline_data: dict[str, Any] | None = None
    if timeline_path is not None:
        t_path = Path(timeline_path).expanduser().resolve()
        if t_path.is_file():
            timeline_data = json.loads(t_path.read_text(encoding="utf-8"))

    scale_factor = canvas_height / float(REELS_FINAL_SAFE_ZONE.canvas_height)
    safe_zone = (
        REELS_FINAL_SAFE_ZONE
        if (canvas_width == 1080 and canvas_height == 1920)
        else REELS_FINAL_SAFE_ZONE.scaled(scale_factor)
    )

    resolved_font = resolve_unicode_font(lyrics_data, requested_font=font_family, language=language)
    scaled_font_size = max(18, int(round(font_size * scale_factor)))
    outline_px = max(2, int(round(3.5 * scale_factor)))
    glow_outline_px = max(4, int(round(9.0 * scale_factor)))
    shadow_px = max(1, int(round(2.5 * scale_factor)))

    # Note ASS karaoke convention: PrimaryColour is highlighted active color, SecondaryColour is upcoming color
    ass_highlight = hex_to_ass_color(highlight_color, "00")
    ass_primary = hex_to_ass_color(primary_color, "00")
    ass_outline = hex_to_ass_color(outline_color, "00")
    ass_shadow = "&H80000000"
    ass_glow = hex_to_ass_color(glow_color, "55")

    header = "\n".join(
        [
            "[Script Info]",
            "Title: Viral Reel Studio Animated Subtitles",
            "ScriptType: v4.00+",
            f"PlayResX: {canvas_width}",
            f"PlayResY: {canvas_height}",
            "WrapStyle: 2",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
            "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            (
                f"Style: KaraokeMain,{resolved_font},{scaled_font_size},{ass_highlight},{ass_primary},"
                f"{ass_outline},{ass_shadow},-1,0,0,0,100,100,0,0,1,{outline_px},{shadow_px},2,"
                f"{safe_zone.margin_left},{safe_zone.margin_right},{safe_zone.margin_bottom},1"
            ),
            (
                f"Style: KaraokeGlow,{resolved_font},{scaled_font_size},&HFF000000,&HFF000000,"
                f"{ass_glow},&H00000000,-1,0,0,0,100,100,0,0,1,{glow_outline_px},0,2,"
                f"{safe_zone.margin_left},{safe_zone.margin_right},{safe_zone.margin_bottom},1"
            ),
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )

    events: list[str] = []
    placed_positions: list[dict[str, Any]] = []
    segments = lyrics_data.get("segments") or []

    for seg in segments:
        st = float(seg.get("start_sec") or 0.0)
        en = float(seg.get("end_sec") or (st + 0.5))
        if en <= st:
            continue
        start_str = format_ass_timestamp(st)
        end_str = format_ass_timestamp(en)

        subj_y = _get_subject_y_for_interval(timeline_data, st, en, canvas_height)
        an, pos_x, pos_y = _choose_segment_placement(position, safe_zone, subj_y)
        placed_positions.append({"segment_index": seg.get("segment_index"), "an": an, "x": pos_x, "y": pos_y})

        karaoke_body = _build_karaoke_body(seg)
        plain_body = _escape_ass_text(str(seg.get("text") or "").strip())

        if animation_style == "fade_slide":
            y_start = min(safe_zone.y + safe_zone.height, pos_y + int(round(20 * scale_factor)))
            motion_tag = f"{{\\an{an}\\fad({fade_in_ms},{fade_out_ms})\\move({pos_x},{y_start},{pos_x},{pos_y},0,180)}}"
            main_text = f"{motion_tag}{plain_body}"
            include_glow = False
        elif animation_style == "karaoke_glow":
            motion_tag = f"{{\\an{an}\\pos({pos_x},{pos_y})\\fad({fade_in_ms},{fade_out_ms})}}"
            main_text = f"{motion_tag}{karaoke_body}"
            include_glow = True
        else:  # karaoke_pop
            motion_tag = (
                f"{{\\an{an}\\pos({pos_x},{pos_y})\\fad({fade_in_ms},{fade_out_ms})"
                f"\\fscx92\\fscy92\\t(0,120,\\fscx100\\fscy100)}}"
            )
            main_text = f"{motion_tag}{karaoke_body}"
            include_glow = True

        if include_glow:
            glow_tag = f"{{\\an{an}\\pos({pos_x},{pos_y})\\fad({fade_in_ms},{fade_out_ms})\\blur8\\1a&HFF&\\3a&H66&}}"
            events.append(
                f"Dialogue: 0,{start_str},{end_str},KaraokeGlow,,0,0,0,,{glow_tag}{plain_body}"
            )
        events.append(f"Dialogue: 1,{start_str},{end_str},KaraokeMain,,0,0,0,,{main_text}")

    ass_content = header + "\n" + "\n".join(events) + "\n"
    out = Path(output_path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(ass_content, encoding="utf-8")

    return {
        "status": "ok",
        "output_path": str(out),
        "font_family": resolved_font,
        "font_size": scaled_font_size,
        "canvas": f"{canvas_width}x{canvas_height}",
        "safe_zone": safe_zone.to_dict(),
        "animation_style": animation_style,
        "segment_count": len(segments),
        "dialogue_event_count": len(events),
        "placements": placed_positions,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate animated Tamil/English ASS karaoke subtitles inside Reels safe zones."
    )
    parser.add_argument("--lyrics", default=str(DEFAULT_LYRICS_JSON))
    parser.add_argument("--timeline", default=str(DEFAULT_TIMELINE_JSON))
    parser.add_argument("--output", default=str(DEFAULT_ASS_OUTPUT))
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--font-family")
    parser.add_argument("--font-size", type=int, default=64)
    parser.add_argument("--primary-color", default="#FFFFFF")
    parser.add_argument("--highlight-color", default="#FFD400")
    parser.add_argument("--outline-color", default="#000000")
    parser.add_argument("--glow-color", default="#00E5FF")
    parser.add_argument(
        "--animation",
        default="karaoke_pop",
        choices=["karaoke_pop", "karaoke_glow", "fade_slide"],
    )
    parser.add_argument("--position", default="auto", choices=["auto", "bottom", "center", "top"])
    parser.add_argument("--language", default="auto", choices=["auto", "en", "ta"])
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        res = generate_ass_subtitles(
            lyrics_path=args.lyrics,
            timeline_path=args.timeline,
            output_path=args.output,
            canvas_width=args.width,
            canvas_height=args.height,
            font_family=args.font_family,
            font_size=args.font_size,
            primary_color=args.primary_color,
            highlight_color=args.highlight_color,
            outline_color=args.outline_color,
            glow_color=args.glow_color,
            animation_style=args.animation,
            position=args.position,
            language=args.language,
        )
    except Exception as exc:
        print(f"Typography Engine Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(
            f"ASS Generated [ok]: {res['output_path']} "
            f"(font={res['font_family']} {res['font_size']}px, "
            f"events={res['dialogue_event_count']}, anim={res['animation_style']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
