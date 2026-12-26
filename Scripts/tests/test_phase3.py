"""Phase 3 unit and integration tests for timeline_planner and preview_renderer."""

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

from Scripts.beat_analyzer import analyze_beats  # noqa: E402
from Scripts.config.reels_presets import (  # noqa: E402
    REELS_FINAL_SAFE_ZONE,
    REELS_PREVIEW_SAFE_ZONE,
)
from Scripts.planner.crop_planner import compute_smart_9x16_crop  # noqa: E402
from Scripts.preview_renderer import render_preview  # noqa: E402
from Scripts.reference_analyzer import analyze_references  # noqa: E402
from Scripts.scene_analyzer import analyze_raw_footage  # noqa: E402
from Scripts.tests.test_phase2 import (  # noqa: E402
    _draw_sharp_pattern_frame,
    _encode_frames_to_mp4,
    _write_120bpm_wav,
    generate_sample_media_suite,
)
from Scripts.timeline_planner import build_timeline  # noqa: E402


def _probe_stream_durations(mp4_path: Path) -> tuple[float, float | None]:
    """Return (video_duration_sec, audio_duration_sec) using ffprobe."""
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        raise RuntimeError("ffprobe not found on PATH")
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,duration,width,height",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    streams = json.loads(proc.stdout).get("streams") or []
    v_stream = next(s for s in streams if s["codec_type"] == "video")
    a_stream = next((s for s in streams if s["codec_type"] == "audio"), None)
    return float(v_stream["duration"]), (float(a_stream["duration"]) if a_stream else None)


class TestSmartCropPlanner(unittest.TestCase):
    """Verify non-stretching 9:16 crop math for landscape and portrait sources."""

    def test_landscape_crop_preserves_subject_and_aspect(self) -> None:
        # 1920x1080 landscape -> scale height=1920 => width=3414, crop 1080x1920
        plan_left = compute_smart_9x16_crop(1920, 1080, roi_x=0.2, roi_y=0.5)
        self.assertEqual(plan_left.scaled_height, 1920)
        self.assertGreater(plan_left.scaled_width, 1080)
        self.assertEqual(plan_left.crop_width, 1080)
        self.assertEqual(plan_left.crop_height, 1920)
        self.assertTrue(plan_left.subject_in_safe_zone)

        plan_right = compute_smart_9x16_crop(1920, 1080, roi_x=0.8, roi_y=0.5)
        self.assertGreater(plan_right.crop_x, plan_left.crop_x)
        self.assertTrue(plan_right.subject_in_safe_zone)

        prev = plan_right.for_output(
            REELS_PREVIEW_SAFE_ZONE.canvas_width,
            REELS_PREVIEW_SAFE_ZONE.canvas_height,
        )
        self.assertEqual(prev["output_width"], 540)
        self.assertEqual(prev["output_height"], 960)
        self.assertTrue(
            REELS_PREVIEW_SAFE_ZONE.contains_box(prev["subject_x_px"], prev["subject_y_px"], 1, 1)
        )

    def test_portrait_and_tall_crop_respects_safe_zone(self) -> None:
        exact_portrait = compute_smart_9x16_crop(1080, 1920, roi_x=0.5, roi_y=0.45)
        self.assertEqual(exact_portrait.crop_x, 0)
        self.assertEqual(exact_portrait.crop_y, 0)
        self.assertTrue(exact_portrait.subject_in_safe_zone)

        tall_portrait = compute_smart_9x16_crop(1080, 2340, roi_x=0.5, roi_y=0.3)
        self.assertEqual(tall_portrait.scaled_width, 1080)
        self.assertEqual(tall_portrait.scaled_height, 2340)
        self.assertTrue(tall_portrait.subject_in_safe_zone)
        final_box = tall_portrait.for_output(
            REELS_FINAL_SAFE_ZONE.canvas_width,
            REELS_FINAL_SAFE_ZONE.canvas_height,
        )
        self.assertEqual(final_box["output_width"], 1080)
        self.assertEqual(final_box["output_height"], 1920)


class TestTimelinePlannerAndPreviewRenderer(unittest.TestCase):
    """Verify beat-synced planning, transitions, 540x960 preview rendering, and audio sync."""

    def test_timeline_quality_priority_non_repeat_and_beat_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            media_dir = tmp_dir / "media"
            suite = generate_sample_media_suite(media_dir)

            # Add a crisp portrait clip with audio as well so we test mixed orientations
            wav_clip = _write_120bpm_wav(tmp_dir / "clip_audio.wav", duration_sec=2.0)
            portrait_frames = [
                _draw_sharp_pattern_frame(360, 640, i, bg_color=(50, 150, 80))
                for i in range(48)
            ]
            _encode_frames_to_mp4(
                portrait_frames,
                media_dir / "raw_sharp_portrait.mp4",
                fps=24.0,
                audio_wav=wav_clip,
            )

            style_json = tmp_dir / "style_profile.json"
            clips_json = tmp_dir / "clips_metadata.json"
            beats_json = tmp_dir / "audio_beats.json"
            timeline_json = tmp_dir / "timeline.json"

            analyze_references(input_paths=[suite["reference_mp4"]], output_path=style_json)
            analyze_raw_footage(
                input_paths=[
                    suite["raw_sharp_mp4"],
                    suite["raw_blurry_mp4"],
                    media_dir / "raw_sharp_portrait.mp4",
                ],
                output_path=clips_json,
                thumbnails_dir=tmp_dir / "thumbs",
            )
            analyze_beats(input_paths=[suite["audio_wav"]], output_path=beats_json)

            tl = build_timeline(
                style_profile_path=style_json,
                clips_metadata_path=clips_json,
                audio_beats_path=beats_json,
                output_path=timeline_json,
                target_duration_sec=3.5,
                transition_duration_sec=0.24,
                transition_mode="auto",
            )
            self.assertEqual(tl["total_duration_sec"], 3.5)
            self.assertGreaterEqual(tl["segment_count"], 2)
            self.assertEqual(tl["audio"]["mode"], "music")

            # Must prioritize sharp usable clips (never selecting raw_blurry_dark)
            used_files = [seg["source_filename"] for seg in tl["segments"]]
            self.assertNotIn("raw_blurry_dark.mp4", used_files)

            # Must avoid consecutive duplicate scene_ids
            scene_ids = [seg["scene_id"] for seg in tl["segments"]]
            for i in range(len(scene_ids) - 1):
                self.assertNotEqual(scene_ids[i], scene_ids[i + 1])

            # Transition midpoints must match beat_cuts_sec
            beats_data = json.loads(beats_json.read_text(encoding="utf-8"))
            detected_beats = beats_data["tracks"][0]["beat_times"]
            for seg in tl["segments"][:-1]:
                tr = seg["transition_out"]
                self.assertIsNotNone(tr)
                self.assertIn(tr["beat_midpoint_sec"], detected_beats)

            # Render draft 540x960 preview and verify video/audio sync
            preview_mp4 = tmp_dir / "Preview.mp4"
            res = render_preview(timeline_path=timeline_json, output_path=preview_mp4)
            self.assertEqual(res["resolution"], "540x960")
            self.assertEqual(res["video_codec"], "h264")
            self.assertTrue(res["has_audio"])
            self.assertEqual(res["audio_codec"], "aac")

            v_dur, a_dur = _probe_stream_durations(preview_mp4)
            self.assertIsNotNone(a_dur)
            assert a_dur is not None
            self.assertAlmostEqual(v_dur, 3.5, delta=0.12)
            self.assertAlmostEqual(v_dur, a_dur, delta=0.12)

    def test_clip_audio_sync_with_xfade_and_hard_cuts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            media_dir = tmp_dir / "media"
            media_dir.mkdir()
            wav_a = _write_120bpm_wav(tmp_dir / "a.wav", duration_sec=2.0)
            wav_b = _write_120bpm_wav(tmp_dir / "b.wav", duration_sec=2.0)

            clip_a = _encode_frames_to_mp4(
                [_draw_sharp_pattern_frame(640, 360, i, (30, 90, 160)) for i in range(48)],
                media_dir / "clip_a.mp4",
                fps=24.0,
                audio_wav=wav_a,
            )
            clip_b = _encode_frames_to_mp4(
                [_draw_sharp_pattern_frame(360, 640, i, (160, 70, 40)) for i in range(48)],
                media_dir / "clip_b.mp4",
                fps=24.0,
                audio_wav=wav_b,
            )

            clips_json = tmp_dir / "clips.json"
            analyze_raw_footage(
                input_paths=[clip_a, clip_b],
                output_path=clips_json,
                thumbnails_dir=tmp_dir / "thumbs",
            )

            # No external music -> preserves original clip audio across xfade + acrossfade
            tl_xfade = tmp_dir / "tl_xfade.json"
            build_timeline(
                style_profile_path=tmp_dir / "missing_style.json",
                clips_metadata_path=clips_json,
                audio_beats_path=tmp_dir / "missing_beats.json",
                output_path=tl_xfade,
                target_duration_sec=3.0,
                transition_duration_sec=0.3,
                transition_mode="dissolve",
            )
            out_xfade = tmp_dir / "preview_clip_audio.mp4"
            res = render_preview(timeline_path=tl_xfade, output_path=out_xfade)
            self.assertTrue(res["has_audio"])
            v_dur, a_dur = _probe_stream_durations(out_xfade)
            self.assertIsNotNone(a_dur)
            assert a_dur is not None
            self.assertAlmostEqual(v_dur, 3.0, delta=0.12)
            self.assertAlmostEqual(v_dur, a_dur, delta=0.12)

            # Hard cut mode (transition_duration_sec=0)
            tl_hard = tmp_dir / "tl_hard.json"
            build_timeline(
                style_profile_path=tmp_dir / "missing_style.json",
                clips_metadata_path=clips_json,
                audio_beats_path=tmp_dir / "missing_beats.json",
                output_path=tl_hard,
                target_duration_sec=2.5,
                transition_duration_sec=0.0,
            )
            out_hard = tmp_dir / "preview_hard.mp4"
            res_hard = render_preview(timeline_path=tl_hard, output_path=out_hard)
            self.assertEqual(res_hard["resolution"], "540x960")

    def test_error_handling_and_cli_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # Missing timeline -> FileNotFoundError
            with self.assertRaises(FileNotFoundError):
                render_preview(timeline_path=tmp_dir / "nonexistent.json", output_path=tmp_dir / "x.mp4")

            # Invalid timeline referencing missing video -> FileNotFoundError
            bad_tl = tmp_dir / "bad_tl.json"
            bad_tl.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "total_duration_sec": 2.0,
                        "segments": [
                            {
                                "source_path": str(tmp_dir / "missing.mp4"),
                                "render_duration_sec": 2.0,
                                "crop": {},
                                "zoom": {},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(FileNotFoundError):
                render_preview(timeline_path=bad_tl, output_path=tmp_dir / "y.mp4")

            # CLI failure exits cleanly with code 1
            proc_fail = subprocess.run(
                [
                    sys.executable,
                    str(PROJECT_ROOT / "Scripts" / "preview_renderer.py"),
                    "--timeline",
                    str(bad_tl),
                    "--output",
                    str(tmp_dir / "y.mp4"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)


if __name__ == "__main__":
    unittest.main()
