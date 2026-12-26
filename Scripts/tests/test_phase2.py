"""Phase 2 unit and integration tests for reference, scene, and beat analyzers."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import cv2
import numpy as np
import soundfile as sf

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.beat_analyzer import analyze_audio_file, analyze_beats  # noqa: E402
from Scripts.reference_analyzer import analyze_reference_video, analyze_references  # noqa: E402
from Scripts.scene_analyzer import analyze_raw_footage, analyze_video_clip  # noqa: E402


def _write_120bpm_wav(dest: Path, duration_sec: float = 4.0, sr: int = 22050) -> Path:
    """Synthesize a crisp 120 BPM (2 beats/sec) percussive pulse WAV track."""
    n_samples = int(round(duration_sec * sr))
    t = np.arange(n_samples, dtype=np.float32) / float(sr)
    audio = np.zeros(n_samples, dtype=np.float32)

    beat_interval = 0.5  # 120 BPM
    beat_idx = 0
    while beat_idx * beat_interval < duration_sec:
        start = int(round(beat_idx * beat_interval * sr))
        click_len = min(int(0.09 * sr), n_samples - start)
        if click_len > 0:
            env = np.exp(-np.linspace(0.0, 7.0, click_len, dtype=np.float32))
            freq = 220.0 if (beat_idx % 4 == 0) else 150.0
            amp = 0.85 if (beat_idx % 4 == 0) else 0.5
            tau = np.arange(click_len, dtype=np.float32) / float(sr)
            audio[start : start + click_len] += amp * env * np.sin(2.0 * np.pi * freq * tau)
        beat_idx += 1

    # Subtle harmonic pad underneath
    audio += 0.04 * np.sin(2.0 * np.pi * 110.0 * t)
    audio = np.clip(audio, -0.98, 0.98)
    sf.write(str(dest), audio, sr)
    return dest


def _draw_sharp_pattern_frame(
    width: int,
    height: int,
    frame_idx: int,
    bg_color: tuple[int, int, int],
    zoom_factor: float = 1.0,
    with_subtitle: bool = False,
) -> np.ndarray:
    """Render a high-detail textured frame with optional zoom and lower-third subtitle text."""
    canvas = np.full((height, width, 3), bg_color, dtype=np.uint8)
    step = 24
    shift = (frame_idx * 3) % step
    for x in range(shift, width, step):
        cv2.line(canvas, (x, 0), (x, height), (230, 230, 230), 2)
    for y in range(shift, height, step):
        cv2.line(canvas, (0, y), (width, y), (60, 180, 240), 2)

    cx = int(width * 0.5 + 18 * np.sin(frame_idx * 0.2))
    cy = int(height * 0.45)
    cv2.circle(canvas, (cx, cy), max(14, int(min(width, height) * 0.14)), (255, 255, 255), 3)
    cv2.rectangle(canvas, (cx - 40, cy - 25), (cx + 40, cy + 25), (40, 220, 140), 2)

    if zoom_factor != 1.0:
        crop_w = max(32, int(round(width / zoom_factor)))
        crop_h = max(32, int(round(height / zoom_factor)))
        x0 = (width - crop_w) // 2
        y0 = (height - crop_h) // 2
        cropped = canvas[y0 : y0 + crop_h, x0 : x0 + crop_w]
        canvas = cv2.resize(cropped, (width, height), interpolation=cv2.INTER_LINEAR)

    if with_subtitle:
        sub_y = int(height * 0.74)
        cv2.rectangle(
            canvas,
            (int(width * 0.12), sub_y - 26),
            (int(width * 0.88), sub_y + 18),
            (15, 15, 15),
            -1,
        )
        cv2.putText(
            canvas,
            "HOOK CAPTION TEXT",
            (int(width * 0.16), sub_y + 4),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
    return canvas


def _encode_frames_to_mp4(
    frames: list[np.ndarray],
    dest_mp4: Path,
    fps: float = 24.0,
    audio_wav: Path | None = None,
) -> Path:
    """Write BGR frames to H.264 MP4 via OpenCV then remux to libx264 (with optional audio)."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg not found on PATH")

    h, w = frames[0].shape[:2]
    raw_avi = dest_mp4.with_suffix(".tmp.avi")
    writer = cv2.VideoWriter(
        str(raw_avi),
        cv2.VideoWriter_fourcc(*"MJPG"),
        fps,
        (w, h),
    )
    if not writer.isOpened():
        raise RuntimeError("Failed to open cv2.VideoWriter")
    try:
        for frame in frames:
            writer.write(frame)
    finally:
        writer.release()

    cmd = [ffmpeg_bin, "-y", "-v", "error", "-i", str(raw_avi)]
    if audio_wav is not None:
        cmd.extend(["-i", str(audio_wav), "-shortest", "-c:a", "aac"])
    cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", str(dest_mp4)])
    subprocess.run(cmd, check=True)
    raw_avi.unlink(missing_ok=True)
    return dest_mp4


def generate_sample_media_suite(base_dir: Path) -> dict[str, Path]:
    """Generate lightweight synthetic reference video, raw footage, and beat audio."""
    base_dir.mkdir(parents=True, exist_ok=True)
    beat_wav = _write_120bpm_wav(base_dir / "sample_120bpm.wav", duration_sec=4.0)

    # Reference reel (360x640 portrait, 2 distinct scenes with zoom-in + lower-third subtitle + 120 BPM audio)
    ref_frames: list[np.ndarray] = []
    for i in range(48):  # 2.0s scene 0: blue grid + zoom in + subtitle
        ref_frames.append(
            _draw_sharp_pattern_frame(
                360,
                640,
                i,
                bg_color=(90, 40, 20),
                zoom_factor=1.0 + i * 0.008,
                with_subtitle=True,
            )
        )
    for i in range(48):  # 2.0s scene 1: warm amber grid + subtitle
        ref_frames.append(
            _draw_sharp_pattern_frame(
                360,
                640,
                i,
                bg_color=(25, 110, 175),
                zoom_factor=1.0 + i * 0.006,
                with_subtitle=True,
            )
        )
    ref_mp4 = _encode_frames_to_mp4(
        ref_frames,
        base_dir / "sample_reference_reel.mp4",
        fps=24.0,
        audio_wav=beat_wav,
    )

    # Raw clip 1: crisp 640x360 landscape clip with 2 distinct scenes
    raw_sharp_frames: list[np.ndarray] = []
    for i in range(36):
        raw_sharp_frames.append(_draw_sharp_pattern_frame(640, 360, i, bg_color=(30, 80, 140)))
    for i in range(36):
        raw_sharp_frames.append(_draw_sharp_pattern_frame(640, 360, i, bg_color=(140, 50, 110)))
    raw_sharp_mp4 = _encode_frames_to_mp4(
        raw_sharp_frames, base_dir / "raw_sharp_landscape.mp4", fps=24.0
    )

    # Raw clip 2: blurry & dark low-quality clip
    blurry_frames: list[np.ndarray] = []
    for _ in range(30):
        dark = np.full((360, 640, 3), (18, 18, 22), dtype=np.uint8)
        cv2.circle(dark, (320, 180), 80, (35, 35, 42), -1)
        dark = cv2.GaussianBlur(dark, (31, 31), 12.0)
        blurry_frames.append(dark)
    raw_blurry_mp4 = _encode_frames_to_mp4(
        blurry_frames, base_dir / "raw_blurry_dark.mp4", fps=24.0
    )

    return {
        "audio_wav": beat_wav,
        "reference_mp4": ref_mp4,
        "raw_sharp_mp4": raw_sharp_mp4,
        "raw_blurry_mp4": raw_blurry_mp4,
    }


class TestPhase2Analyzers(unittest.TestCase):
    """Verify reference, scene, and beat analyzers plus error handling."""

    def test_beat_analyzer_bpm_onsets_and_empty_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            wav_path = _write_120bpm_wav(tmp_dir / "beat.wav", duration_sec=4.0)
            track = analyze_audio_file(wav_path)
            self.assertFalse(track["is_silent"])
            self.assertGreater(track["bpm"], 95.0)
            self.assertLess(track["bpm"], 145.0)
            self.assertGreaterEqual(track["beat_count"], 5)
            self.assertGreaterEqual(track["onset_count"], 5)
            self.assertGreaterEqual(len(track["strong_beats"]), 1)
            self.assertIsNotNone(track["peak_energy_window"])

            # Empty/unsupported graceful handling
            empty_dir = tmp_dir / "empty"
            empty_dir.mkdir()
            (empty_dir / "notes.txt").write_text("not audio", encoding="utf-8")
            out_json = tmp_dir / "audio_beats.json"
            report = analyze_beats(input_paths=[empty_dir], output_path=out_json)
            self.assertEqual(report["status"], "no_media")
            self.assertEqual(report["analyzed_count"], 0)
            self.assertEqual(len(report["skipped_files"]), 1)
            self.assertTrue(out_json.is_file())

    def test_scene_analyzer_cuts_blur_and_thumbnails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            suite = generate_sample_media_suite(tmp_dir / "media")
            thumb_dir = tmp_dir / "thumbs"
            out_json = tmp_dir / "clips_metadata.json"

            sharp_clip = analyze_video_clip(suite["raw_sharp_mp4"], thumbnails_dir=thumb_dir)
            self.assertGreaterEqual(sharp_clip["scene_count"], 2)
            self.assertEqual(sharp_clip["resolution"]["width"], 640)
            self.assertEqual(sharp_clip["resolution"]["height"], 360)
            self.assertTrue(any(s["usable"] for s in sharp_clip["scenes"]))
            for sc in sharp_clip["scenes"]:
                self.assertTrue(Path(sc["thumbnail_path"]).is_file())

            blurry_clip = analyze_video_clip(suite["raw_blurry_mp4"], thumbnails_dir=thumb_dir)
            self.assertTrue(all(s["is_blurry"] for s in blurry_clip["scenes"]))
            self.assertTrue(all(s["is_low_quality"] for s in blurry_clip["scenes"]))
            self.assertTrue(all(not s["usable"] for s in blurry_clip["scenes"]))

            # Also verify directory scan + corrupt file handling
            corrupt_mp4 = tmp_dir / "media" / "broken.mp4"
            corrupt_mp4.write_bytes(b"not-a-valid-mp4")
            report = analyze_raw_footage(
                input_paths=[tmp_dir / "media"],
                output_path=out_json,
                thumbnails_dir=thumb_dir,
            )
            self.assertEqual(report["status"], "ok")
            self.assertGreaterEqual(report["summary"]["blurry_scenes"], 1)
            self.assertTrue(any("broken.mp4" in s["path"] for s in report["skipped_files"]))
            self.assertTrue(out_json.is_file())

    def test_reference_analyzer_pacing_motion_text_and_empty_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            suite = generate_sample_media_suite(tmp_dir / "media")
            ref_info = analyze_reference_video(suite["reference_mp4"])
            self.assertGreaterEqual(ref_info["scene_count"], 2)
            self.assertEqual(ref_info["resolution"]["orientation"], "portrait")
            self.assertTrue(ref_info["text_placement"]["text_detected"])
            self.assertGreater(ref_info["text_placement"]["subtitle_y_ratio"], 0.5)
            self.assertIsNotNone(ref_info["estimated_bpm"])

            out_json = tmp_dir / "style_profile.json"
            report = analyze_references(input_paths=[suite["reference_mp4"]], output_path=out_json)
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["analyzed_count"], 1)
            self.assertTrue(out_json.is_file())

            empty_dir = tmp_dir / "empty_refs"
            empty_dir.mkdir()
            empty_report = analyze_references(
                input_paths=[empty_dir],
                output_path=tmp_dir / "empty_style.json",
            )
            self.assertEqual(empty_report["status"], "no_media")
            self.assertEqual(empty_report["analyzed_count"], 0)
            self.assertIn("target_shot_duration_sec", empty_report["aggregated_profile"])

    def test_phase2_cli_commands_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            suite = generate_sample_media_suite(tmp_dir / "media")
            commands = [
                [
                    sys.executable,
                    str(PROJECT_ROOT / "Scripts" / "reference_analyzer.py"),
                    "--input",
                    str(suite["reference_mp4"]),
                    "--output",
                    str(tmp_dir / "style_profile.json"),
                ],
                [
                    sys.executable,
                    str(PROJECT_ROOT / "Scripts" / "scene_analyzer.py"),
                    "--input",
                    str(suite["raw_sharp_mp4"]),
                    "--output",
                    str(tmp_dir / "clips_metadata.json"),
                    "--thumbnails-dir",
                    str(tmp_dir / "thumbs"),
                ],
                [
                    sys.executable,
                    str(PROJECT_ROOT / "Scripts" / "beat_analyzer.py"),
                    "--input",
                    str(suite["audio_wav"]),
                    "--output",
                    str(tmp_dir / "audio_beats.json"),
                ],
            ]
            for cmd in commands:
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)


if __name__ == "__main__":
    unittest.main()
