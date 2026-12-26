"""Phase 4 unit, QA, and end-to-end integration tests."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.audio_mastering import master_audio  # noqa: E402
from Scripts.beat_analyzer import analyze_beats  # noqa: E402
from Scripts.config.reels_presets import REELS_FINAL_SAFE_ZONE  # noqa: E402
from Scripts.config.render_config import RenderUserConfig  # noqa: E402
from Scripts.final_renderer import render_final, verify_final_export  # noqa: E402
from Scripts.lyrics_engine import generate_lyrics, transcribe_with_whisper  # noqa: E402
from Scripts.reference_analyzer import analyze_references  # noqa: E402
from Scripts.scene_analyzer import analyze_raw_footage  # noqa: E402
from Scripts.tests.test_phase2 import _write_120bpm_wav, generate_sample_media_suite  # noqa: E402
from Scripts.timeline_planner import build_timeline  # noqa: E402
from Scripts.typography_engine import generate_ass_subtitles  # noqa: E402


class TestLyricsAndTypography(unittest.TestCase):
    """Verify Whisper/manual lyrics alignment and animated Tamil/English ASS generation."""

    def test_manual_lrc_and_tamil_english_alignment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            wav_path = _write_120bpm_wav(tmp_dir / "track.wav", duration_sec=4.0)
            lrc_path = tmp_dir / "lyrics.lrc"
            lrc_path.write_text(
                "[00:00.40] வணக்கம் நண்பா\n[00:02.00] Rise and shine today\n",
                encoding="utf-8",
            )
            out_json = tmp_dir / "lyrics.json"
            res = generate_lyrics(
                audio_path=wav_path,
                manual_lyrics_path=lrc_path,
                output_path=out_json,
                language="auto",
            )
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["source_mode"], "manual_lrc")
            self.assertTrue(res["verified_sync"])
            self.assertEqual(res["language"], "ta")
            self.assertEqual(res["segment_count"], 2)
            self.assertGreaterEqual(res["word_count"], 5)

            # Verify monotonic word timestamps
            for seg in res["segments"]:
                words = seg["words"]
                self.assertTrue(all(w["end_sec"] > w["start_sec"] for w in words))

    def test_whisper_mock_word_timestamps_and_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            wav_path = _write_120bpm_wav(tmp_dir / "speech.wav", duration_sec=2.0)

            # Large model blocked without explicit permission
            with self.assertRaises(PermissionError):
                transcribe_with_whisper(wav_path, model_name="large-v3", allow_download=True)

            # Missing local cache handled gracefully in generate_lyrics
            err_res = generate_lyrics(
                audio_path=wav_path,
                output_path=tmp_dir / "err_lyrics.json",
                model_name="tiny",
                allow_download=False,
            )
            self.assertEqual(err_res["status"], "error")
            self.assertIn("not cached", err_res["error"])

            # Mocked Whisper word-level output
            fake_model = MagicMock()
            fake_model.transcribe.return_value = {
                "language": "en",
                "segments": [
                    {
                        "text": "Create bold reels",
                        "start": 0.2,
                        "end": 1.6,
                        "words": [
                            {"word": "Create", "start": 0.2, "end": 0.6, "probability": 0.95},
                            {"word": "bold", "start": 0.65, "end": 1.0, "probability": 0.91},
                            {"word": "reels", "start": 1.05, "end": 1.55, "probability": 0.97},
                        ],
                    }
                ],
            }
            with (
                patch("Scripts.lyrics_engine._check_whisper_model_cached", return_value=True),
                patch("whisper.load_model", return_value=fake_model),
            ):
                ok_res = generate_lyrics(
                    audio_path=wav_path,
                    output_path=tmp_dir / "whisper_lyrics.json",
                    model_name="tiny",
                )
            self.assertEqual(ok_res["status"], "ok")
            self.assertEqual(ok_res["source_mode"], "whisper")
            self.assertEqual(ok_res["word_count"], 3)

    def test_ass_typography_safe_zone_glow_karaoke_and_subject_avoidance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            lyrics_json = tmp_dir / "lyrics.json"
            generate_lyrics(
                manual_lyrics_text="வணக்கம் உலகம்\nShine bright now",
                duration_override=3.0,
                output_path=lyrics_json,
            )

            # Timeline where subject sits inside the lower subtitle band (y=1380)
            tl_json = tmp_dir / "timeline.json"
            tl_json.write_text(
                json.dumps(
                    {
                        "segments": [
                            {
                                "beat_start_sec": 0.0,
                                "beat_end_sec": 1.5,
                                "crop": {"final_1080x1920": {"subject_y_px": 1380}},
                            },
                            {
                                "beat_start_sec": 1.5,
                                "beat_end_sec": 3.0,
                                "crop": {"final_1080x1920": {"subject_y_px": 800}},
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            ass_path = tmp_dir / "subtitles.ass"
            res = generate_ass_subtitles(
                lyrics_path=lyrics_json,
                timeline_path=tl_json,
                output_path=ass_path,
                animation_style="karaoke_pop",
            )
            self.assertIn("Tamil", res["font_family"])
            self.assertEqual(res["dialogue_event_count"], 4)  # 2 glow + 2 main layers

            # First segment shifted to top (\an8) to avoid subject at y=1380; second placed at bottom (\an2)
            self.assertEqual(res["placements"][0]["an"], 8)
            self.assertEqual(res["placements"][1]["an"], 2)
            for p in res["placements"]:
                self.assertGreaterEqual(p["y"], REELS_FINAL_SAFE_ZONE.y)
                self.assertLessEqual(p["y"], REELS_FINAL_SAFE_ZONE.y + REELS_FINAL_SAFE_ZONE.height)

            ass_txt = ass_path.read_text(encoding="utf-8")
            self.assertIn("PlayResX: 1080", ass_txt)
            self.assertIn("PlayResY: 1920", ass_txt)
            self.assertIn("\\kf", ass_txt)
            self.assertIn("\\fad(", ass_txt)
            self.assertIn("KaraokeGlow", ass_txt)


class TestAudioMasteringAndFinalRender(unittest.TestCase):
    """Verify audio mastering, ducking, 1080x1920 export, and QA verification."""

    def test_audio_mastering_loudnorm_no_clipping_and_ducking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            music_wav = _write_120bpm_wav(tmp_dir / "music.wav", duration_sec=3.0)
            speech_wav = _write_120bpm_wav(tmp_dir / "speech.wav", duration_sec=2.0)
            out_m4a = tmp_dir / "mastered.m4a"

            res = master_audio(
                music_path=music_wav,
                speech_path=speech_wav,
                output_path=out_m4a,
                duration_sec=3.0,
                music_volume=0.8,
            )
            self.assertEqual(res["status"], "ok")
            self.assertTrue(res["ducking_enabled"])
            self.assertFalse(res["has_clipping"])
            self.assertIsNotNone(res["max_volume_db"])
            self.assertLess(res["max_volume_db"], 0.0)
            self.assertAlmostEqual(res["duration_sec"], 3.0, delta=0.1)

    def test_final_1080x1920_render_with_tamil_english_ass_and_qa(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            suite = generate_sample_media_suite(tmp_dir / "media")

            style_json = tmp_dir / "style_profile.json"
            clips_json = tmp_dir / "clips_metadata.json"
            beats_json = tmp_dir / "audio_beats.json"
            tl_json = tmp_dir / "timeline.json"
            lyrics_json = tmp_dir / "lyrics.json"
            final_mp4 = tmp_dir / "Final_Reel.mp4"

            analyze_references(input_paths=[suite["reference_mp4"]], output_path=style_json)
            analyze_raw_footage(
                input_paths=[suite["raw_sharp_mp4"]],
                output_path=clips_json,
                thumbnails_dir=tmp_dir / "thumbs",
            )
            analyze_beats(input_paths=[suite["audio_wav"]], output_path=beats_json)
            build_timeline(
                style_profile_path=style_json,
                clips_metadata_path=clips_json,
                audio_beats_path=beats_json,
                output_path=tl_json,
                target_duration_sec=3.0,
                transition_duration_sec=0.25,
            )
            generate_lyrics(
                audio_path=suite["audio_wav"],
                audio_beats_path=beats_json,
                manual_lyrics_text="வணக்கம் நண்பா\nBuild Viral Reels",
                output_path=lyrics_json,
                duration_override=3.0,
            )

            cfg = RenderUserConfig(
                width=1080,
                height=1920,
                output_quality="draft",  # fast libx264 preset for test speed while keeping 1080x1920
                animation_style="karaoke_glow",
                music_volume=0.85,
            )
            render_res = render_final(
                timeline_path=tl_json,
                audio_beats_path=beats_json,
                lyrics_path=lyrics_json,
                output_path=final_mp4,
                config=cfg,
                run_qa=True,
            )
            self.assertEqual(render_res["resolution"], "1080x1920")
            self.assertEqual(render_res["video_codec"], "h264")
            self.assertEqual(render_res["audio_codec"], "aac")
            qa = render_res["qa"]
            self.assertIsNotNone(qa)
            self.assertTrue(qa["passed"], msg=json.dumps(qa, indent=2))
            self.assertTrue(qa["av_sync_ok"])
            self.assertTrue(qa["playback_decode_ok"])
            self.assertTrue(qa["audio_no_clipping_ok"])
            self.assertTrue(qa["no_black_frames_ok"])

            # Verify standalone QA helper directly as well
            qa_direct = verify_final_export(final_mp4, expected_width=1080, expected_height=1920)
            self.assertTrue(qa_direct["passed"])


if __name__ == "__main__":
    unittest.main()
