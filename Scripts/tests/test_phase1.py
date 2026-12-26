"""Phase 1 foundation unit and integration tests."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.analyzers.media_inspector import inspect_directory, inspect_media  # noqa: E402
from Scripts.config.music_manifest import get_authorized_track, validate_manifest  # noqa: E402
from Scripts.config.paths import DEFAULT_MUSIC_MANIFEST  # noqa: E402
from Scripts.config.reels_presets import (  # noqa: E402
    REELS_FINAL_SAFE_ZONE,
    REELS_PREVIEW_SAFE_ZONE,
)
from Scripts.renderer.hw_probe import probe_hardware  # noqa: E402


class TestSafeZoneConfig(unittest.TestCase):
    """Verify Reels 1080x1920 and 540x960 safe-zone geometry."""

    def test_final_and_preview_dimensions(self) -> None:
        self.assertEqual(REELS_FINAL_SAFE_ZONE.canvas_width, 1080)
        self.assertEqual(REELS_FINAL_SAFE_ZONE.canvas_height, 1920)
        self.assertEqual(REELS_FINAL_SAFE_ZONE.width, 880)
        self.assertEqual(REELS_FINAL_SAFE_ZONE.height, 1320)

        self.assertEqual(REELS_PREVIEW_SAFE_ZONE.canvas_width, 540)
        self.assertEqual(REELS_PREVIEW_SAFE_ZONE.canvas_height, 960)
        self.assertEqual(REELS_PREVIEW_SAFE_ZONE.width, 440)
        self.assertEqual(REELS_PREVIEW_SAFE_ZONE.height, 660)

    def test_contains_box_and_subtitle_band(self) -> None:
        sub = REELS_FINAL_SAFE_ZONE.subtitle_band()
        self.assertTrue(
            REELS_FINAL_SAFE_ZONE.contains_box(sub["x"], sub["y"], sub["width"], sub["height"])
        )
        # Box encroaching on top status margin or right IG action column must fail
        self.assertFalse(REELS_FINAL_SAFE_ZONE.contains_box(60, 100, 400, 200))
        self.assertFalse(REELS_FINAL_SAFE_ZONE.contains_box(60, 400, 960, 200))


class TestMusicManifestValidator(unittest.TestCase):
    """Verify music_manifest.json authorization and file validation rules."""

    def test_default_manifest_valid_empty(self) -> None:
        report = validate_manifest(DEFAULT_MUSIC_MANIFEST)
        self.assertTrue(report.valid)
        self.assertEqual(report.total_tracks, 0)
        self.assertTrue(len(report.warnings) >= 1)

    def test_authorized_vs_unauthorized_tracks(self) -> None:
        ffmpeg_bin = shutil.which("ffmpeg")
        self.assertIsNotNone(ffmpeg_bin, "ffmpeg must be available for test audio generation")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            wav_path = tmp_dir / "royalty_free_beat.wav"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:duration=0.5",
                    str(wav_path),
                ],
                capture_output=True,
                check=True,
            )

            valid_manifest = tmp_dir / "valid.json"
            valid_manifest.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "tracks": [
                            {
                                "id": "track-01",
                                "filename": "royalty_free_beat.wav",
                                "title": "Synth Pulse",
                                "artist": "Studio Original",
                                "license_type": "original",
                                "source": "in-house",
                                "authorized": True,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ok_report = validate_manifest(valid_manifest, audio_dir=tmp_dir, probe_audio=True)
            self.assertTrue(ok_report.valid)
            self.assertEqual(len(ok_report.valid_tracks), 1)
            loaded = get_authorized_track("track-01", manifest_path=valid_manifest, audio_dir=tmp_dir)
            self.assertEqual(loaded["title"], "Synth Pulse")

            bad_manifest = tmp_dir / "bad.json"
            bad_manifest.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "tracks": [
                            {
                                "id": "unauth-track",
                                "filename": "../outside.mp3",
                                "title": "Unauthorized",
                                "artist": "Unknown",
                                "license_type": "copyrighted",
                                "source": "web",
                                "authorized": False,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            bad_report = validate_manifest(bad_manifest, audio_dir=tmp_dir)
            self.assertFalse(bad_report.valid)
            self.assertGreaterEqual(len(bad_report.errors), 3)


class TestMediaInspectorAndHardwareProbe(unittest.TestCase):
    """Verify ffprobe media inspector, hardware probe, and CLI commands."""

    def test_inspect_synthetic_video_and_directory(self) -> None:
        ffmpeg_bin = shutil.which("ffmpeg")
        self.assertIsNotNone(ffmpeg_bin)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            mp4_path = tmp_dir / "sample_landscape.mp4"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc=size=640x360:rate=30",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=523:duration=0.4",
                    "-t",
                    "0.4",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    str(mp4_path),
                ],
                capture_output=True,
                check=True,
            )

            info = inspect_media(mp4_path)
            self.assertTrue(info.has_video)
            self.assertTrue(info.has_audio)
            self.assertIsNotNone(info.video)
            assert info.video is not None
            self.assertEqual(info.video.display_width, 640)
            self.assertEqual(info.video.display_height, 360)
            self.assertEqual(info.video.orientation, "landscape")
            self.assertTrue(info.video.needs_9x16_crop)

            listed = inspect_directory(tmp_dir)
            self.assertEqual(len(listed), 1)

    def test_hardware_probe_has_libx264_fallback(self) -> None:
        hw = probe_hardware()
        self.assertIsNotNone(hw.ffmpeg_path)
        self.assertIsNotNone(hw.ffprobe_path)
        self.assertTrue(hw.libx264_available)
        self.assertEqual(hw.recommended_final_codec, "libx264")
        self.assertIn(hw.recommended_preview_codec, {"h264_vaapi", "libx264"})

    def test_cli_smoke(self) -> None:
        cli_path = PROJECT_ROOT / "Scripts" / "cli.py"
        for subcmd in (["safe-zone", "--json"], ["validate-music", "--json"]):
            proc = subprocess.run(
                [sys.executable, str(cli_path), *subcmd],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            json.loads(proc.stdout)


if __name__ == "__main__":
    unittest.main()
