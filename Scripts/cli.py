#!/usr/bin/env python3
"""Viral Reel Studio CLI (Phase 1 Foundation)."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.analyzers.media_inspector import (  # noqa: E402
    AUDIO_EXTENSIONS,
    VIDEO_EXTENSIONS,
    inspect_directory,
    inspect_media,
)
from Scripts.config.music_manifest import validate_manifest  # noqa: E402
from Scripts.config.paths import (  # noqa: E402
    ASSETS_DIR,
    AUDIO_DIR,
    CACHE_DIR,
    DEFAULT_MUSIC_MANIFEST,
    EXPORT_DIR,
    FINAL_EXPORT_DIR,
    FONTS_DIR,
    OVERLAYS_DIR,
    PREVIEWS_DIR,
    RAW_FOOTAGE_DIR,
    SCRIPTS_DIR,
    STYLE_REFERENCE_DIR,
)
from Scripts.config.reels_presets import (  # noqa: E402
    FINAL_CPU_PRESET,
    PREVIEW_CPU_PRESET,
    PREVIEW_VAAPI_PRESET,
    REELS_FINAL_SAFE_ZONE,
    REELS_PREVIEW_SAFE_ZONE,
)
from Scripts.renderer.hw_probe import probe_hardware  # noqa: E402

REQUIRED_PYTHON_MODULES = (
    "cv2",
    "PIL",
    "librosa",
    "soundfile",
    "scenedetect",
    "whisper",
    "edge_tts",
    "torch",
    "numpy",
)

FOLDER_ALIAS_MAP = {
    "raw": (RAW_FOOTAGE_DIR, VIDEO_EXTENSIONS),
    "reference": (STYLE_REFERENCE_DIR, VIDEO_EXTENSIONS),
    "audio": (AUDIO_DIR, AUDIO_EXTENSIONS),
}


def _check_python_modules() -> dict[str, bool]:
    return {mod: importlib.util.find_spec(mod) is not None for mod in REQUIRED_PYTHON_MODULES}


def _check_directories() -> dict[str, bool]:
    dirs = {
        "Raw-Footage": RAW_FOOTAGE_DIR,
        "Style-Reference": STYLE_REFERENCE_DIR,
        "Assets": ASSETS_DIR,
        "Assets/audio": AUDIO_DIR,
        "Assets/fonts": FONTS_DIR,
        "Assets/overlays": OVERLAYS_DIR,
        "Assets/cache": CACHE_DIR,
        "Export": EXPORT_DIR,
        "Export/previews": PREVIEWS_DIR,
        "Export/final": FINAL_EXPORT_DIR,
        "Scripts": SCRIPTS_DIR,
    }
    return {label: path.is_dir() for label, path in dirs.items()}


def _cmd_env(args: argparse.Namespace) -> int:
    hw = probe_hardware()
    py_mods = _check_python_modules()
    dirs = _check_directories()
    payload: dict[str, Any] = {
        "python_executable": sys.executable,
        "python_version": sys.version.split()[0],
        "python_modules": py_mods,
        "hardware": hw.to_dict(),
        "directories": dirs,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Python: {payload['python_version']} ({payload['python_executable']})")
        print("Python modules:")
        for mod, ok in py_mods.items():
            print(f"  - {mod}: {'OK' if ok else 'MISSING'}")
        print("FFmpeg / Hardware:")
        print(f"  - ffmpeg: {hw.ffmpeg_version or 'MISSING'}")
        print(f"  - libx264 fallback: {'OK' if hw.libx264_available else 'MISSING'}")
        print(
            f"  - VAAPI ({hw.dri_render_node or 'no node'}): "
            f"{'OK' if hw.vaapi_encode_working else f'UNAVAILABLE ({hw.vaapi_error})'}"
        )
        print(
            f"  - Recommended codecs -> preview: {hw.recommended_preview_codec}, "
            f"final: {hw.recommended_final_codec}"
        )
        print("Directories:")
        for label, exists in dirs.items():
            print(f"  - {label}: {'OK' if exists else 'MISSING'}")

    all_mods_ok = all(py_mods.values())
    all_dirs_ok = all(dirs.values())
    return 0 if (all_mods_ok and all_dirs_ok and hw.libx264_available) else 1


def _cmd_safe_zone(args: argparse.Namespace) -> int:
    zone = REELS_PREVIEW_SAFE_ZONE if args.preview else REELS_FINAL_SAFE_ZONE
    data = zone.to_dict()
    data["presets"] = {
        "preview_cpu": PREVIEW_CPU_PRESET.__dict__,
        "preview_vaapi": PREVIEW_VAAPI_PRESET.__dict__,
        "final_cpu": FINAL_CPU_PRESET.__dict__,
    }

    if args.json:
        print(json.dumps(data, indent=2))
    else:
        mode = "Preview (540x960)" if args.preview else "Final (1080x1920)"
        box = data["safe_box"]
        sub = data["subtitle_band"]
        ass = data["ass_margins"]
        print(f"Instagram Reels Safe Zone — {mode}")
        print(
            f"  Canvas: {zone.canvas_width}x{zone.canvas_height} | "
            f"Margins (T/B/L/R): {zone.margin_top}/{zone.margin_bottom}/"
            f"{zone.margin_left}/{zone.margin_right}"
        )
        print(f"  Safe Box: x={box['x']}, y={box['y']}, w={box['width']}, h={box['height']}")
        print(
            f"  Subtitle Band: x={sub['x']}, y={sub['y']}, w={sub['width']}, h={sub['height']}"
        )
        print(
            f"  ASS Margins: PlayRes={ass['PlayResX']}x{ass['PlayResY']}, "
            f"L={ass['MarginL']}, R={ass['MarginR']}, V={ass['MarginV']}"
        )
    return 0


def _cmd_validate_music(args: argparse.Namespace) -> int:
    report = validate_manifest(
        manifest_path=args.manifest or DEFAULT_MUSIC_MANIFEST,
        audio_dir=args.audio_dir,
        probe_audio=args.probe_audio,
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        status = "VALID" if report.valid else "INVALID"
        print(f"Music Manifest [{status}]: {report.manifest_path}")
        print(
            f"  Schema v{report.schema_version} | "
            f"Tracks: {len(report.valid_tracks)}/{report.total_tracks} valid"
        )
        for warn in report.warnings:
            print(f"  [WARN] {warn.track_id or 'manifest'}: {warn.message}")
        for err in report.errors:
            print(f"  [ERROR] {err.track_id or 'manifest'}: {err.message}")
    return 0 if report.valid else 1


def _cmd_inspect(args: argparse.Namespace) -> int:
    if args.folder:
        target_dir, exts = FOLDER_ALIAS_MAP[args.folder]
        items = inspect_directory(target_dir, allowed_extensions=exts)
    elif args.target:
        target_path = Path(args.target)
        if target_path.is_dir():
            items = inspect_directory(target_path)
        else:
            items = [inspect_media(target_path)]
    else:
        raise ValueError("Provide a file/directory path or --folder")

    if args.json:
        print(json.dumps([item.to_dict() for item in items], indent=2))
        return 0

    if not items:
        print("No supported media files found.")
        return 0

    for item in items:
        print(f"File: {item.path}")
        print(
            f"  Format: {item.format_name} | Duration: {item.duration:.3f}s | "
            f"Size: {item.size_bytes} bytes"
        )
        if item.video:
            v = item.video
            print(
                f"  Video: {v.codec_name} {v.display_width}x{v.display_height} "
                f"({v.orientation}, rot={v.rotation}°) @ {v.avg_fps} fps "
                f"[{'VFR' if v.is_vfr else 'CFR'}, crop_9x16={v.needs_9x16_crop}]"
            )
        if item.audio:
            a = item.audio
            print(
                f"  Audio: {a.codec_name} {a.sample_rate} Hz, {a.channels} ch "
                f"({a.channel_layout or 'unknown layout'})"
            )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the Phase 1 CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="viral-reel-studio",
        description="Viral Reel Studio CLI (Phase 1 Foundation)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_env = sub.add_parser("env", help="Verify environment, packages, FFmpeg, and VAAPI status")
    p_env.add_argument("--json", action="store_true", help="Output JSON")
    p_env.set_defaults(func=_cmd_env)

    p_sz = sub.add_parser("safe-zone", help="Display Instagram Reels safe-zone configuration")
    p_sz.add_argument("--preview", action="store_true", help="Show 540x960 preview dimensions")
    p_sz.add_argument("--json", action="store_true", help="Output JSON")
    p_sz.set_defaults(func=_cmd_safe_zone)

    p_music = sub.add_parser("validate-music", help="Validate Assets/audio/music_manifest.json")
    p_music.add_argument("--manifest", help="Custom path to music_manifest.json")
    p_music.add_argument("--audio-dir", help="Custom audio folder path")
    p_music.add_argument("--probe-audio", action="store_true", help="Run ffprobe on audio files")
    p_music.add_argument("--json", action="store_true", help="Output JSON")
    p_music.set_defaults(func=_cmd_validate_music)

    p_insp = sub.add_parser("inspect", help="Inspect media file(s) using ffprobe")
    p_insp.add_argument("target", nargs="?", help="Media file or directory path")
    p_insp.add_argument(
        "--folder",
        choices=sorted(FOLDER_ALIAS_MAP.keys()),
        help="Inspect a standard project folder",
    )
    p_insp.add_argument("--json", action="store_true", help="Output JSON")
    p_insp.set_defaults(func=_cmd_inspect)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
