"""Runtime hardware acceleration and FFmpeg codec capability probe."""

from dataclasses import asdict, dataclass
from pathlib import Path
import shutil
import subprocess
from typing import Any


@dataclass(frozen=True)
class HardwareProbeResult:
    """Observed FFmpeg, CPU encoder fallback, and VAAPI acceleration readiness."""

    ffmpeg_path: str | None
    ffprobe_path: str | None
    ffmpeg_version: str | None
    libx264_available: bool
    vainfo_path: str | None
    dri_render_node: str | None
    vaapi_encode_working: bool
    vaapi_error: str | None
    recommended_preview_codec: str
    recommended_final_codec: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize hardware probe status to dictionary."""
        return asdict(self)


def _check_libx264(ffmpeg_bin: str) -> bool:
    proc = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        check=False,
    )
    return "libx264" in proc.stdout


def _probe_vaapi(ffmpeg_bin: str, render_node: str) -> tuple[bool, str | None]:
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-init_hw_device",
        f"vaapi=va:{render_node}",
        "-f",
        "lavfi",
        "-i",
        "testsrc=size=128x128:rate=1",
        "-t",
        "0.1",
        "-vf",
        "format=nv12,hwupload",
        "-c:v",
        "h264_vaapi",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode == 0:
        return True, None
    lines = [line.strip() for line in proc.stderr.splitlines() if line.strip()]
    return False, lines[-1] if lines else f"exit code {proc.returncode}"


def probe_hardware() -> HardwareProbeResult:
    """Detect FFmpeg, libx264 fallback, and live VAAPI encoding support."""
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    vainfo_bin = shutil.which("vainfo")
    render_node = "/dev/dri/renderD128" if Path("/dev/dri/renderD128").exists() else None

    ffmpeg_version: str | None = None
    libx264_ok = False
    vaapi_ok = False
    vaapi_err: str | None = None

    if ffmpeg_bin:
        ver_proc = subprocess.run(
            [ffmpeg_bin, "-version"], capture_output=True, text=True, check=False
        )
        if ver_proc.returncode == 0 and ver_proc.stdout:
            ffmpeg_version = ver_proc.stdout.splitlines()[0].strip()
        libx264_ok = _check_libx264(ffmpeg_bin)
        if render_node:
            vaapi_ok, vaapi_err = _probe_vaapi(ffmpeg_bin, render_node)
        else:
            vaapi_err = "No /dev/dri/renderD128 device node found"
    else:
        vaapi_err = "ffmpeg binary not found"

    preview_codec = "h264_vaapi" if vaapi_ok else "libx264"
    final_codec = "libx264"

    return HardwareProbeResult(
        ffmpeg_path=ffmpeg_bin,
        ffprobe_path=ffprobe_bin,
        ffmpeg_version=ffmpeg_version,
        libx264_available=libx264_ok,
        vainfo_path=vainfo_bin,
        dri_render_node=render_node,
        vaapi_encode_working=vaapi_ok,
        vaapi_error=vaapi_err,
        recommended_preview_codec=preview_codec,
        recommended_final_codec=final_codec,
    )
