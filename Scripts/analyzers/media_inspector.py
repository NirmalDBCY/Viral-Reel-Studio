"""FFprobe-based media inspection utility."""

from dataclasses import asdict, dataclass
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".opus"}


@dataclass(frozen=True)
class VideoStreamInfo:
    """Normalized metadata for the primary video stream."""

    codec_name: str
    coded_width: int
    coded_height: int
    display_width: int
    display_height: int
    rotation: int
    fps: float
    avg_fps: float
    is_vfr: bool
    pix_fmt: str | None
    color_space: str | None
    sample_aspect_ratio: str | None
    display_aspect_ratio: str | None
    bit_rate: int | None
    orientation: str
    needs_9x16_crop: bool


@dataclass(frozen=True)
class AudioStreamInfo:
    """Normalized metadata for the primary audio stream."""

    codec_name: str
    sample_rate: int
    channels: int
    channel_layout: str | None
    bit_rate: int | None


@dataclass(frozen=True)
class MediaInspection:
    """Complete media inspection result returned by ffprobe."""

    path: str
    format_name: str
    duration: float
    size_bytes: int
    bit_rate: int | None
    has_video: bool
    has_audio: bool
    video: VideoStreamInfo | None
    audio: AudioStreamInfo | None

    def to_dict(self) -> dict[str, Any]:
        """Convert inspection metadata into a JSON-serializable dictionary."""
        return asdict(self)


def _parse_fraction(value: str | None) -> float:
    if not value or value in {"0/0", "N/A"}:
        return 0.0
    try:
        return float(Fraction(value))
    except (ValueError, ZeroDivisionError):
        return 0.0


def _parse_int(value: Any) -> int | None:
    if value is None or value == "N/A":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _extract_rotation(stream: dict[str, Any]) -> int:
    tags = stream.get("tags") or {}
    if "rotate" in tags:
        rot = _parse_int(tags.get("rotate"))
        if rot is not None:
            return rot % 360

    for side in stream.get("side_data_list") or []:
        if "rotation" in side:
            rot = _parse_int(side.get("rotation"))
            if rot is not None:
                return rot % 360
    return 0


def _classify_orientation(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "unknown"
    if height > width:
        return "portrait"
    if width > height:
        return "landscape"
    return "square"


def inspect_media(file_path: str | Path) -> MediaInspection:
    """Inspect a single video or audio file with ffprobe."""
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Media file not found: {path}")

    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        raise RuntimeError("ffprobe binary not found on PATH")

    cmd = [
        ffprobe_bin,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        stderr = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise RuntimeError(f"ffprobe failed for {path.name}: {stderr}")

    payload = json.loads(proc.stdout)
    fmt = payload.get("format") or {}
    streams = payload.get("streams") or []

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    video_info: VideoStreamInfo | None = None
    if video_stream is not None:
        coded_w = int(video_stream.get("width") or 0)
        coded_h = int(video_stream.get("height") or 0)
        rotation = _extract_rotation(video_stream)
        if rotation in (90, 270):
            disp_w, disp_h = coded_h, coded_w
        else:
            disp_w, disp_h = coded_w, coded_h

        r_fps = _parse_fraction(video_stream.get("r_frame_rate"))
        avg_fps = _parse_fraction(video_stream.get("avg_frame_rate"))
        is_vfr = abs(r_fps - avg_fps) > 0.25 if (r_fps > 0 and avg_fps > 0) else False

        target_ratio = 9.0 / 16.0
        actual_ratio = (disp_w / disp_h) if disp_h > 0 else 0.0
        needs_crop = abs(actual_ratio - target_ratio) > 0.02

        video_info = VideoStreamInfo(
            codec_name=str(video_stream.get("codec_name") or "unknown"),
            coded_width=coded_w,
            coded_height=coded_h,
            display_width=disp_w,
            display_height=disp_h,
            rotation=rotation,
            fps=round(r_fps, 3),
            avg_fps=round(avg_fps, 3),
            is_vfr=is_vfr,
            pix_fmt=video_stream.get("pix_fmt"),
            color_space=video_stream.get("color_space"),
            sample_aspect_ratio=video_stream.get("sample_aspect_ratio"),
            display_aspect_ratio=video_stream.get("display_aspect_ratio"),
            bit_rate=_parse_int(video_stream.get("bit_rate")),
            orientation=_classify_orientation(disp_w, disp_h),
            needs_9x16_crop=needs_crop,
        )

    audio_info: AudioStreamInfo | None = None
    if audio_stream is not None:
        audio_info = AudioStreamInfo(
            codec_name=str(audio_stream.get("codec_name") or "unknown"),
            sample_rate=_parse_int(audio_stream.get("sample_rate")) or 0,
            channels=_parse_int(audio_stream.get("channels")) or 0,
            channel_layout=audio_stream.get("channel_layout"),
            bit_rate=_parse_int(audio_stream.get("bit_rate")),
        )

    return MediaInspection(
        path=str(path),
        format_name=str(fmt.get("format_name") or "unknown"),
        duration=round(float(fmt.get("duration") or 0.0), 3),
        size_bytes=_parse_int(fmt.get("size")) or path.stat().st_size,
        bit_rate=_parse_int(fmt.get("bit_rate")),
        has_video=video_info is not None,
        has_audio=audio_info is not None,
        video=video_info,
        audio=audio_info,
    )


def inspect_directory(
    directory: str | Path,
    allowed_extensions: set[str] | None = None,
) -> list[MediaInspection]:
    """Inspect all supported media files in a directory sorted by filename."""
    dir_path = Path(directory).expanduser().resolve()
    if not dir_path.is_dir():
        raise FileNotFoundError(f"Directory not found: {dir_path}")

    exts = allowed_extensions or (VIDEO_EXTENSIONS | AUDIO_EXTENSIONS)
    results: list[MediaInspection] = []
    for entry in sorted(dir_path.iterdir()):
        if entry.is_file() and entry.suffix.lower() in exts:
            results.append(inspect_media(entry))
    return results
