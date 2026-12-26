#!/usr/bin/env python3
"""Draft 540x960 preview renderer reading Assets/cache/timeline.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.analyzers.media_inspector import inspect_media  # noqa: E402
from Scripts.config.paths import CACHE_DIR, EXPORT_DIR  # noqa: E402
from Scripts.config.reels_presets import PREVIEW_CPU_PRESET  # noqa: E402

DEFAULT_TIMELINE_PATH = CACHE_DIR / "timeline.json"
DEFAULT_PREVIEW_OUTPUT = EXPORT_DIR / "Preview.mp4"


def validate_timeline(timeline_data: dict[str, Any]) -> None:
    """Validate timeline.json structure and verify referenced media files exist."""
    if not isinstance(timeline_data, dict):
        raise ValueError("timeline.json root must be a JSON object")
    if timeline_data.get("schema_version") != 1:
        raise ValueError(f"Unsupported timeline schema_version: {timeline_data.get('schema_version')}")

    segments = timeline_data.get("segments")
    if not isinstance(segments, list) or len(segments) == 0:
        raise ValueError("timeline.json contains no segments to render")

    total_dur = float(timeline_data.get("total_duration_sec") or 0.0)
    if total_dur <= 0.0:
        raise ValueError("timeline.json total_duration_sec must be > 0")

    for idx, seg in enumerate(segments):
        if not isinstance(seg, dict):
            raise ValueError(f"Segment {idx} must be an object")
        src = seg.get("source_path")
        if not src or not Path(src).is_file():
            raise FileNotFoundError(f"Segment {idx} source video not found: {src}")
        if float(seg.get("render_duration_sec") or 0.0) <= 0.0:
            raise ValueError(f"Segment {idx} render_duration_sec must be > 0")
        if "crop" not in seg or "zoom" not in seg:
            raise ValueError(f"Segment {idx} missing crop or zoom configuration")

    audio_cfg = timeline_data.get("audio") or {}
    if audio_cfg.get("mode") == "music":
        audio_path = audio_cfg.get("path")
        if not audio_path or not Path(audio_path).is_file():
            raise FileNotFoundError(f"Timeline music file not found: {audio_path}")


def _build_atempo_chain(speed_factor: float) -> str:
    """Build valid FFmpeg atempo filter chain (each stage within 0.5..2.0)."""
    if abs(speed_factor - 1.0) < 1e-3:
        return ""
    stages: list[str] = []
    remaining = float(speed_factor)
    while remaining < 0.5:
        stages.append("atempo=0.5")
        remaining /= 0.5
    while remaining > 2.0:
        stages.append("atempo=2.0")
        remaining /= 2.0
    stages.append(f"atempo={remaining:.4f}")
    return "," + ",".join(stages)


def build_preview_ffmpeg_command(
    timeline_data: dict[str, Any],
    output_path: Path,
    preset_speed: str = PREVIEW_CPU_PRESET.preset,
    crf: int = 26,
) -> list[str]:
    """Build the complete FFmpeg CLI command for a 540x960 libx264 draft preview."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found on PATH")

    validate_timeline(timeline_data)

    width = PREVIEW_CPU_PRESET.width
    height = PREVIEW_CPU_PRESET.height
    fps = PREVIEW_CPU_PRESET.fps
    segments = timeline_data["segments"]
    total_dur = float(timeline_data["total_duration_sec"])
    audio_cfg = timeline_data.get("audio") or {"mode": "silent"}

    cmd: list[str] = [ffmpeg_bin, "-y", "-v", "error"]
    filter_parts: list[str] = []

    for idx, seg in enumerate(segments):
        src_start = float(seg["source_start_sec"])
        src_end = float(seg["source_end_sec"])
        slice_dur = max(0.05, round(src_end - src_start, 3))
        render_dur = float(seg["render_duration_sec"])
        speed_factor = float(seg.get("speed_factor") or 1.0)

        cmd.extend(["-ss", f"{src_start:.3f}", "-t", f"{slice_dur:.3f}", "-i", str(seg["source_path"])])

        crop_info = seg["crop"]
        scale_filter = crop_info["scale_filter"]
        crop_w = int(crop_info["crop_width"])
        crop_h = int(crop_info["crop_height"])
        crop_x = int(crop_info["crop_x"])
        crop_y = int(crop_info["crop_y"])

        zoom_info = seg["zoom"]
        z_start = float(zoom_info.get("start_scale", 1.0))
        z_end = float(zoom_info.get("end_scale", 1.0))
        z_delta = z_end - z_start
        denom = max(1, int(round(render_dur * fps)) - 1)
        zoom_expr = f"{z_start:.4f}+({z_delta:.4f})*on/{denom}"

        pts_expr = (
            f"setpts=(PTS-STARTPTS)/{speed_factor:.4f}"
            if abs(speed_factor - 1.0) >= 1e-3
            else "setpts=PTS-STARTPTS"
        )

        v_chain = (
            f"[{idx}:v]{pts_expr},fps={fps},{scale_filter},"
            f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y},"
            f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps={fps},"
            f"trim=duration={render_dur:.3f},setpts=PTS-STARTPTS,setsar=1[v{idx}]"
        )
        filter_parts.append(v_chain)

    n = len(segments)
    tr_dur = float(timeline_data.get("transition_duration_sec") or 0.0)
    if n == 1:
        filter_parts.append("[v0]format=yuv420p[vout]")
    elif tr_dur <= 0.0:
        inputs_v = "".join(f"[v{i}]" for i in range(n))
        filter_parts.append(f"{inputs_v}concat=n={n}:v=1:a=0,format=yuv420p[vout]")
    else:
        for i in range(n - 1):
            in_a = "[v0]" if i == 0 else f"[xf{i - 1}]"
            in_b = f"[v{i + 1}]"
            out_lbl = "[vout_raw]" if i == n - 2 else f"[xf{i}]"
            tr = segments[i].get("transition_out") or {
                "type": "fade",
                "duration_sec": tr_dur,
                "offset_sec": max(0.0, float(segments[i]["beat_end_sec"]) - tr_dur / 2.0),
            }
            filter_parts.append(
                f"{in_a}{in_b}xfade=transition={tr['type']}:"
                f"duration={float(tr['duration_sec']):.3f}:"
                f"offset={float(tr['offset_sec']):.3f}{out_lbl}"
            )
        filter_parts.append("[vout_raw]format=yuv420p[vout]")

    # Audio graph
    has_audio_out = False
    audio_mode = audio_cfg.get("mode", "silent")
    if audio_mode == "music":
        audio_input_idx = n
        if audio_cfg.get("loop_required"):
            cmd.extend(["-stream_loop", "-1"])
        offset_s = float(audio_cfg.get("start_offset_sec") or 0.0)
        cmd.extend(["-ss", f"{offset_s:.3f}", "-t", f"{total_dur:.3f}", "-i", str(audio_cfg["path"])])
        fade_d = min(0.25, round(total_dur * 0.15, 3))
        fade_st = max(0.0, round(total_dur - fade_d, 3))
        filter_parts.append(
            f"[{audio_input_idx}:a]aresample={PREVIEW_CPU_PRESET.audio_sample_rate},"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad=whole_dur={total_dur:.3f},atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f}[aout]"
        )
        has_audio_out = True
    elif audio_mode == "clip_audio":
        for idx, seg in enumerate(segments):
            slice_dur = max(0.05, round(float(seg["source_end_sec"]) - float(seg["source_start_sec"]), 3))
            render_dur = float(seg["render_duration_sec"])
            speed_factor = float(seg.get("speed_factor") or 1.0)
            atempo_chain = _build_atempo_chain(speed_factor)
            filter_parts.append(
                f"[{idx}:a]atrim=0:{slice_dur:.3f},asetpts=PTS-STARTPTS{atempo_chain},"
                f"aresample={PREVIEW_CPU_PRESET.audio_sample_rate},"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"apad=whole_dur={render_dur:.3f},atrim=0:{render_dur:.3f},asetpts=PTS-STARTPTS[a{idx}]"
            )
        if n == 1:
            filter_parts.append("[a0]anull[aout]")
        elif tr_dur <= 0.0:
            inputs_a = "".join(f"[a{i}]" for i in range(n))
            filter_parts.append(f"{inputs_a}concat=n={n}:v=0:a=1[aout]")
        else:
            for i in range(n - 1):
                in_a = "[a0]" if i == 0 else f"[axf{i - 1}]"
                in_b = f"[a{i + 1}]"
                out_lbl = "[aout]" if i == n - 2 else f"[axf{i}]"
                seg_tr = segments[i].get("transition_out") or {"duration_sec": tr_dur}
                filter_parts.append(
                    f"{in_a}{in_b}acrossfade=d={float(seg_tr['duration_sec']):.3f}:c1=tri:c2=tri{out_lbl}"
                )
        has_audio_out = True

    cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[vout]"])
    if has_audio_out:
        cmd.extend(["-map", "[aout]"])

    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            preset_speed,
            "-crf",
            str(crf),
            "-pix_fmt",
            PREVIEW_CPU_PRESET.pixel_format,
        ]
    )
    if has_audio_out:
        cmd.extend(
            [
                "-c:a",
                PREVIEW_CPU_PRESET.audio_codec,
                "-b:a",
                PREVIEW_CPU_PRESET.audio_bitrate,
                "-ar",
                str(PREVIEW_CPU_PRESET.audio_sample_rate),
            ]
        )
    cmd.extend(["-movflags", "+faststart", str(output_path)])
    return cmd


def render_preview(
    timeline_path: str | Path = DEFAULT_TIMELINE_PATH,
    output_path: str | Path = DEFAULT_PREVIEW_OUTPUT,
    preset_speed: str = PREVIEW_CPU_PRESET.preset,
    crf: int = 26,
) -> dict[str, Any]:
    """Render 540x960 libx264 preview video from timeline.json."""
    tl_path = Path(timeline_path).expanduser().resolve()
    if not tl_path.is_file():
        raise FileNotFoundError(f"timeline.json not found: {tl_path}")

    try:
        timeline_data = json.loads(tl_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in timeline.json: {exc}") from exc

    out_path = Path(output_path).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = build_preview_ffmpeg_command(
        timeline_data=timeline_data,
        output_path=out_path,
        preset_speed=preset_speed,
        crf=crf,
    )

    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    elapsed = round(time.monotonic() - t0, 2)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg preview render failed: {proc.stderr.strip()}")

    info = inspect_media(out_path)
    return {
        "status": "ok",
        "output_path": str(out_path),
        "timeline_path": str(tl_path),
        "render_time_sec": elapsed,
        "duration_sec": info.duration,
        "resolution": (
            f"{info.video.display_width}x{info.video.display_height}" if info.video else None
        ),
        "video_codec": info.video.codec_name if info.video else None,
        "has_audio": info.has_audio,
        "audio_codec": info.audio.codec_name if info.audio else None,
        "size_bytes": info.size_bytes,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render 540x960 CPU libx264 preview MP4 from timeline.json."
    )
    parser.add_argument("--timeline", default=str(DEFAULT_TIMELINE_PATH))
    parser.add_argument("--output", default=str(DEFAULT_PREVIEW_OUTPUT))
    parser.add_argument(
        "--preset",
        default=PREVIEW_CPU_PRESET.preset,
        help=f"libx264 speed preset (default: {PREVIEW_CPU_PRESET.preset})",
    )
    parser.add_argument("--crf", type=int, default=26, help="libx264 CRF quality (default: 26)")
    parser.add_argument("--json", action="store_true", help="Print render summary as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = render_preview(
            timeline_path=args.timeline,
            output_path=args.output,
            preset_speed=args.preset,
            crf=args.crf,
        )
    except Exception as exc:
        print(f"Preview Render Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(
            f"Preview Rendered [ok]: {result['output_path']} "
            f"({result['resolution']}, {result['duration_sec']}s, "
            f"audio={result['audio_codec'] or 'none'}, {result['render_time_sec']}s)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
