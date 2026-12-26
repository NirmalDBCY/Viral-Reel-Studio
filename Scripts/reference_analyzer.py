#!/usr/bin/env python3
"""Style-Reference video analyzer generating style_profile.json."""

from __future__ import annotations

import argparse
from collections import Counter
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
    SceneSegment,
    classify_motion_from_frames,
    collect_media_files,
    detect_scenes,
    detect_text_regions,
    sample_frames_from_segment,
    score_frame_quality,
)
from Scripts.beat_analyzer import analyze_audio_file  # noqa: E402
from Scripts.config.paths import CACHE_DIR, STYLE_REFERENCE_DIR  # noqa: E402
from Scripts.config.reels_presets import REELS_FINAL_SAFE_ZONE  # noqa: E402

DEFAULT_OUTPUT_PATH = CACHE_DIR / "style_profile.json"


def _classify_transition(
    cap: cv2.VideoCapture,
    cut_sec: float,
    fps: float,
) -> str:
    """Classify a cut boundary as hard_cut, dissolve_or_fade, or flash_cut."""
    step = max(0.04, 1.0 / max(fps, 1.0))
    offsets = [-2 * step, -step, 0.0, step]
    frames: list[np.ndarray] = []
    for off in offsets:
        ts = max(0.0, cut_sec + off)
        cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
        ok, frame = cap.read()
        if ok and frame is not None:
            frames.append(cv2.resize(frame, (160, 160), interpolation=cv2.INTER_AREA))

    if len(frames) < 3:
        return "hard_cut"

    lumas = [float(np.mean(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY))) for f in frames]
    if max(lumas) - min(lumas) > 45.0 and max(lumas) > 190.0:
        return "flash_cut"

    # Compare pre-cut and post-cut histograms across boundary
    h_pre = cv2.calcHist([frames[0]], [0, 1, 2], None, [8, 8, 8], [0, 256, 0, 256, 0, 256])
    h_mid = cv2.calcHist([frames[len(frames) // 2]], [0, 1, 2], None, [8, 8, 8], [0, 256, 0, 256, 0, 256])
    h_post = cv2.calcHist([frames[-1]], [0, 1, 2], None, [8, 8, 8], [0, 256, 0, 256, 0, 256])
    cv2.normalize(h_pre, h_pre)
    cv2.normalize(h_mid, h_mid)
    cv2.normalize(h_post, h_post)

    sim_pre_mid = float(cv2.compareHist(h_pre, h_mid, cv2.HISTCMP_CORREL))
    sim_mid_post = float(cv2.compareHist(h_mid, h_post, cv2.HISTCMP_CORREL))
    sim_pre_post = float(cv2.compareHist(h_pre, h_post, cv2.HISTCMP_CORREL))

    if min(lumas) < 20.0 or (sim_pre_mid > 0.65 and sim_mid_post > 0.65 and sim_pre_post < 0.75):
        return "dissolve_or_fade"
    return "hard_cut"


def _classify_pacing(mean_shot_sec: float) -> str:
    if mean_shot_sec <= 1.1:
        return "fast"
    if mean_shot_sec <= 2.4:
        return "medium"
    return "cinematic"


def analyze_reference_video(video_path: str | Path) -> dict[str, Any]:
    """Extract pacing, transitions, camera motion, visual style, and text layout from a reference clip."""
    path = Path(video_path).expanduser().resolve()
    info = inspect_media(path)
    if not info.has_video or info.video is None or info.duration <= 0.0:
        raise ValueError(f"File '{path.name}' has no valid video stream")

    v = info.video
    fps = v.avg_fps if v.avg_fps > 0 else (v.fps if v.fps > 0 else 30.0)
    scenes: list[SceneSegment] = detect_scenes(path, duration_sec=info.duration, fps=fps)

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open '{path.name}'")

    scene_durations = [s.duration_sec for s in scenes if s.duration_sec > 0]
    transitions: list[str] = []
    motion_counts: Counter[str] = Counter()
    all_sampled_frames: list[np.ndarray] = []
    visual_metrics: list[dict[str, Any]] = []
    flash_events = 0

    try:
        for idx, seg in enumerate(scenes):
            if idx > 0:
                transitions.append(_classify_transition(cap, seg.start_sec, fps))

            samples = sample_frames_from_segment(cap, seg.start_sec, seg.end_sec, num_samples=5)
            if not samples:
                continue
            frames = [frame for _, frame in samples]
            all_sampled_frames.extend(frames[::2] if len(frames) > 2 else frames)

            motion = classify_motion_from_frames(frames)
            motion_counts[motion["motion_type"]] += 1
            if motion["flash_detected"]:
                flash_events += 1

            for frame in frames:
                visual_metrics.append(score_frame_quality(frame))
    finally:
        cap.release()

    text_layout = detect_text_regions(all_sampled_frames)
    mean_shot = round(float(np.mean(scene_durations)), 3) if scene_durations else round(info.duration, 3)
    median_shot = round(float(np.median(scene_durations)), 3) if scene_durations else round(info.duration, 3)
    hook_dur = round(float(np.mean(scene_durations[:2])), 3) if scene_durations else round(info.duration, 3)
    cuts_per_min = round((max(0, len(scenes) - 1) / max(info.duration, 0.1)) * 60.0, 2)

    sub_y_px = round(text_layout["subtitle_y_ratio"] * REELS_FINAL_SAFE_ZONE.canvas_height)
    safe_zone_ok = (
        REELS_FINAL_SAFE_ZONE.margin_top
        <= sub_y_px
        <= (REELS_FINAL_SAFE_ZONE.canvas_height - REELS_FINAL_SAFE_ZONE.margin_bottom)
    )

    audio_bpm: float | None = None
    if info.has_audio:
        try:
            beat_info = analyze_audio_file(path)
            if not beat_info.get("is_silent") and beat_info.get("bpm", 0.0) > 0:
                audio_bpm = float(beat_info["bpm"])
        except Exception:
            audio_bpm = None

    transition_counts = dict(Counter(transitions))
    return {
        "filename": path.name,
        "path": str(path),
        "duration_sec": info.duration,
        "resolution": {
            "width": v.display_width,
            "height": v.display_height,
            "orientation": v.orientation,
        },
        "fps": fps,
        "scene_count": len(scenes),
        "scene_durations_sec": scene_durations,
        "pacing": {
            "style": _classify_pacing(mean_shot),
            "mean_shot_duration_sec": mean_shot,
            "median_shot_duration_sec": median_shot,
            "hook_shot_duration_sec": hook_dur,
            "cuts_per_minute": cuts_per_min,
        },
        "transitions": {
            "sequence": transitions,
            "counts": transition_counts,
            "dominant": Counter(transitions).most_common(1)[0][0] if transitions else "hard_cut",
        },
        "camera_motion": {
            "counts": dict(motion_counts),
            "dominant": motion_counts.most_common(1)[0][0] if motion_counts else "static",
            "flash_effect_count": flash_events,
        },
        "visual_style": {
            "mean_brightness": round(float(np.mean([m["brightness"] for m in visual_metrics])), 2)
            if visual_metrics
            else 0.0,
            "mean_contrast": round(float(np.mean([m["contrast"] for m in visual_metrics])), 2)
            if visual_metrics
            else 0.0,
            "mean_saturation": round(float(np.mean([m["saturation"] for m in visual_metrics])), 2)
            if visual_metrics
            else 0.0,
        },
        "text_placement": {
            **text_layout,
            "recommended_subtitle_y_px_1080x1920": sub_y_px,
            "within_reels_safe_zone": safe_zone_ok,
        },
        "estimated_bpm": audio_bpm,
    }


def _aggregate_profiles(videos: list[dict[str, Any]]) -> dict[str, Any]:
    if not videos:
        return {
            "target_duration_sec": 15.0,
            "pacing_style": "fast",
            "target_shot_duration_sec": 1.2,
            "hook_shot_duration_sec": 0.9,
            "cuts_per_minute": 45.0,
            "preferred_transitions": ["hard_cut", "dissolve_or_fade"],
            "dominant_camera_motion": "zoom_in",
            "visual_style": {
                "mean_brightness": 120.0,
                "mean_contrast": 48.0,
                "mean_saturation": 95.0,
            },
            "typography_layout": {
                "primary_text_band": "lower_third_subtitles",
                "subtitle_y_ratio": 0.72,
                "hook_title_y_ratio": 0.18,
                "safe_zone_aligned": True,
            },
            "estimated_bpm": 120.0,
        }

    trans_counter: Counter[str] = Counter()
    motion_counter: Counter[str] = Counter()
    band_counter: Counter[str] = Counter()
    bpms = [v["estimated_bpm"] for v in videos if v.get("estimated_bpm")]

    for v in videos:
        for k, count in v["transitions"]["counts"].items():
            trans_counter[k] += count
        for k, count in v["camera_motion"]["counts"].items():
            motion_counter[k] += count
        band_counter[v["text_placement"]["primary_text_band"]] += 1

    mean_shot = round(float(np.mean([v["pacing"]["mean_shot_duration_sec"] for v in videos])), 3)
    return {
        "target_duration_sec": round(float(np.median([v["duration_sec"] for v in videos])), 2),
        "pacing_style": _classify_pacing(mean_shot),
        "target_shot_duration_sec": mean_shot,
        "hook_shot_duration_sec": round(
            float(np.mean([v["pacing"]["hook_shot_duration_sec"] for v in videos])), 3
        ),
        "cuts_per_minute": round(
            float(np.mean([v["pacing"]["cuts_per_minute"] for v in videos])), 2
        ),
        "preferred_transitions": [k for k, _ in trans_counter.most_common(3)] or ["hard_cut"],
        "dominant_camera_motion": motion_counter.most_common(1)[0][0] if motion_counter else "static",
        "visual_style": {
            "mean_brightness": round(
                float(np.mean([v["visual_style"]["mean_brightness"] for v in videos])), 2
            ),
            "mean_contrast": round(
                float(np.mean([v["visual_style"]["mean_contrast"] for v in videos])), 2
            ),
            "mean_saturation": round(
                float(np.mean([v["visual_style"]["mean_saturation"] for v in videos])), 2
            ),
        },
        "typography_layout": {
            "primary_text_band": band_counter.most_common(1)[0][0]
            if band_counter
            else "lower_third_subtitles",
            "subtitle_y_ratio": round(
                float(np.median([v["text_placement"]["subtitle_y_ratio"] for v in videos])), 3
            ),
            "hook_title_y_ratio": round(
                float(np.median([v["text_placement"]["hook_title_y_ratio"] for v in videos])), 3
            ),
            "safe_zone_aligned": all(
                v["text_placement"]["within_reels_safe_zone"] for v in videos
            ),
        },
        "estimated_bpm": round(float(np.median(bpms)), 2) if bpms else None,
    }


def analyze_references(
    input_paths: list[str | Path] | None = None,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Analyze Style-Reference videos and generate style_profile.json."""
    sources = [Path(p) for p in input_paths] if input_paths else [STYLE_REFERENCE_DIR]
    candidates, skipped = collect_media_files(sources, VIDEO_EXTENSIONS)

    videos: list[dict[str, Any]] = []
    for ref_file in candidates:
        try:
            videos.append(analyze_reference_video(ref_file))
        except Exception as exc:
            skipped.append({"path": str(ref_file), "reason": str(exc)})

    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_directories": [str(s.expanduser().resolve()) for s in sources],
        "status": "ok" if videos else "no_media",
        "analyzed_count": len(videos),
        "skipped_files": skipped,
        "aggregated_profile": _aggregate_profiles(videos),
        "videos": videos,
    }

    out = Path(output_path or DEFAULT_OUTPUT_PATH).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze Style-Reference videos to build style_profile.json."
    )
    parser.add_argument(
        "--input",
        nargs="+",
        help="Optional reference video file(s) or directory (default: Style-Reference/)",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT_PATH),
        help="Output JSON path (default: Assets/cache/style_profile.json)",
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = analyze_references(input_paths=args.input, output_path=args.output)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        agg = report["aggregated_profile"]
        print(
            f"Reference Analysis [{report['status']}]: {report['analyzed_count']} video(s) -> {args.output}"
        )
        print(
            f"  Style: {agg['pacing_style']} pacing, ~{agg['target_shot_duration_sec']}s/shot, "
            f"motion={agg['dominant_camera_motion']}, "
            f"text_band={agg['typography_layout']['primary_text_band']}"
        )
        for sk in report["skipped_files"]:
            print(f"  [SKIP] {Path(sk['path']).name}: {sk['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
