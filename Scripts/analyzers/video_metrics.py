"""Shared CPU-efficient OpenCV and PySceneDetect video analysis helpers."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scenedetect import open_video, SceneManager
from scenedetect.detectors import AdaptiveDetector


@dataclass(frozen=True)
class SceneSegment:
    """Detected scene segment boundaries within a video file."""

    scene_index: int
    start_sec: float
    end_sec: float
    duration_sec: float
    start_frame: int
    end_frame: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_scenes(
    video_path: str | Path,
    duration_sec: float,
    fps: float,
    min_scene_len_sec: float = 0.35,
    adaptive_threshold: float = 1.9,
    min_content_val: float = 10.0,
) -> list[SceneSegment]:
    """Detect scene cuts using PySceneDetect AdaptiveDetector with single-scene fallback."""
    path = Path(video_path)
    min_frames = max(3, int(round(min_scene_len_sec * max(fps, 1.0))))

    video = open_video(str(path))
    manager = SceneManager()
    manager.add_detector(
        AdaptiveDetector(
            adaptive_threshold=adaptive_threshold,
            min_content_val=min_content_val,
            min_scene_len=min_frames,
        )
    )
    manager.detect_scenes(video=video, show_progress=False)
    scene_list = manager.get_scene_list()

    if not scene_list:
        total_frames = max(1, int(round(duration_sec * max(fps, 1.0))))
        return [
            SceneSegment(
                scene_index=0,
                start_sec=0.0,
                end_sec=round(duration_sec, 3),
                duration_sec=round(duration_sec, 3),
                start_frame=0,
                end_frame=total_frames,
            )
        ]

    segments: list[SceneSegment] = []
    for idx, (start_tc, end_tc) in enumerate(scene_list):
        start_s = round(start_tc.seconds, 3)
        end_s = round(end_tc.seconds, 3)
        segments.append(
            SceneSegment(
                scene_index=idx,
                start_sec=start_s,
                end_sec=end_s,
                duration_sec=round(max(0.0, end_s - start_s), 3),
                start_frame=start_tc.frame_num,
                end_frame=end_tc.frame_num,
            )
        )
    return segments


def _resize_for_analysis(frame: np.ndarray, max_width: int = 320) -> np.ndarray:
    h, w = frame.shape[:2]
    if w <= max_width or w == 0:
        return frame
    scale = max_width / float(w)
    new_h = max(2, int(round(h * scale)))
    return cv2.resize(frame, (max_width, new_h), interpolation=cv2.INTER_AREA)


def score_frame_quality(bgr_frame: np.ndarray) -> dict[str, Any]:
    """Compute sharpness, brightness, contrast, clipping, saturation, and ROI center."""
    small = _resize_for_analysis(bgr_frame, max_width=320)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)

    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    contrast = float(np.std(gray))
    saturation = float(np.mean(hsv[:, :, 1]))
    dark_clip = float(np.mean(gray < 12))
    bright_clip = float(np.mean(gray > 245))

    # Edge-energy weighted focal center for smart 9:16 vertical cropping
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    energy = np.hypot(gx, gy)
    h, w = energy.shape
    total_energy = float(np.sum(energy))
    if total_energy > 1e-6:
        ys, xs = np.indices((h, w))
        roi_x = float(np.sum(xs * energy) / total_energy / max(w, 1))
        roi_y = float(np.sum(ys * energy) / total_energy / max(h, 1))
    else:
        roi_x, roi_y = 0.5, 0.5

    return {
        "sharpness": round(sharpness, 2),
        "brightness": round(brightness, 2),
        "contrast": round(contrast, 2),
        "saturation": round(saturation, 2),
        "dark_clip_ratio": round(dark_clip, 4),
        "bright_clip_ratio": round(bright_clip, 4),
        "roi_x": round(min(max(roi_x, 0.0), 1.0), 3),
        "roi_y": round(min(max(roi_y, 0.0), 1.0), 3),
    }


def classify_motion_from_frames(frames: list[np.ndarray]) -> dict[str, Any]:
    """Estimate camera zoom, pan/tilt, and motion energy via Farneback optical flow."""
    if len(frames) < 2:
        return {
            "motion_type": "static",
            "motion_energy": 0.0,
            "pan_dx": 0.0,
            "pan_dy": 0.0,
            "zoom_score": 0.0,
            "flash_detected": False,
        }

    grays = [cv2.cvtColor(_resize_for_analysis(f, max_width=240), cv2.COLOR_BGR2GRAY) for f in frames]
    h, w = grays[0].shape
    ys, xs = np.mgrid[0:h, 0:w]
    cx, cy = w / 2.0, h / 2.0
    rx = xs - cx
    ry = ys - cy
    rnorm = np.hypot(rx, ry) + 1e-6
    ux = rx / rnorm
    uy = ry / rnorm

    mags: list[float] = []
    dxs: list[float] = []
    dys: list[float] = []
    radial_vals: list[float] = []
    luma_jumps: list[float] = []

    for i in range(len(grays) - 1):
        prev_g, curr_g = grays[i], grays[i + 1]
        luma_jumps.append(abs(float(np.mean(curr_g)) - float(np.mean(prev_g))))
        flow = cv2.calcOpticalFlowFarneback(
            prev_g, curr_g, None, 0.5, 2, 13, 2, 5, 1.1, 0
        )
        fx = flow[:, :, 0]
        fy = flow[:, :, 1]
        dx = float(np.median(fx))
        dy = float(np.median(fy))
        dxs.append(dx)
        dys.append(dy)
        mags.append(float(np.mean(np.hypot(fx, fy))))

        # Subtract global pan before testing radial expansion/contraction
        radial = (fx - dx) * ux + (fy - dy) * uy
        radial_vals.append(float(np.mean(radial)))

    mean_mag = float(np.mean(mags))
    mean_dx = float(np.mean(dxs))
    mean_dy = float(np.mean(dys))
    zoom_score = float(np.mean(radial_vals))
    flash_detected = max(luma_jumps, default=0.0) > 35.0

    if zoom_score > 0.35:
        motion_type = "zoom_in"
    elif zoom_score < -0.35:
        motion_type = "zoom_out"
    elif abs(mean_dx) >= 0.8 and abs(mean_dx) >= abs(mean_dy):
        motion_type = "pan_right" if mean_dx < 0 else "pan_left"
    elif abs(mean_dy) >= 0.8:
        motion_type = "tilt_down" if mean_dy < 0 else "tilt_up"
    elif mean_mag > 1.2:
        motion_type = "handheld_motion"
    else:
        motion_type = "static"

    return {
        "motion_type": motion_type,
        "motion_energy": round(mean_mag, 3),
        "pan_dx": round(mean_dx, 3),
        "pan_dy": round(mean_dy, 3),
        "zoom_score": round(zoom_score, 3),
        "flash_detected": flash_detected,
    }


def detect_text_regions(frames: list[np.ndarray]) -> dict[str, Any]:
    """Detect high-contrast text/subtitle overlay bands across sampled video frames."""
    band_counts = {
        "top_hook": 0,
        "upper_mid": 0,
        "center": 0,
        "lower_third_subtitles": 0,
        "bottom_ui": 0,
    }
    detected_y_centers: list[float] = []
    hook_y_centers: list[float] = []
    subtitle_y_centers: list[float] = []
    coverage_ratios: list[float] = []

    for frame in frames:
        small = _resize_for_analysis(frame, max_width=360)
        h, w = small.shape[:2]
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

        # Horizontal stroke emphasis + morphological dilation to group text words/lines
        grad_x = cv2.Sobel(gray, cv2.CV_8U, 1, 0, ksize=3)
        _, thresh = cv2.threshold(grad_x, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(9, w // 24), 3))
        closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        text_area = 0
        for cnt in contours:
            x, y, bw, bh = cv2.boundingRect(cnt)
            if bw < w * 0.12 or bh < 6 or bh > h * 0.18:
                continue
            aspect = bw / max(bh, 1)
            if aspect < 2.0:
                continue
            roi = closed[y : y + bh, x : x + bw]
            fill_density = float(np.mean(roi > 0))
            if fill_density < 0.25:
                continue

            text_area += bw * bh
            y_center = (y + bh / 2.0) / max(h, 1)
            detected_y_centers.append(round(y_center, 3))

            if y_center < 0.28:
                band_counts["top_hook"] += 1
                hook_y_centers.append(y_center)
            elif y_center < 0.52:
                band_counts["upper_mid"] += 1
            elif y_center < 0.68:
                band_counts["center"] += 1
            elif y_center < 0.88:
                band_counts["lower_third_subtitles"] += 1
                subtitle_y_centers.append(y_center)
            else:
                band_counts["bottom_ui"] += 1

        coverage_ratios.append(text_area / float(max(w * h, 1)))

    total_hits = sum(band_counts.values())
    primary_band = (
        max(band_counts, key=lambda k: band_counts[k]) if total_hits > 0 else "lower_third_subtitles"
    )
    subtitle_y = round(float(np.median(subtitle_y_centers)), 3) if subtitle_y_centers else 0.72
    hook_y = round(float(np.median(hook_y_centers)), 3) if hook_y_centers else 0.18

    return {
        "text_detected": total_hits > 0,
        "primary_text_band": primary_band,
        "band_hit_counts": band_counts,
        "subtitle_y_ratio": subtitle_y,
        "hook_title_y_ratio": hook_y,
        "mean_text_coverage_ratio": round(float(np.mean(coverage_ratios)) if coverage_ratios else 0.0, 4),
    }


def sample_frames_from_segment(
    cap: cv2.VideoCapture,
    start_sec: float,
    end_sec: float,
    num_samples: int = 5,
) -> list[tuple[float, np.ndarray]]:
    """Read evenly spaced frames within [start_sec, end_sec] from an open VideoCapture."""
    duration = max(0.05, end_sec - start_sec)
    count = max(1, num_samples)
    if count == 1:
        timestamps = [start_sec + duration * 0.5]
    else:
        pad = min(0.05, duration * 0.1)
        span_start = start_sec + pad
        span_end = max(span_start, end_sec - pad)
        timestamps = list(np.linspace(span_start, span_end, count))

    samples: list[tuple[float, np.ndarray]] = []
    for ts in timestamps:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(ts) * 1000.0)
        ok, frame = cap.read()
        if ok and frame is not None:
            samples.append((round(float(ts), 3), frame))
    return samples


def collect_media_files(
    sources: Iterable[Path],
    allowed_extensions: set[str],
    ignore_extensions: set[str] | None = None,
) -> tuple[list[Path], list[dict[str, str]]]:
    """Collect supported media files from files/directories and record skipped items."""
    files: list[Path] = []
    skipped: list[dict[str, str]] = []
    ignored = ignore_extensions or set()

    for src in sources:
        resolved = src.expanduser().resolve()
        if not resolved.exists():
            skipped.append({"path": str(resolved), "reason": "Path does not exist"})
            continue
        if resolved.is_file():
            if resolved.suffix.lower() in allowed_extensions:
                files.append(resolved)
            else:
                skipped.append(
                    {"path": str(resolved), "reason": f"Unsupported extension '{resolved.suffix}'"}
                )
        elif resolved.is_dir():
            for child in sorted(resolved.iterdir()):
                if not child.is_file():
                    continue
                ext = child.suffix.lower()
                if ext in allowed_extensions:
                    files.append(child)
                elif ext not in ignored:
                    skipped.append(
                        {"path": str(child), "reason": f"Skipped unsupported '{child.suffix}'"}
                    )
    return files, skipped
