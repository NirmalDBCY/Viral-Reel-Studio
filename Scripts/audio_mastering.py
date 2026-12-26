#!/usr/bin/env python3
"""Audio loudness normalization, anti-clipping, fade, and sidechain ducking engine."""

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

from Scripts.analyzers.media_inspector import inspect_media  # noqa: E402
from Scripts.config.paths import CACHE_DIR  # noqa: E402
from Scripts.config.reels_presets import FINAL_CPU_PRESET  # noqa: E402

DEFAULT_MASTERED_OUTPUT = CACHE_DIR / "mastered_audio.m4a"
MAX_VOL_RE = re.compile(r"max_volume:\s*([-\d.]+)\s*dB")
MEAN_VOL_RE = re.compile(r"mean_volume:\s*([-\d.]+)\s*dB")


def analyze_audio_loudness(audio_path: str | Path) -> dict[str, Any]:
    """Run FFmpeg volumedetect on an audio or video file to check peak and clipping."""
    path = Path(audio_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {path}")

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found on PATH")

    proc = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    stderr = proc.stderr or ""
    max_match = MAX_VOL_RE.search(stderr)
    mean_match = MEAN_VOL_RE.search(stderr)
    max_db = float(max_match.group(1)) if max_match else None
    mean_db = float(mean_match.group(1)) if mean_match else None

    return {
        "path": str(path),
        "max_volume_db": max_db,
        "mean_volume_db": mean_db,
        "has_clipping": (max_db >= 0.0) if max_db is not None else False,
    }


def build_mastering_chain(
    input_label: str,
    output_label: str,
    duration_sec: float,
    volume: float = 1.0,
    fade_in_sec: float = 0.2,
    fade_out_sec: float = 0.4,
    target_lufs: float = FINAL_CPU_PRESET.target_lufs,
    true_peak_db: float = FINAL_CPU_PRESET.true_peak_db,
    sample_rate: int = FINAL_CPU_PRESET.audio_sample_rate,
    duck_speech_label: str | None = None,
    speech_volume: float = 1.0,
) -> str:
    """Build FFmpeg filter_complex segment for sync, ducking, normalization, fades, and limiting."""
    dur = max(0.1, float(duration_sec))
    fin = max(0.0, min(float(fade_in_sec), dur * 0.25))
    fout = max(0.0, min(float(fade_out_sec), dur * 0.25))
    fout_start = max(0.0, round(dur - fout, 3))

    prep_music = (
        f"[{input_label}]aresample={sample_rate},"
        f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
        f"volume={max(0.0, float(volume)):.3f}"
    )

    parts: list[str] = []
    if duck_speech_label:
        parts.append(f"{prep_music}[mus_pre]")
        parts.append(
            f"[{duck_speech_label}]aresample={sample_rate},"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume={max(0.0, float(speech_volume)):.3f},asplit=2[sp_sc][sp_mix]"
        )
        parts.append(
            "[mus_pre][sp_sc]sidechaincompress=threshold=0.03:ratio=4:attack=25:release=250[mus_ducked]"
        )
        mixed_source = "[mus_ducked][sp_mix]amix=inputs=2:duration=first:normalize=0"
    else:
        mixed_source = prep_music

    fade_filters: list[str] = []
    if fin > 0.0:
        fade_filters.append(f"afade=t=in:st=0:d={fin:.3f}")
    if fout > 0.0:
        fade_filters.append(f"afade=t=out:st={fout_start:.3f}:d={fout:.3f}")
    fade_str = ("," + ",".join(fade_filters)) if fade_filters else ""

    master_tail = (
        f"{mixed_source}{fade_str},"
        f"loudnorm=I={target_lufs:.1f}:TP={true_peak_db:.1f}:LRA=11.0,"
        f"alimiter=limit=0.88:level=disabled:attack=5:release=50,"
        f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS[{output_label}]"
    )
    parts.append(master_tail)
    return ";".join(parts)


def master_audio(
    music_path: str | Path,
    output_path: str | Path = DEFAULT_MASTERED_OUTPUT,
    speech_path: str | Path | None = None,
    duration_sec: float | None = None,
    music_volume: float = 0.85,
    speech_volume: float = 1.0,
    fade_in_sec: float = 0.2,
    fade_out_sec: float = 0.4,
    start_offset_sec: float = 0.0,
) -> dict[str, Any]:
    """Master audio file (optional ducking under speech) with loudness normalization and peak limit."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found on PATH")

    m_path = Path(music_path).expanduser().resolve()
    m_info = inspect_media(m_path)
    if not m_info.has_audio or m_info.duration <= 0.0:
        raise ValueError(f"Music input has no valid audio stream: {m_path.name}")

    target_dur = round(float(duration_sec or m_info.duration), 3)
    loop_music = (m_info.duration - start_offset_sec + 0.05) < target_dur

    cmd: list[str] = [ffmpeg_bin, "-y", "-v", "error"]
    if loop_music:
        cmd.extend(["-stream_loop", "-1"])
    cmd.extend(["-ss", f"{start_offset_sec:.3f}", "-t", f"{target_dur:.3f}", "-i", str(m_path)])

    speech_label: str | None = None
    if speech_path is not None:
        s_path = Path(speech_path).expanduser().resolve()
        s_info = inspect_media(s_path)
        if not s_info.has_audio:
            raise ValueError(f"Speech input has no valid audio stream: {s_path.name}")
        cmd.extend(["-t", f"{target_dur:.3f}", "-i", str(s_path)])
        speech_label = "1:a"

    filter_graph = build_mastering_chain(
        input_label="0:a",
        output_label="aout",
        duration_sec=target_dur,
        volume=music_volume,
        fade_in_sec=fade_in_sec,
        fade_out_sec=fade_out_sec,
        duck_speech_label=speech_label,
        speech_volume=speech_volume,
    )

    out = Path(output_path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    codec_args = (
        ["-c:a", "pcm_s16le"]
        if out.suffix.lower() == ".wav"
        else ["-c:a", "aac", "-b:a", FINAL_CPU_PRESET.audio_bitrate, "-ar", str(FINAL_CPU_PRESET.audio_sample_rate)]
    )
    cmd.extend(["-filter_complex", filter_graph, "-map", "[aout]", *codec_args, str(out)])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Audio mastering failed: {proc.stderr.strip()}")

    out_info = inspect_media(out)
    stats = analyze_audio_loudness(out)
    return {
        "status": "ok",
        "output_path": str(out),
        "duration_sec": out_info.duration,
        "sample_rate": out_info.audio.sample_rate if out_info.audio else None,
        "ducking_enabled": speech_label is not None,
        "music_volume": music_volume,
        "max_volume_db": stats["max_volume_db"],
        "mean_volume_db": stats["mean_volume_db"],
        "has_clipping": stats["has_clipping"],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Normalize loudness, prevent clipping, fade, and optionally duck background music."
    )
    parser.add_argument("--music", required=True, help="Primary music track path")
    parser.add_argument("--speech", help="Optional voiceover/speech track for sidechain ducking")
    parser.add_argument("--output", default=str(DEFAULT_MASTERED_OUTPUT))
    parser.add_argument("--duration", type=float)
    parser.add_argument("--music-volume", type=float, default=0.85)
    parser.add_argument("--speech-volume", type=float, default=1.0)
    parser.add_argument("--fade-in", type=float, default=0.2)
    parser.add_argument("--fade-out", type=float, default=0.4)
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        res = master_audio(
            music_path=args.music,
            output_path=args.output,
            speech_path=args.speech,
            duration_sec=args.duration,
            music_volume=args.music_volume,
            speech_volume=args.speech_volume,
            fade_in_sec=args.fade_in,
            fade_out_sec=args.fade_out,
        )
    except Exception as exc:
        print(f"Audio Mastering Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(
            f"Audio Mastered [ok]: {res['output_path']} "
            f"({res['duration_sec']}s, max={res['max_volume_db']} dB, "
            f"mean={res['mean_volume_db']} dB, clipping={res['has_clipping']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
