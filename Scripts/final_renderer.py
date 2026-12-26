#!/usr/bin/env python3
"""Final 1080x1920 vertical MP4 rendering engine with ASS typography and audio mastering."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.analyzers.media_inspector import inspect_media  # noqa: E402
from Scripts.audio_mastering import analyze_audio_loudness, build_mastering_chain  # noqa: E402
from Scripts.config.paths import CACHE_DIR, EXPORT_DIR, FONTS_DIR  # noqa: E402
from Scripts.config.reels_presets import FINAL_CPU_PRESET  # noqa: E402
from Scripts.config.render_config import RenderUserConfig  # noqa: E402
from Scripts.preview_renderer import _build_atempo_chain, validate_timeline  # noqa: E402
from Scripts.timeline_planner import (  # noqa: E402
    DEFAULT_AUDIO_BEATS,
    DEFAULT_CLIPS_METADATA,
    DEFAULT_STYLE_PROFILE,
    build_timeline,
)
from Scripts.typography_engine import DEFAULT_ASS_OUTPUT, generate_ass_subtitles  # noqa: E402

DEFAULT_TIMELINE_PATH = CACHE_DIR / "timeline.json"
DEFAULT_LYRICS_PATH = CACHE_DIR / "lyrics.json"
DEFAULT_FINAL_OUTPUT = EXPORT_DIR / "Final_Reel.mp4"

BLACK_START_RE = re.compile(r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)")


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape path characters for FFmpeg filter options like ass='...'."""
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _probe_stream_durations(mp4_path: Path) -> tuple[float | None, float | None]:
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return None, None
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,duration",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    streams = json.loads(proc.stdout).get("streams") or []
    v_stream = next((s for s in streams if s["codec_type"] == "video"), None)
    a_stream = next((s for s in streams if s["codec_type"] == "audio"), None)
    v_dur = float(v_stream["duration"]) if (v_stream and v_stream.get("duration")) else None
    a_dur = float(a_stream["duration"]) if (a_stream and a_stream.get("duration")) else None
    return v_dur, a_dur


def verify_final_export(
    mp4_path: str | Path,
    expected_width: int = 1080,
    expected_height: int = 1920,
    expect_audio: bool = True,
) -> dict[str, Any]:
    """Run automated QA checks: dimensions, codecs, A/V sync, decode playback, clipping, black frames."""
    target = Path(mp4_path).expanduser().resolve()
    if not target.is_file():
        raise FileNotFoundError(f"Final MP4 not found for QA: {target}")

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found on PATH")

    info = inspect_media(target)
    v_dur, a_dur = _probe_stream_durations(target)

    # Full-stream decode playback check
    decode_proc = subprocess.run(
        [ffmpeg_bin, "-v", "error", "-i", str(target), "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    playback_ok = decode_proc.returncode == 0 and not decode_proc.stderr.strip()

    # Black-frame interval detection (flag intervals >= 0.4s)
    black_proc = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(target),
            "-vf",
            "blackdetect=d=0.4:pix_th=0.10",
            "-an",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    black_intervals = [
        {"start_sec": float(m.group(1)), "end_sec": float(m.group(2)), "duration_sec": float(m.group(3))}
        for m in BLACK_START_RE.finditer(black_proc.stderr or "")
    ]

    audio_stats = (
        analyze_audio_loudness(target)
        if info.has_audio
        else {"max_volume_db": None, "mean_volume_db": None, "has_clipping": False}
    )

    dims_ok = (
        info.video is not None
        and info.video.display_width == expected_width
        and info.video.display_height == expected_height
    )
    codecs_ok = (
        info.video is not None
        and info.video.codec_name == "h264"
        and (not expect_audio or (info.audio is not None and info.audio.codec_name == "aac"))
    )
    av_sync_delta = (
        round(abs(v_dur - a_dur), 4)
        if (v_dur is not None and a_dur is not None)
        else (0.0 if not expect_audio else None)
    )
    av_sync_ok = (
        (av_sync_delta is not None and av_sync_delta <= 0.15)
        if expect_audio
        else (v_dur is not None and v_dur > 0.0)
    )
    no_clipping = not audio_stats.get("has_clipping", False)
    no_black_frames = len(black_intervals) == 0

    passed = all([dims_ok, codecs_ok, playback_ok, av_sync_ok, no_clipping, no_black_frames])
    return {
        "passed": passed,
        "output_path": str(target),
        "size_bytes": info.size_bytes,
        "expected_resolution": f"{expected_width}x{expected_height}",
        "actual_resolution": (
            f"{info.video.display_width}x{info.video.display_height}" if info.video else None
        ),
        "video_codec": info.video.codec_name if info.video else None,
        "audio_codec": info.audio.codec_name if info.audio else None,
        "video_duration_sec": v_dur,
        "audio_duration_sec": a_dur,
        "av_sync_delta_sec": av_sync_delta,
        "av_sync_ok": av_sync_ok,
        "playback_decode_ok": playback_ok,
        "playback_errors": decode_proc.stderr.strip() or None,
        "audio_max_volume_db": audio_stats.get("max_volume_db"),
        "audio_mean_volume_db": audio_stats.get("mean_volume_db"),
        "audio_no_clipping_ok": no_clipping,
        "black_intervals": black_intervals,
        "no_black_frames_ok": no_black_frames,
    }


def _resolve_custom_fonts_dir() -> Path | None:
    if not FONTS_DIR.is_dir():
        return None
    has_fonts = any(p.suffix.lower() in {".ttf", ".otf"} for p in FONTS_DIR.iterdir() if p.is_file())
    return FONTS_DIR if has_fonts else None


def build_final_ffmpeg_command(
    timeline_data: dict[str, Any],
    output_path: Path,
    config: RenderUserConfig,
    ass_path: Path | None = None,
    speech_audio_path: Path | None = None,
) -> list[str]:
    """Build FFmpeg filter_complex command for final 1080x1920 H.264/AAC export."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found on PATH")

    validate_timeline(timeline_data)
    config.validate()
    quality = config.quality_params()

    width = config.width
    height = config.height
    fps = config.fps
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

        # Preserve aspect ratio: crop to 9:16 in 1080x1920 work space, zoompan to target size
        # If user requests a non-9:16 custom resolution, scale-to-cover + center-crop prevents stretching
        target_is_9_16 = abs((width / float(height)) - (9.0 / 16.0)) < 0.01
        zp_w, zp_h = (width, height) if target_is_9_16 else (1080, 1920)
        post_aspect = (
            ""
            if target_is_9_16
            else f",scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,crop={width}:{height}"
        )

        v_chain = (
            f"[{idx}:v]{pts_expr},fps={fps},{scale_filter},"
            f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y},"
            f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={zp_w}x{zp_h}:fps={fps}{post_aspect},"
            f"trim=duration={render_dur:.3f},setpts=PTS-STARTPTS,setsar=1[v{idx}]"
        )
        filter_parts.append(v_chain)

    n = len(segments)
    tr_dur = float(timeline_data.get("transition_duration_sec") or 0.0)
    if n == 1:
        v_combined = "[v0]"
    elif tr_dur <= 0.0:
        inputs_v = "".join(f"[v{i}]" for i in range(n))
        filter_parts.append(f"{inputs_v}concat=n={n}:v=1:a=0[vcat]")
        v_combined = "[vcat]"
    else:
        for i in range(n - 1):
            in_a = "[v0]" if i == 0 else f"[xf{i - 1}]"
            in_b = f"[v{i + 1}]"
            out_lbl = "[vxfin]" if i == n - 2 else f"[xf{i}]"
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
        v_combined = "[vxfin]"

    if ass_path is not None and ass_path.is_file():
        esc_ass = _escape_ffmpeg_filter_path(ass_path)
        fonts_dir = _resolve_custom_fonts_dir()
        fonts_opt = f":fontsdir='{_escape_ffmpeg_filter_path(fonts_dir)}'" if fonts_dir else ""
        filter_parts.append(f"{v_combined}ass='{esc_ass}'{fonts_opt},format=yuv420p[vout]")
    else:
        filter_parts.append(f"{v_combined}format=yuv420p[vout]")

    # Audio mastering + synchronization
    has_audio_out = False
    audio_mode = audio_cfg.get("mode", "silent")
    next_input_idx = n

    if audio_mode == "music":
        music_idx = next_input_idx
        next_input_idx += 1
        if audio_cfg.get("loop_required"):
            cmd.extend(["-stream_loop", "-1"])
        offset_s = float(audio_cfg.get("start_offset_sec") or 0.0)
        cmd.extend(["-ss", f"{offset_s:.3f}", "-t", f"{total_dur:.3f}", "-i", str(audio_cfg["path"])])

        speech_lbl: str | None = None
        if speech_audio_path is not None and speech_audio_path.is_file() and config.duck_music:
            speech_idx = next_input_idx
            next_input_idx += 1
            cmd.extend(["-t", f"{total_dur:.3f}", "-i", str(speech_audio_path)])
            speech_lbl = f"{speech_idx}:a"

        filter_parts.append(
            build_mastering_chain(
                input_label=f"{music_idx}:a",
                output_label="aout",
                duration_sec=total_dur,
                volume=config.music_volume,
                duck_speech_label=speech_lbl,
            )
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
                f"aresample={FINAL_CPU_PRESET.audio_sample_rate},"
                f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"apad=whole_dur={render_dur:.3f},atrim=0:{render_dur:.3f},asetpts=PTS-STARTPTS[a{idx}]"
            )
        if n == 1:
            clip_a_lbl = "a0"
        elif tr_dur <= 0.0:
            inputs_a = "".join(f"[a{i}]" for i in range(n))
            filter_parts.append(f"{inputs_a}concat=n={n}:v=0:a=1[aclip]")
            clip_a_lbl = "aclip"
        else:
            for i in range(n - 1):
                in_a = "[a0]" if i == 0 else f"[axf{i - 1}]"
                in_b = f"[a{i + 1}]"
                out_lbl = "[axffin]" if i == n - 2 else f"[axf{i}]"
                seg_tr = segments[i].get("transition_out") or {"duration_sec": tr_dur}
                filter_parts.append(
                    f"{in_a}{in_b}acrossfade=d={float(seg_tr['duration_sec']):.3f}:c1=tri:c2=tri{out_lbl}"
                )
            clip_a_lbl = "axffin"

        filter_parts.append(
            build_mastering_chain(
                input_label=clip_a_lbl,
                output_label="aout",
                duration_sec=total_dur,
                volume=config.music_volume,
            )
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
            str(quality["preset"]),
            "-crf",
            str(quality["crf"]),
            "-profile:v",
            "high",
            "-level",
            "4.2",
            "-pix_fmt",
            FINAL_CPU_PRESET.pixel_format,
        ]
    )
    if has_audio_out:
        cmd.extend(
            [
                "-c:a",
                "aac",
                "-b:a",
                str(quality["audio_bitrate"]),
                "-ar",
                str(FINAL_CPU_PRESET.audio_sample_rate),
            ]
        )
    cmd.extend(["-movflags", "+faststart", str(output_path)])
    return cmd


def render_final(
    timeline_path: str | Path = DEFAULT_TIMELINE_PATH,
    audio_beats_path: str | Path = DEFAULT_AUDIO_BEATS,
    lyrics_path: str | Path | None = DEFAULT_LYRICS_PATH,
    ass_path: str | Path | None = None,
    output_path: str | Path = DEFAULT_FINAL_OUTPUT,
    config: RenderUserConfig | None = None,
    enable_subtitles: bool = True,
    speech_audio_path: str | Path | None = None,
    run_qa: bool = True,
) -> dict[str, Any]:
    """Render final vertical MP4 combining timeline, ASS typography, and mastered audio."""
    cfg = config or RenderUserConfig()
    cfg.validate()

    tl_path = Path(timeline_path).expanduser().resolve()
    if not tl_path.is_file():
        raise FileNotFoundError(f"timeline.json not found: {tl_path}")
    timeline_data = json.loads(tl_path.read_text(encoding="utf-8"))

    # Re-plan if user explicitly requested a different duration or transition duration
    needs_replan = (
        (cfg.duration_sec is not None and abs(cfg.duration_sec - float(timeline_data.get("total_duration_sec", 0.0))) > 0.05)
        or abs(cfg.transition_duration_sec - float(timeline_data.get("transition_duration_sec", 0.25))) > 0.01
    )
    if needs_replan and DEFAULT_CLIPS_METADATA.is_file():
        replanned_path = CACHE_DIR / "timeline_final.json"
        timeline_data = build_timeline(
            style_profile_path=DEFAULT_STYLE_PROFILE,
            clips_metadata_path=DEFAULT_CLIPS_METADATA,
            audio_beats_path=audio_beats_path,
            output_path=replanned_path,
            target_duration_sec=cfg.duration_sec or float(timeline_data["total_duration_sec"]),
            transition_duration_sec=cfg.transition_duration_sec,
        )
        tl_path = replanned_path

    resolved_ass: Path | None = None
    typography_meta: dict[str, Any] | None = None
    if enable_subtitles:
        if ass_path is not None:
            cand_ass = Path(ass_path).expanduser().resolve()
            if not cand_ass.is_file():
                raise FileNotFoundError(f"ASS subtitle file not found: {cand_ass}")
            resolved_ass = cand_ass
        elif lyrics_path is not None:
            cand_lyrics = Path(lyrics_path).expanduser().resolve()
            if cand_lyrics.is_file():
                lyrics_data = json.loads(cand_lyrics.read_text(encoding="utf-8"))
                if lyrics_data.get("segments"):
                    typography_meta = generate_ass_subtitles(
                        lyrics_path=cand_lyrics,
                        timeline_path=tl_path,
                        output_path=DEFAULT_ASS_OUTPUT,
                        canvas_width=cfg.width,
                        canvas_height=cfg.height,
                        font_family=cfg.font_family,
                        font_size=cfg.font_size,
                        primary_color=cfg.primary_color,
                        highlight_color=cfg.highlight_color,
                        outline_color=cfg.outline_color,
                        glow_color=cfg.glow_color,
                        animation_style=cfg.animation_style,
                        position=cfg.subtitle_position,
                        language=cfg.subtitle_language,
                    )
                    resolved_ass = Path(typography_meta["output_path"])

    out_path = Path(output_path).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    speech_p = Path(speech_audio_path).expanduser().resolve() if speech_audio_path else None

    cmd = build_final_ffmpeg_command(
        timeline_data=timeline_data,
        output_path=out_path,
        config=cfg,
        ass_path=resolved_ass,
        speech_audio_path=speech_p,
    )

    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    elapsed = round(time.monotonic() - t0, 2)
    if proc.returncode != 0:
        raise RuntimeError(f"Final FFmpeg render failed: {proc.stderr.strip()}")

    expect_audio = (timeline_data.get("audio") or {}).get("mode", "silent") != "silent"
    qa_report = (
        verify_final_export(
            out_path,
            expected_width=cfg.width,
            expected_height=cfg.height,
            expect_audio=expect_audio,
        )
        if run_qa
        else None
    )

    if qa_report is not None:
        qa_path = out_path.with_name(f"{out_path.stem}_qa.json")
        qa_path.write_text(json.dumps(qa_report, indent=2), encoding="utf-8")

    info = inspect_media(out_path)
    return {
        "status": "ok",
        "output_path": str(out_path),
        "timeline_path": str(tl_path),
        "ass_path": str(resolved_ass) if resolved_ass else None,
        "typography": typography_meta,
        "render_time_sec": elapsed,
        "duration_sec": info.duration,
        "resolution": f"{info.video.display_width}x{info.video.display_height}" if info.video else None,
        "video_codec": info.video.codec_name if info.video else None,
        "audio_codec": info.audio.codec_name if info.audio else None,
        "size_bytes": info.size_bytes,
        "config": cfg.to_dict(),
        "qa": qa_report,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render final 1080x1920 H.264/AAC Reel with animated ASS subtitles and mastered audio."
    )
    parser.add_argument("--timeline", default=str(DEFAULT_TIMELINE_PATH))
    parser.add_argument("--audio-beats", default=str(DEFAULT_AUDIO_BEATS))
    parser.add_argument("--lyrics", default=str(DEFAULT_LYRICS_PATH))
    parser.add_argument("--ass", help="Optional pre-generated .ass subtitle file")
    parser.add_argument("--speech", help="Optional voiceover/speech audio for music ducking")
    parser.add_argument("--output", default=str(DEFAULT_FINAL_OUTPUT))
    parser.add_argument("--config", help="Optional JSON RenderUserConfig path")
    parser.add_argument("--duration", type=float)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--language", choices=["auto", "en", "ta", "bilingual"])
    parser.add_argument("--font-family")
    parser.add_argument("--font-size", type=int)
    parser.add_argument("--primary-color")
    parser.add_argument("--highlight-color")
    parser.add_argument("--outline-color")
    parser.add_argument("--glow-color")
    parser.add_argument("--animation", choices=["karaoke_pop", "karaoke_glow", "fade_slide"])
    parser.add_argument("--position", choices=["auto", "bottom", "center", "top"])
    parser.add_argument("--transition-duration", type=float)
    parser.add_argument("--music-volume", type=float)
    parser.add_argument("--no-duck", action="store_true")
    parser.add_argument("--quality", choices=["draft", "standard", "high"])
    parser.add_argument("--no-subtitles", action="store_true")
    parser.add_argument("--skip-qa", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        cfg = RenderUserConfig.from_json(args.config) if args.config else RenderUserConfig()
        if args.duration is not None:
            cfg.duration_sec = args.duration
        if args.width is not None:
            cfg.width = args.width
        if args.height is not None:
            cfg.height = args.height
        if args.language is not None:
            cfg.subtitle_language = args.language
        if args.font_family is not None:
            cfg.font_family = args.font_family
        if args.font_size is not None:
            cfg.font_size = args.font_size
        if args.primary_color is not None:
            cfg.primary_color = args.primary_color
        if args.highlight_color is not None:
            cfg.highlight_color = args.highlight_color
        if args.outline_color is not None:
            cfg.outline_color = args.outline_color
        if args.glow_color is not None:
            cfg.glow_color = args.glow_color
        if args.animation is not None:
            cfg.animation_style = args.animation
        if args.position is not None:
            cfg.subtitle_position = args.position
        if args.transition_duration is not None:
            cfg.transition_duration_sec = args.transition_duration
        if args.music_volume is not None:
            cfg.music_volume = args.music_volume
        if args.no_duck:
            cfg.duck_music = False
        if args.quality is not None:
            cfg.output_quality = args.quality

        res = render_final(
            timeline_path=args.timeline,
            audio_beats_path=args.audio_beats,
            lyrics_path=args.lyrics,
            ass_path=args.ass,
            output_path=args.output,
            config=cfg,
            enable_subtitles=not args.no_subtitles,
            speech_audio_path=args.speech,
            run_qa=not args.skip_qa,
        )
    except Exception as exc:
        print(f"Final Render Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        qa = res.get("qa") or {}
        qa_txt = f"QA={'PASS' if qa.get('passed') else 'FAIL'}" if qa else "QA=skipped"
        print(
            f"Final Rendered [ok]: {res['output_path']} "
            f"({res['resolution']}, {res['duration_sec']}s, {res['video_codec']}/{res['audio_codec']}, "
            f"{res['render_time_sec']}s, {qa_txt})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
