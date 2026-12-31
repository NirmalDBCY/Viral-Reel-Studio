"""
Per-scene narration audio manager for Indraiya Punithar.

Supports Phase 7 workflow:
  1. Generate narration WAV per scene via the active provider (VoiceStudio, Sarvam, ElevenLabs).
  2. Save individual scene WAVs + manifest.json in output/audio/<date>-<slug>-scenes/.
  3. Preserve approved scene WAVs untouched when regenerating other scenes.
  4. Regenerate any single scene independently without touching approved audio or video scenes.
  5. Assemble approved/current scene WAVs with natural pauses into the final narration WAV + SRT.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _fmt_srt_time(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000.0))
    h = ms // 3_600_000
    ms %= 3_600_000
    m = ms // 60_000
    ms %= 60_000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _trim_silence(samples: np.ndarray, sr: int, thresh_db: float = -42.0, pad_ms: int = 55) -> np.ndarray:
    if samples.size == 0:
        return samples
    thresh = 10.0 ** (thresh_db / 20.0)
    idx = np.where(np.abs(samples) > thresh)[0]
    if idx.size == 0:
        return samples
    pad = int(sr * pad_ms / 1000.0)
    return samples[max(0, int(idx[0]) - pad) : min(len(samples), int(idx[-1]) + pad)]


def load_manifest(scenes_dir: Path) -> dict[str, Any]:
    path = scenes_dir / "manifest.json"
    if not path.exists():
        return {"schema_version": 1, "scenes": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def save_manifest(scenes_dir: Path, manifest: dict[str, Any]) -> None:
    scenes_dir.mkdir(parents=True, exist_ok=True)
    (scenes_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def mark_scene_approval(scenes_dir: Path, scene_id: str, approved: bool) -> dict[str, Any]:
    manifest = load_manifest(scenes_dir)
    entry = manifest.get("scenes", {}).get(scene_id)
    if not entry:
        raise KeyError(f"Scene '{scene_id}' not found in {scenes_dir / 'manifest.json'}")
    entry["approved"] = bool(approved)
    save_manifest(scenes_dir, manifest)
    return entry


def normalize_to_48k_mono(src: Path, dst: Path, sample_rate: int = 48000) -> float:
    """Convert any decoded audio clip to 48 kHz mono float32 WAV, returning trimmed duration."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(src),
            "-ac", "1", "-ar", str(sample_rate),
            str(dst),
        ],
        check=True,
    )
    data, _ = sf.read(str(dst), dtype="float32")
    data = _trim_silence(data, sample_rate)
    fade = min(len(data) // 4, int(sample_rate * 0.02))
    if fade > 2:
        data[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        data[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    sf.write(str(dst), data, sample_rate, subtype="PCM_16")
    return len(data) / float(sample_rate)


def assemble_scenes_audio(
    scenes: list[dict[str, Any]],
    scenes_dir: Path,
    out_wav: Path,
    out_srt: Path,
    sample_rate: int = 48000,
    lead_in_sec: float = 0.65,
    tail_out_sec: float = 1.60,
    default_scene_pause_ms: int = 500,
    voice_id: str = "",
    provider: str = "",
) -> dict[str, Any]:
    """Assemble per-scene 48 kHz mono WAVs into the full narration track and synchronized SRT."""
    manifest = load_manifest(scenes_dir)
    chunks: list[np.ndarray] = [np.zeros(int(sample_rate * lead_in_sec), dtype=np.float32)]
    cursor = lead_in_sec
    scene_timings: list[dict[str, Any]] = []
    subtitle_cues: list[dict[str, Any]] = []
    srt_lines: list[str] = []

    for s_idx, scene in enumerate(scenes):
        sid = scene["id"]
        entry = manifest.get("scenes", {}).get(sid)
        if not entry:
            raise FileNotFoundError(f"Missing scene audio entry for '{sid}' in {scenes_dir / 'manifest.json'}")
        wav_path = scenes_dir / entry["filename"]
        if not wav_path.exists():
            raise FileNotFoundError(f"Missing scene WAV: {wav_path}")

        scene_start = 0.0 if s_idx == 0 else cursor
        data, sr = sf.read(str(wav_path), dtype="float32")
        if sr != sample_rate:
            raise RuntimeError(f"Unexpected sample rate {sr} in {wav_path}; expected {sample_rate}")
        dur = len(data) / float(sample_rate)
        cue_start = cursor
        cue_end = cue_start + dur
        chunks.append(data)
        cursor = cue_end

        subtitle_text = " ".join(c.get("subtitle_tamil", "") for c in scene.get("cues", [])).strip()
        subtitle_cues.append({
            "scene_index": s_idx,
            "scene_id": sid,
            "text": subtitle_text,
            "start_sec": round(cue_start, 3),
            "end_sec": round(cue_end + 0.16, 3),
        })
        srt_lines.append(
            f"{s_idx + 1}\n{_fmt_srt_time(cue_start)} --> {_fmt_srt_time(cue_end + 0.16)}\n{subtitle_text}\n"
        )

        min_dur = float(scene.get("min_duration_sec", 0.0))
        scene_pause_ms = int(scene.get("scene_pause_ms", default_scene_pause_ms))
        elapsed = cursor - scene_start
        pad_sec = max(scene_pause_ms / 1000.0, min_dur - elapsed)
        if s_idx == len(scenes) - 1:
            pad_sec = max(tail_out_sec, min_dur - elapsed)
        chunks.append(np.zeros(int(sample_rate * pad_sec), dtype=np.float32))
        cursor += pad_sec
        scene_timings.append({
            "index": s_idx,
            "id": sid,
            "start_sec": round(scene_start, 3),
            "end_sec": round(cursor, 3),
            "duration_sec": round(cursor - scene_start, 3),
            "approved": bool(entry.get("approved", False)),
        })

    full_audio = np.concatenate(chunks)
    peak = float(np.max(np.abs(full_audio))) + 1e-6
    full_audio = full_audio * (0.80 / peak)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_srt.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_wav), full_audio, sample_rate, subtype="PCM_16")
    out_srt.write_text("\n".join(srt_lines), encoding="utf-8")

    return {
        "voice_id": voice_id or manifest.get("voice_id", ""),
        "provider": provider or manifest.get("provider", ""),
        "duration_sec": round(len(full_audio) / float(sample_rate), 3),
        "scene_timings": scene_timings,
        "subtitle_cues": subtitle_cues,
    }


def scene_text_hash(text: str) -> str:
    return _sha256_text(text)
