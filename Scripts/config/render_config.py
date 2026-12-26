"""User-configurable settings for Phase 4 lyrics, typography, audio, and final export."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any

QUALITY_PROFILES: dict[str, dict[str, Any]] = {
    "draft": {"preset": "ultrafast", "crf": 24, "audio_bitrate": "128k"},
    "standard": {"preset": "fast", "crf": 20, "audio_bitrate": "192k"},
    "high": {"preset": "medium", "crf": 18, "audio_bitrate": "192k"},
}


@dataclass
class RenderUserConfig:
    """Configurable user preferences for final Reel rendering."""

    duration_sec: float | None = None
    width: int = 1080
    height: int = 1920
    fps: int = 30
    subtitle_language: str = "auto"  # auto | en | ta | bilingual
    font_family: str | None = None
    font_size: int = 64
    primary_color: str = "#FFFFFF"
    highlight_color: str = "#FFD400"
    outline_color: str = "#000000"
    glow_color: str = "#00E5FF"
    animation_style: str = "karaoke_pop"  # karaoke_pop | karaoke_glow | fade_slide
    subtitle_position: str = "auto"  # auto | bottom | center | top
    transition_duration_sec: float = 0.25
    music_volume: float = 0.85
    duck_music: bool = True
    output_quality: str = "high"  # draft | standard | high

    def validate(self) -> None:
        if self.width <= 0 or self.height <= 0 or self.width % 2 != 0 or self.height % 2 != 0:
            raise ValueError(f"Resolution must be positive even integers, got {self.width}x{self.height}")
        if self.fps <= 0:
            raise ValueError(f"FPS must be positive, got {self.fps}")
        if self.font_size < 16 or self.font_size > 200:
            raise ValueError(f"font_size out of range (16..200): {self.font_size}")
        if self.output_quality not in QUALITY_PROFILES:
            raise ValueError(
                f"Invalid output_quality '{self.output_quality}'; expected {list(QUALITY_PROFILES)}"
            )
        if self.animation_style not in {"karaoke_pop", "karaoke_glow", "fade_slide"}:
            raise ValueError(f"Unsupported animation_style '{self.animation_style}'")
        if self.subtitle_position not in {"auto", "bottom", "center", "top"}:
            raise ValueError(f"Unsupported subtitle_position '{self.subtitle_position}'")
        if not (0.0 <= self.music_volume <= 2.0):
            raise ValueError(f"music_volume must be in [0.0, 2.0], got {self.music_volume}")
        if self.transition_duration_sec < 0.0:
            raise ValueError("transition_duration_sec cannot be negative")

    def quality_params(self) -> dict[str, Any]:
        self.validate()
        return dict(QUALITY_PROFILES[self.output_quality])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, path: str | Path) -> "RenderUserConfig":
        data = json.loads(Path(path).expanduser().resolve().read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Render config JSON must be an object")
        valid_keys = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        cfg = cls(**filtered)
        cfg.validate()
        return cfg
