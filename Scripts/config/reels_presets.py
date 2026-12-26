"""Instagram Reels safe-zone geometry and encoding presets."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class SafeZone:
    """Safe-zone margins and derived UI-free bounding box for 9:16 vertical video."""

    canvas_width: int
    canvas_height: int
    margin_top: int
    margin_bottom: int
    margin_left: int
    margin_right: int

    @property
    def x(self) -> int:
        return self.margin_left

    @property
    def y(self) -> int:
        return self.margin_top

    @property
    def width(self) -> int:
        return self.canvas_width - self.margin_left - self.margin_right

    @property
    def height(self) -> int:
        return self.canvas_height - self.margin_top - self.margin_bottom

    @property
    def center_x(self) -> int:
        return self.x + self.width // 2

    @property
    def center_y(self) -> int:
        return self.y + self.height // 2

    def subtitle_band(self, height_ratio: float = 0.22) -> dict[str, int]:
        """Return the recommended lower-third subtitle box inside the safe zone."""
        band_h = max(1, int(self.height * height_ratio))
        band_y = self.y + self.height - band_h
        return {
            "x": self.x,
            "y": band_y,
            "width": self.width,
            "height": band_h,
            "center_x": self.center_x,
            "center_y": band_y + band_h // 2,
        }

    def ass_margins(self) -> dict[str, int]:
        """Return libass MarginL/MarginR/MarginV values matching the safe zone."""
        return {
            "PlayResX": self.canvas_width,
            "PlayResY": self.canvas_height,
            "MarginL": self.margin_left,
            "MarginR": self.margin_right,
            "MarginV": self.margin_bottom,
            "MarginTop": self.margin_top,
        }

    def contains_box(self, x: int, y: int, width: int, height: int) -> bool:
        """Check whether a UI element rectangle lies completely inside the safe zone."""
        if width <= 0 or height <= 0:
            return False
        return (
            x >= self.x
            and y >= self.y
            and (x + width) <= (self.x + self.width)
            and (y + height) <= (self.y + self.height)
        )

    def scaled(self, scale: float) -> "SafeZone":
        """Return a proportionally scaled safe zone (e.g., 0.5 for 540x960 preview)."""
        if scale <= 0:
            raise ValueError("scale must be positive")
        return SafeZone(
            canvas_width=round(self.canvas_width * scale),
            canvas_height=round(self.canvas_height * scale),
            margin_top=round(self.margin_top * scale),
            margin_bottom=round(self.margin_bottom * scale),
            margin_left=round(self.margin_left * scale),
            margin_right=round(self.margin_right * scale),
        )

    def to_dict(self) -> dict[str, object]:
        """Serialize safe-zone dimensions, bounding box, subtitle band, and ASS margins."""
        data = asdict(self)
        data["safe_box"] = {
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "center_x": self.center_x,
            "center_y": self.center_y,
        }
        data["subtitle_band"] = self.subtitle_band()
        data["ass_margins"] = self.ass_margins()
        return data


REELS_FINAL_SAFE_ZONE = SafeZone(
    canvas_width=1080,
    canvas_height=1920,
    margin_top=220,
    margin_bottom=380,
    margin_left=60,
    margin_right=140,
)

REELS_PREVIEW_SAFE_ZONE = REELS_FINAL_SAFE_ZONE.scaled(0.5)


@dataclass(frozen=True)
class EncodePreset:
    """Video/audio encoding preset definition."""

    name: str
    width: int
    height: int
    fps: int
    video_codec: str
    preset: str
    crf: int
    pixel_format: str
    audio_codec: str
    audio_bitrate: str
    audio_sample_rate: int
    target_lufs: float
    true_peak_db: float


PREVIEW_CPU_PRESET = EncodePreset(
    name="preview_cpu",
    width=540,
    height=960,
    fps=30,
    video_codec="libx264",
    preset="ultrafast",
    crf=28,
    pixel_format="yuv420p",
    audio_codec="aac",
    audio_bitrate="128k",
    audio_sample_rate=48000,
    target_lufs=-14.0,
    true_peak_db=-1.0,
)

PREVIEW_VAAPI_PRESET = EncodePreset(
    name="preview_vaapi",
    width=540,
    height=960,
    fps=30,
    video_codec="h264_vaapi",
    preset="fast",
    crf=24,
    pixel_format="nv12",
    audio_codec="aac",
    audio_bitrate="128k",
    audio_sample_rate=48000,
    target_lufs=-14.0,
    true_peak_db=-1.0,
)

FINAL_CPU_PRESET = EncodePreset(
    name="final_cpu",
    width=1080,
    height=1920,
    fps=30,
    video_codec="libx264",
    preset="medium",
    crf=18,
    pixel_format="yuv420p",
    audio_codec="aac",
    audio_bitrate="192k",
    audio_sample_rate=48000,
    target_lufs=-14.0,
    true_peak_db=-1.0,
)
