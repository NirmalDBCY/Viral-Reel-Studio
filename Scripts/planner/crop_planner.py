"""Smart 9:16 aspect-preserving crop math respecting subject ROI and Reels safe zones."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from Scripts.config.reels_presets import (
    REELS_FINAL_SAFE_ZONE,
    REELS_PREVIEW_SAFE_ZONE,
    SafeZone,
)

TARGET_ASPECT_9_16 = 9.0 / 16.0


@dataclass(frozen=True)
class CropPlan:
    """Computed non-stretching 9:16 crop parameters in 1080x1920 work coordinates."""

    source_width: int
    source_height: int
    work_width: int
    work_height: int
    scaled_width: int
    scaled_height: int
    scale_filter: str
    crop_width: int
    crop_height: int
    crop_x: int
    crop_y: int
    roi_x: float
    roi_y: float
    post_crop_subject_x_norm: float
    post_crop_subject_y_norm: float
    subject_in_safe_zone: bool

    def for_output(self, out_width: int, out_height: int) -> dict[str, Any]:
        """Scale crop coordinates proportionally for preview (540x960) or final (1080x1920)."""
        ratio = out_width / float(self.work_width)
        return {
            "output_width": out_width,
            "output_height": out_height,
            "crop_x": int(round(self.crop_x * ratio)),
            "crop_y": int(round(self.crop_y * ratio)),
            "crop_width": out_width,
            "crop_height": out_height,
            "subject_x_px": int(round(self.post_crop_subject_x_norm * out_width)),
            "subject_y_px": int(round(self.post_crop_subject_y_norm * out_height)),
            "subject_in_safe_zone": self.subject_in_safe_zone,
        }

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["preview_540x960"] = self.for_output(
            REELS_PREVIEW_SAFE_ZONE.canvas_width,
            REELS_PREVIEW_SAFE_ZONE.canvas_height,
        )
        data["final_1080x1920"] = self.for_output(
            REELS_FINAL_SAFE_ZONE.canvas_width,
            REELS_FINAL_SAFE_ZONE.canvas_height,
        )
        return data


def _even_round(value: float) -> int:
    rounded = max(2, int(round(value)))
    return rounded if rounded % 2 == 0 else rounded + 1


def compute_smart_9x16_crop(
    src_width: int,
    src_height: int,
    roi_x: float = 0.5,
    roi_y: float = 0.5,
    safe_zone: SafeZone = REELS_FINAL_SAFE_ZONE,
) -> CropPlan:
    """Compute aspect-preserving 9:16 scale+crop targeting 1080x1920 work space."""
    if src_width <= 0 or src_height <= 0:
        raise ValueError(f"Invalid source dimensions: {src_width}x{src_height}")

    rx = min(max(float(roi_x), 0.0), 1.0)
    ry = min(max(float(roi_y), 0.0), 1.0)

    work_w = safe_zone.canvas_width
    work_h = safe_zone.canvas_height
    src_aspect = src_width / float(src_height)

    if src_aspect > TARGET_ASPECT_9_16:
        # Landscape, square, or wider-than-9:16: fit height=work_h, crop width=work_w
        scaled_h = work_h
        scaled_w = max(work_w, _even_round(src_width * (work_h / float(src_height))))
        scale_filter = f"scale=-2:{work_h}:flags=lanczos"

        # Bias horizontal target toward safe-zone center while preserving ROI
        safe_center_x_offset = safe_zone.center_x
        desired_x = rx * scaled_w - safe_center_x_offset
        crop_x = int(round(max(0.0, min(float(scaled_w - work_w), desired_x))))
        crop_y = 0
    else:
        # 9:16 or taller: fit width=work_w, crop height=work_h
        scaled_w = work_w
        scaled_h = max(work_h, _even_round(src_height * (work_w / float(src_width))))
        scale_filter = f"scale={work_w}:-2:flags=lanczos"

        # Bias vertical placement so focal subject sits inside Reels safe-zone center_y
        desired_y = ry * scaled_h - safe_zone.center_y
        crop_y = int(round(max(0.0, min(float(scaled_h - work_h), desired_y))))
        crop_x = 0

    subj_x_px = rx * scaled_w - crop_x
    subj_y_px = ry * scaled_h - crop_y
    subj_x_norm = round(min(max(subj_x_px / float(work_w), 0.0), 1.0), 3)
    subj_y_norm = round(min(max(subj_y_px / float(work_h), 0.0), 1.0), 3)

    in_safe = (
        safe_zone.x <= subj_x_px <= (safe_zone.x + safe_zone.width)
        and safe_zone.y <= subj_y_px <= (safe_zone.y + safe_zone.height)
    )

    return CropPlan(
        source_width=src_width,
        source_height=src_height,
        work_width=work_w,
        work_height=work_h,
        scaled_width=scaled_w,
        scaled_height=scaled_h,
        scale_filter=scale_filter,
        crop_width=work_w,
        crop_height=work_h,
        crop_x=crop_x,
        crop_y=crop_y,
        roi_x=round(rx, 3),
        roi_y=round(ry, 3),
        post_crop_subject_x_norm=subj_x_norm,
        post_crop_subject_y_norm=subj_y_norm,
        subject_in_safe_zone=in_safe,
    )
