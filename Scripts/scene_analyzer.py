#!/usr/bin/env python3
"""Raw footage scene detector, quality scorer, and thumbnail extractor."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.analyzers.media_inspector import VIDEO_EXTENSIONS, inspect_media  # noqa: E402
from Scripts.analyzers.video_metrics import (  # noqa: E402
    classify_motion_from_frames,
    collect_media_files,
    detect_scenes,
    sample_frames_from_segment,
    score_frame_quality,
)
from Scripts.config.paths import CACHE_DIR, RAW_FOOTAGE_DIR  # noqa: E402

DEFAULT_OUTPUT_PATH = CACHE_DIR / "clips_metadata.json"
DEFAULT_THUMBNAILS_DIR = CACHE_DIR / "thumbnails"
DEFAULT_BLUR_THRESHOLD = 60.0
MIN_USABLE_DURATION_SEC = 0.25


def _save_thumbnail(frame: np.ndarray, dest_path: Path, max_width: int = 540) -> str:
    """Save representative JPEG thumbnail resized to max_width."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frame.shape[:2]
    if w > max_width and w > 0:
        scale = max_width / float(w)
        resized = cv2.resize(frame, (max_width, max(2, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
    else:
        resized = frame
    cv2.imwrite(str(dest_path), resized, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return str(dest_path)


def _compute_quality_summary(
    frame_metrics: list[dict[str, Any]],
    duration_sec: float,
    blur_threshold: float,
) -> dict[str, Any]:
    sharpness_vals = [m["sharpness"] for m in frame_metrics]
    brightness_vals = [m["brightness"] for m in frame_metrics]
    contrast_vals = [m["contrast"] for m in frame_metrics]
    dark_clips = [m["dark_clip_ratio"] for m in frame_metrics]
    bright_clips = [m["bright_clip_ratio"] for m in frame_metrics]

    mean_sharpness = float(np.mean(sharpness_vals))
    mean_brightness = float(np.mean(brightness_vals))
    mean_contrast = float(np.mean(contrast_vals))
    mean_dark_clip = float(np.mean(dark_clips))
    mean_bright_clip = float(np.mean(bright_clips))

    is_blurry = mean_sharpness < blur_threshold
    if mean_brightness < 35.0 or mean_dark_clip > 0.65:
        exposure_status = "underexposed"
    elif mean_brightness > 225.0 or mean_bright_clip > 0.55:
        exposure_status = "overexposed"
    else:
        exposure_status = "ok"

    # Composite 0..100 score weighting sharpness, contrast, and clean exposure
    sharp_score = min(1.0, mean_sharpness / max(blur_threshold * 2.5, 1.0)) * 55.0
    contrast_score = min(1.0, mean_contrast / 55.0) * 25.0
    exposure_penalty = 0.0 if exposure_status == "ok" else 18.0
    duration_bonus = 20.0 if duration_sec >= MIN_USABLE_DURATION_SEC else 5.0
    quality_score = round(max(0.0, min(100.0, sharp_score + contrast_score + duration_bonus - exposure_penalty)), 1)

    issues: list[str] = []
    if is_blurry:
        issues.append("blurry")
    if exposure_status != "ok":
        issues.append(exposure_status)
    if duration_sec < MIN_USABLE_DURATION_SEC:
        issues.append("too_short")
    if mean_contrast < 10.0:
        issues.append("flat_contrast")

    is_low_quality = is_blurry or exposure_status != "ok" or quality_score < 40.0
    usable = not is_low_quality and duration_sec >= MIN_USABLE_DURATION_SEC

    return {
        "sharpness_score": round(mean_sharpness, 2),
        "brightness": round(mean_brightness, 2),
        "contrast": round(mean_contrast, 2),
        "exposure_status": exposure_status,
        "is_blurry": is_blurry,
        "is_low_quality": is_low_quality,
        "usable": usable,
        "quality_score": quality_score,
        "quality_issues": issues,
        "roi_center": {
            "x": round(float(np.mean([m["roi_x"] for m in frame_metrics])), 3),
            "y": round(float(np.mean([m["roi_y"] for m in frame_metrics])), 3),
        },
    }


def analyze_video_clip(
    video_path: str | Path,
    thumbnails_dir: Path = DEFAULT_THUMBNAILS_DIR,
    blur_threshold: float = DEFAULT_BLUR_THRESHOLD,
) -> dict[str, Any]:
    """Analyze scenes, quality, motion, and extract thumbnails for one raw video."""
    path = Path(video_path).expanduser().resolve()
    info = inspect_media(path)
    if not info.has_video or info.video is None or info.duration <= 0.0:
        raise ValueError(f"File '{path.name}' has no valid video stream")

    v = info.video
    fps = v.avg_fps if v.avg_fps > 0 else (v.fps if v.fps > 0 else 30.0)
    scenes = detect_scenes(path, duration_sec=info.duration, fps=fps)

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open '{path.name}'")

    analyzed_scenes: list[dict[str, Any]] = []
    try:
        for seg in scenes:
            samples = sample_frames_from_segment(cap, seg.start_sec, seg.end_sec, num_samples=5)
            if not samples:
                continue

            frames = [frame for _, frame in samples]
            frame_metrics = [score_frame_quality(f) for f in frames]
            motion_info = classify_motion_from_frames(frames)
            quality = _compute_quality_summary(frame_metrics, seg.duration_sec, blur_threshold)

            best_idx = int(np.argmax([m["sharpness"] for m in frame_metrics]))
            best_ts, best_frame = samples[best_idx]
            thumb_name = f"{path.stem}_scene_{seg.scene_index:03d}.jpg"
            thumb_path = _save_thumbnail(best_frame, thumbnails_dir / thumb_name)

            analyzed_scenes.append(
                {
                    "scene_id": f"{path.stem}_scene_{seg.scene_index:03d}",
                    "scene_index": seg.scene_index,
                    "start_sec": seg.start_sec,
                    "end_sec": seg.end_sec,
                    "duration_sec": seg.duration_sec,
                    "thumbnail_path": thumb_path,
                    "thumbnail_timestamp_sec": best_ts,
                    "motion": motion_info,
                    **quality,
                }
            )
    finally:
        cap.release()

    if not analyzed_scenes:
        raise RuntimeError(f"No readable video frames extracted from '{path.name}'")

    return {
        "filename": path.name,
        "path": str(path),
        "duration_sec": info.duration,
        "resolution": {
            "width": v.display_width,
            "height": v.display_height,
            "orientation": v.orientation,
            "rotation": v.rotation,
            "needs_9x16_crop": v.needs_9x16_crop,
        },
        "fps": fps,
        "codec": v.codec_name,
        "has_audio": info.has_audio,
        "scene_count": len(analyzed_scenes),
        "scenes": analyzed_scenes,
    }


def analyze_raw_footage(
    input_paths: list[str | Path] | None = None,
    output_path: str | Path | None = None,
    thumbnails_dir: str | Path | None = None,
    blur_threshold: float = DEFAULT_BLUR_THRESHOLD,
) -> dict[str, Any]:
    """Analyze all raw footage videos and generate clips_metadata.json."""
    sources = [Path(p) for p in input_paths] if input_paths else [RAW_FOOTAGE_DIR]
    thumb_dir = Path(thumbnails_dir or DEFAULT_THUMBNAILS_DIR).expanduser().resolve()

    candidates, skipped = collect_media_files(sources, VIDEO_EXTENSIONS)
    clips: list[dict[str, Any]] = []
    for video_file in candidates:
        try:
            clips.append(
                analyze_video_clip(
                    video_file,
                    thumbnails_dir=thumb_dir,
                    blur_threshold=blur_threshold,
                )
            )
        except Exception as exc:
            skipped.append({"path": str(video_file), "reason": str(exc)})

    all_scenes = [s for clip in clips for s in clip["scenes"]]
    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_directories": [str(s.expanduser().resolve()) for s in sources],
        "thumbnails_dir": str(thumb_dir),
        "status": "ok" if clips else "no_media",
        "summary": {
            "total_files": len(clips),
            "total_scenes": len(all_scenes),
            "usable_scenes": sum(1 for s in all_scenes if s["usable"]),
            "blurry_scenes": sum(1 for s in all_scenes if s["is_blurry"]),
            "low_quality_scenes": sum(1 for s in all_scenes if s["is_low_quality"]),
        },
        "skipped_files": skipped,
        "clips": clips,
    }

    out = Path(output_path or DEFAULT_OUTPUT_PATH).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze Raw-Footage videos for scenes, quality, blur, and thumbnails."
    )
    parser.add_argument(
        "--input",
        nargs="+",
        help="Optional video file(s) or directory (default: Raw-Footage/)",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT_PATH),
        help="Output JSON path (default: Assets/cache/clips_metadata.json)",
    )
    parser.add_argument(
        "--thumbnails-dir",
        default=str(DEFAULT_THUMBNAILS_DIR),
        help="Directory for extracted scene thumbnails",
    )
    parser.add_argument(
        "--blur-threshold",
        type=float,
        default=DEFAULT_BLUR_THRESHOLD,
        help=f"Laplacian variance threshold below which clips are flagged blurry (default: {DEFAULT_BLUR_THRESHOLD})",
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = analyze_raw_footage(
        input_paths=args.input,
        output_path=args.output,
        thumbnails_dir=args.thumbnails_dir,
        blur_threshold=args.blur_threshold,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        sm = report["summary"]
        print(
            f"Scene Analysis [{report['status']}]: {sm['total_files']} file(s), "
            f"{sm['total_scenes']} scene(s) ({sm['usable_scenes']} usable, "
            f"{sm['blurry_scenes']} blurry) -> {args.output}"
        )
        for clip in report["clips"]:
            res = clip["resolution"]
            print(
                f"  - {clip['filename']}: {res['width']}x{res['height']} @ {clip['fps']}fps, "
                f"{clip['duration_sec']}s, {clip['scene_count']} scene(s)"
            )
        for sk in report["skipped_files"]:
            print(f"  [SKIP] {Path(sk['path']).name}: {sk['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
