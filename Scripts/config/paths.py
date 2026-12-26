"""Canonical project directory paths for Viral Reel Studio."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

RAW_FOOTAGE_DIR = PROJECT_ROOT / "Raw-Footage"
STYLE_REFERENCE_DIR = PROJECT_ROOT / "Style-Reference"
ASSETS_DIR = PROJECT_ROOT / "Assets"
AUDIO_DIR = ASSETS_DIR / "audio"
FONTS_DIR = ASSETS_DIR / "fonts"
OVERLAYS_DIR = ASSETS_DIR / "overlays"
CACHE_DIR = ASSETS_DIR / "cache"

EXPORT_DIR = PROJECT_ROOT / "Export"
PREVIEWS_DIR = EXPORT_DIR / "previews"
FINAL_EXPORT_DIR = EXPORT_DIR / "final"

SCRIPTS_DIR = PROJECT_ROOT / "Scripts"
DEFAULT_MUSIC_MANIFEST = AUDIO_DIR / "music_manifest.json"
