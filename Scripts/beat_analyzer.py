#!/usr/bin/env python3
"""Beat, onset, and audio energy analyzer generating audio_beats.json."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

import librosa
import numpy as np
import soundfile as sf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.analyzers.media_inspector import (  # noqa: E402
    AUDIO_EXTENSIONS,
    VIDEO_EXTENSIONS,
    inspect_media,
)
from Scripts.analyzers.video_metrics import collect_media_files  # noqa: E402
from Scripts.config.paths import AUDIO_DIR, CACHE_DIR, RAW_FOOTAGE_DIR  # noqa: E402

DEFAULT_OUTPUT_PATH = CACHE_DIR / "audio_beats.json"
TARGET_SAMPLE_RATE = 22050
DIRECT_READ_EXTENSIONS = {".wav", ".flac", ".ogg"}


def _load_mono_audio(file_path: Path, target_sr: int = TARGET_SAMPLE_RATE) -> tuple[np.ndarray, int]:
    """Load mono float32 audio via soundfile or FFmpeg WAV decode fallback."""
    if file_path.suffix.lower() in DIRECT_READ_EXTENSIONS:
        try:
            y, sr = sf.read(str(file_path), dtype="float32", always_2d=False)
            if y.ndim > 1:
                y = np.mean(y, axis=1)
            if sr != target_sr and len(y) > 0:
                y = librosa.resample(y, orig_sr=sr, target_sr=target_sr)
                sr = target_sr
            return np.asarray(y, dtype=np.float32), int(sr)
        except Exception:
            pass

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found for decoding audio")

    with tempfile.NamedTemporaryFile(suffix=".wav") as tmp_wav:
        cmd = [
            ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-i",
            str(file_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(target_sr),
            "-f",
            "wav",
            tmp_wav.name,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or f"ffmpeg decode failed ({proc.returncode})")
        y, sr = sf.read(tmp_wav.name, dtype="float32", always_2d=False)
        return np.asarray(y, dtype=np.float32), int(sr)


def _estimate_downbeats(beat_times: list[float], onset_env: np.ndarray, sr: int, hop_length: int) -> list[float]:
    """Select 4/4 downbeat phase with highest average onset energy."""
    if len(beat_times) < 4:
        return list(beat_times)

    best_phase = 0
    best_score = -1.0
    for phase in range(4):
        subset = beat_times[phase::4]
        frames = librosa.time_to_frames(subset, sr=sr, hop_length=hop_length)
        frames = np.clip(frames, 0, max(0, len(onset_env) - 1))
        score = float(np.mean(onset_env[frames])) if len(frames) else 0.0
        if score > best_score:
            best_score = score
            best_phase = phase
    return beat_times[best_phase::4]


def analyze_audio_file(file_path: str | Path, hop_length: int = 512) -> dict[str, Any]:
    """Extract BPM, beat grid, downbeats, onsets, strong beats, and energy windows."""
    path = Path(file_path).expanduser().resolve()
    info = inspect_media(path)
    if not info.has_audio or info.duration <= 0.0:
        raise ValueError(f"File '{path.name}' contains no valid audio stream")

    y, sr = _load_mono_audio(path, target_sr=TARGET_SAMPLE_RATE)
    if len(y) == 0:
        raise ValueError(f"Decoded audio is empty for '{path.name}'")

    duration_sec = round(len(y) / float(sr), 3)
    rms = librosa.feature.rms(y=y, hop_length=hop_length)[0]
    max_rms = float(np.max(rms)) if len(rms) else 0.0
    if max_rms < 1e-6:
        return {
            "filename": path.name,
            "path": str(path),
            "duration_sec": duration_sec,
            "sample_rate": sr,
            "is_silent": True,
            "bpm": 0.0,
            "beat_count": 0,
            "beat_times": [],
            "downbeat_times": [],
            "onset_count": 0,
            "onset_times": [],
            "strong_beats": [],
            "peak_energy_window": None,
        }

    onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop_length)
    tempo_raw, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset_env,
        sr=sr,
        hop_length=hop_length,
        units="frames",
    )
    bpm = round(float(np.asarray(tempo_raw).reshape(-1)[0]), 2)
    beat_times_arr = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop_length)
    beat_times = [round(float(t), 3) for t in beat_times_arr]
    downbeats = _estimate_downbeats(beat_times, onset_env, sr=sr, hop_length=hop_length)

    onset_frames = librosa.onset.onset_detect(
        onset_envelope=onset_env,
        sr=sr,
        hop_length=hop_length,
        units="frames",
        backtrack=False,
    )
    onset_times_arr = librosa.frames_to_time(onset_frames, sr=sr, hop_length=hop_length)
    onset_times = [round(float(t), 3) for t in onset_times_arr]

    # Strong beats = beats whose local onset envelope strength exceeds the 65th percentile
    strong_beats: list[dict[str, float]] = []
    if len(beat_frames) > 0 and len(onset_env) > 0:
        clipped_beats = np.clip(beat_frames, 0, len(onset_env) - 1)
        beat_strengths = onset_env[clipped_beats]
        norm_max = float(np.max(onset_env)) or 1.0
        threshold = float(np.percentile(beat_strengths, 65))
        for bt, strength in zip(beat_times, beat_strengths):
            if float(strength) >= threshold:
                strong_beats.append(
                    {
                        "time_sec": bt,
                        "strength": round(float(strength) / norm_max, 3),
                    }
                )

    # Peak energy 3-second window (ideal for chorus/drop alignment)
    rms_times = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=hop_length)
    frames_per_sec = sr / float(hop_length)
    win_frames = max(1, int(round(3.0 * frames_per_sec)))
    if len(rms) >= win_frames:
        kernel = np.ones(win_frames, dtype=np.float32) / float(win_frames)
        smoothed = np.convolve(rms, kernel, mode="valid")
        peak_idx = int(np.argmax(smoothed))
        peak_start = round(float(rms_times[peak_idx]), 3)
        peak_end = round(min(duration_sec, peak_start + 3.0), 3)
    else:
        peak_start, peak_end = 0.0, duration_sec

    return {
        "filename": path.name,
        "path": str(path),
        "duration_sec": duration_sec,
        "sample_rate": sr,
        "is_silent": False,
        "bpm": bpm,
        "beat_count": len(beat_times),
        "beat_times": beat_times,
        "downbeat_times": downbeats,
        "onset_count": len(onset_times),
        "onset_times": onset_times,
        "strong_beats": strong_beats,
        "peak_energy_window": {
            "start_sec": peak_start,
            "end_sec": peak_end,
            "mean_rms": round(float(np.mean(rms)), 4),
        },
    }


def analyze_beats(
    input_paths: list[str | Path] | None = None,
    output_path: str | Path | None = None,
    include_assets_audio: bool = False,
    include_video_audio: bool = False,
) -> dict[str, Any]:
    """Analyze audio files in Raw-Footage (and optional paths) and write audio_beats.json."""
    if input_paths:
        sources = [Path(p) for p in input_paths]
    else:
        sources = [RAW_FOOTAGE_DIR]
        if include_assets_audio:
            sources.append(AUDIO_DIR)

    allowed = set(AUDIO_EXTENSIONS)
    if include_video_audio:
        allowed |= VIDEO_EXTENSIONS
    candidates, skipped = collect_media_files(sources, allowed, ignore_extensions={".json"})
    tracks: list[dict[str, Any]] = []
    for audio_file in candidates:
        try:
            tracks.append(analyze_audio_file(audio_file))
        except Exception as exc:
            skipped.append({"path": str(audio_file), "reason": str(exc)})

    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_directories": [str(s.expanduser().resolve()) for s in sources],
        "status": "ok" if tracks else "no_media",
        "analyzed_count": len(tracks),
        "skipped_files": skipped,
        "tracks": tracks,
    }

    out = Path(output_path or DEFAULT_OUTPUT_PATH).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze audio files for BPM, beat timestamps, onsets, and strong beats."
    )
    parser.add_argument(
        "--input",
        nargs="+",
        help="Optional audio/video file(s) or directory (default: Raw-Footage/)",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT_PATH),
        help="Output JSON path (default: Assets/cache/audio_beats.json)",
    )
    parser.add_argument(
        "--include-assets-audio",
        action="store_true",
        help="Also scan Assets/audio/ alongside Raw-Footage/",
    )
    parser.add_argument(
        "--from-video",
        action="store_true",
        help="Also analyze audio streams inside video files",
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = analyze_beats(
        input_paths=args.input,
        output_path=args.output,
        include_assets_audio=args.include_assets_audio,
        include_video_audio=args.from_video,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Beat Analysis [{report['status']}]: {report['analyzed_count']} track(s) -> {args.output}"
        )
        for tr in report["tracks"]:
            print(
                f"  - {tr['filename']}: {tr['bpm']} BPM, "
                f"{tr['beat_count']} beats, {tr['onset_count']} onsets, "
                f"{len(tr['strong_beats'])} strong beats ({tr['duration_sec']}s)"
            )
        for sk in report["skipped_files"]:
            print(f"  [SKIP] {Path(sk['path']).name}: {sk['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
