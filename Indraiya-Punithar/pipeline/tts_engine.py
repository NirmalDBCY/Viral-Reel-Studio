"""
Locked expressive Tamil narrator engine for Indraiya Punithar.

Supported natural expressive providers:
  - 'voicestudio': Self-hosted VoiceStudio REST API backend (default http://127.0.0.1:3900)
  - 'sarvam'     : Sarvam AI Bulbul Tamil TTS (requires SARVAM_API_KEY; native Indian Tamil prosody)
  - 'elevenlabs' : ElevenLabs multilingual/v3 TTS (requires valid ELEVENLABS_API_KEY + voice_id)
  - 'human'      : Pre-recorded human Tamil female voice-over WAV/MP3 supplied by the creator

Strict rules:
  - fallback_allowed=false (never switch voices silently)
  - Flat/robotic edge-tts voices (ta-IN-PallaviNeural, ta-SG-VenbaNeural) are permanently rejected.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import requests
import soundfile as sf

from .scene_audio_manager import (
    assemble_scenes_audio,
    load_manifest,
    normalize_to_48k_mono,
    save_manifest,
    scene_text_hash,
)
from .voicestudio_client import VoiceStudioClient, load_project_env

PROJECT_DIR = Path(__file__).resolve().parents[1]
VOICE_CONFIG_PATH = PROJECT_DIR / "voice" / "voice_config.json"
ELEVENLABS_API_BASE = "https://api.elevenlabs.io/v1"
SARVAM_API_URL = "https://api.sarvam.ai/text-to-speech"

REJECTED_VOICE_IDS = {
    "ta-IN-PallaviNeural",
    "ta-SG-VenbaNeural",
}


def load_locked_voice_config(
    config_path: Path = VOICE_CONFIG_PATH,
    provider_override: str | None = None,
    voice_id_override: str | None = None,
) -> dict[str, Any]:
    load_project_env()
    if not config_path.exists():
        raise FileNotFoundError(
            f"Locked voice config missing at {config_path}. Refusing to proceed with an unconfigured voice."
        )
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    provider = provider_override or cfg.get("provider", "")
    voice_id = voice_id_override if voice_id_override is not None else cfg.get("voice_id", "")

    if voice_id in REJECTED_VOICE_IDS:
        raise RuntimeError(
            f"Voice '{voice_id}' was permanently rejected by the user as unnatural/flat. "
            "Configure a valid expressive voice provider (VoiceStudio, Sarvam AI, ElevenLabs, or human recording)."
        )

    if provider == "voicestudio":
        vs_cfg = cfg.get("voicestudio", {}) if isinstance(cfg.get("voicestudio"), dict) else {}
        resolved_voice = (
            voice_id_override
            or os.environ.get("VOICESTUDIO_VOICE_ID", "").strip()
            or vs_cfg.get("voice_id", "")
        )
        cfg = {
            **cfg,
            "provider": "voicestudio",
            "voice_id": resolved_voice,
            "voicestudio": {
                **vs_cfg,
                "base_url": os.environ.get("VOICESTUDIO_URL", "").strip() or vs_cfg.get("base_url", "http://127.0.0.1:3900"),
                "voice_id": resolved_voice,
                "model": vs_cfg.get("model", "tts-1"),
                "language": os.environ.get("VOICESTUDIO_LANGUAGE", "").strip() or vs_cfg.get("language", "ta"),
                "speed": vs_cfg.get("speed"),
                "instructions": vs_cfg.get("instructions"),
            },
        }
        return cfg

    if provider == "sarvam":
        if not os.environ.get("SARVAM_API_KEY", "").strip():
            raise RuntimeError(
                "SARVAM_API_KEY is not set. Add your Sarvam AI API key to synthesize expressive Indian Tamil speech."
            )
    elif provider == "elevenlabs":
        if not os.environ.get("ELEVENLABS_API_KEY", "").strip():
            raise RuntimeError(
                "ELEVENLABS_API_KEY is not set. Add a valid sk_... ElevenLabs API key before rendering narration."
            )
        if not voice_id:
            raise RuntimeError("Missing voice_id for ElevenLabs in voice/voice_config.json.")
    elif provider == "human":
        pass
    else:
        raise RuntimeError(
            f"Unsupported or locked-out TTS provider '{provider}'. "
            "Use 'voicestudio', 'sarvam', 'elevenlabs', or 'human' (no silent fallback to robotic edge-tts)."
        )
    return cfg


def _synth_sarvam_wav(text: str, cfg: dict[str, Any], out_wav: Path) -> None:
    api_key = os.environ["SARVAM_API_KEY"].strip()
    headers = {
        "api-subscription-key": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "inputs": [text.strip()],
        "target_language_code": cfg.get("locale", "ta-IN"),
        "speaker": cfg.get("voice_id", "anushka"),
        "pitch": float(cfg.get("sarvam_pitch", -0.05)),
        "pace": float(cfg.get("sarvam_pace", 0.92)),
        "loudness": float(cfg.get("sarvam_loudness", 1.15)),
        "speech_sample_rate": 24000,
        "enable_preprocessing": True,
        "model": cfg.get("model_id", "bulbul:v2"),
    }
    resp = requests.post(SARVAM_API_URL, headers=headers, json=payload, timeout=60)
    if resp.status_code != 200:
        raise RuntimeError(f"Sarvam AI HTTP {resp.status_code}: {resp.text[:300]}")
    audios = resp.json().get("audios", [])
    if not audios:
        raise RuntimeError("Sarvam AI returned no audio bytes.")
    out_wav.write_bytes(base64.b64decode(audios[0]))


def _synth_elevenlabs_mp3(text: str, cfg: dict[str, Any], out_mp3: Path) -> None:
    api_key = os.environ["ELEVENLABS_API_KEY"].strip()
    voice_id = cfg["voice_id"]
    url = f"{ELEVENLABS_API_BASE}/text-to-speech/{voice_id}"
    headers = {
        "xi-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    payload = {
        "text": text.strip(),
        "model_id": cfg.get("model_id", "eleven_v3"),
        "voice_settings": cfg.get(
            "voice_settings",
            {
                "stability": 0.42,
                "similarity_boost": 0.80,
                "style": 0.45,
                "use_speaker_boost": True,
            },
        ),
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=60)
    if resp.status_code != 200:
        raise RuntimeError(f"ElevenLabs API HTTP {resp.status_code}: {resp.text[:300]}")
    out_mp3.write_bytes(resp.content)


def _trim_silence(samples: np.ndarray, sr: int, thresh_db: float = -42.0, pad_ms: int = 55) -> np.ndarray:
    if samples.size == 0:
        return samples
    thresh = 10.0 ** (thresh_db / 20.0)
    idx = np.where(np.abs(samples) > thresh)[0]
    if idx.size == 0:
        return samples
    pad = int(sr * pad_ms / 1000.0)
    return samples[max(0, int(idx[0]) - pad) : min(len(samples), int(idx[-1]) + pad)]


def _fmt_srt_time(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000.0))
    h = ms // 3_600_000
    ms %= 3_600_000
    m = ms // 60_000
    ms %= 60_000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _synth_voicestudio_wav(text: str, cfg: dict[str, Any], out_wav: Path) -> None:
    vs = cfg["voicestudio"]
    if not vs.get("voice_id"):
        raise RuntimeError(
            "VoiceStudio voice_id is not configured. Discover real voices with "
            "`pipeline/voicestudio_client.py voices` or set VOICESTUDIO_VOICE_ID in .env."
        )
    client = VoiceStudioClient(base_url=vs["base_url"])
    client.generate_speech(
        text=text,
        voice=vs["voice_id"],
        out_path=out_wav,
        model=vs.get("model", "omnivoice"),
        response_format="wav",
        language=vs.get("language") or None,
        speed=vs.get("speed"),
        instruct=vs.get("instruct"),
        instructions=vs.get("instructions"),
        seed=vs.get("seed"),
    )


def synthesize_scene_narration(
    scenes: list[dict[str, Any]],
    out_wav: Path,
    out_srt: Path,
    cache_dir: Path,
    sample_rate: int = 48000,
    provider_override: str | None = None,
    voice_id_override: str | None = None,
    script_mode: str = "tamil",
    scenes_dir: Path | None = None,
    regen_scene_id: str | None = None,
    use_approved_audio: bool = False,
) -> dict[str, Any]:
    cfg = load_locked_voice_config(
        provider_override=provider_override,
        voice_id_override=voice_id_override,
    )
    provider = cfg["provider"]
    voice_id = cfg["voice_id"]
    prefer_tamil = (
        script_mode == "tamil"
        if script_mode in ("tamil", "thanglish")
        else bool(cfg.get("prefer_tamil_unicode_for_provider", True))
    )

    if provider == "human" and not use_approved_audio:
        raise RuntimeError(
            "Provider is set to 'human' recording. Supply the recorded voice-over file path to assemble with music."
        )

    # Per-scene managed workflow (preserves approved scene WAVs & supports single-scene regen)
    if scenes_dir is not None:
        scenes_dir.mkdir(parents=True, exist_ok=True)
        cache_dir.mkdir(parents=True, exist_ok=True)
        manifest = load_manifest(scenes_dir)
        manifest["provider"] = provider
        manifest["voice_id"] = voice_id
        manifest["script_mode"] = script_mode
        manifest.setdefault("scenes", {})

        if not use_approved_audio:
            for s_idx, scene in enumerate(scenes):
                sid = scene["id"]
                cues = scene.get("cues", [])
                joined_text = " ".join(
                    (c["tts_tamil"] if (prefer_tamil and c.get("tts_tamil")) else c["tts_thanglish"])
                    for c in cues
                ).strip()
                t_hash = scene_text_hash(f"{provider}|{voice_id}|{script_mode}|{joined_text}")
                existing = manifest["scenes"].get(sid)
                scene_wav = scenes_dir / f"{sid}.wav"

                # Preserve approved audio unless explicitly targeted via regen_scene_id
                if existing and existing.get("approved") and sid != regen_scene_id and scene_wav.exists():
                    continue
                # If user asked to regenerate a specific scene, skip all others that already exist
                if regen_scene_id and sid != regen_scene_id and scene_wav.exists():
                    continue
                # Skip unchanged cached scene WAV
                if existing and existing.get("text_hash") == t_hash and sid != regen_scene_id and scene_wav.exists():
                    continue

                raw_ext = ".wav" if provider in ("sarvam", "voicestudio") else ".mp3"
                seg_raw = cache_dir / f"{sid}_raw{raw_ext}"
                if provider == "voicestudio":
                    _synth_voicestudio_wav(joined_text, cfg, seg_raw)
                elif provider == "sarvam":
                    _synth_sarvam_wav(joined_text, cfg, seg_raw)
                else:
                    _synth_elevenlabs_mp3(joined_text, cfg, seg_raw)

                dur = normalize_to_48k_mono(seg_raw, scene_wav, sample_rate=sample_rate)
                manifest["scenes"][sid] = {
                    "filename": scene_wav.name,
                    "duration_sec": round(dur, 3),
                    "provider": provider,
                    "voice_id": voice_id,
                    "script_mode": script_mode,
                    "text_hash": t_hash,
                    "text": joined_text,
                    "approved": False,
                }
                save_manifest(scenes_dir, manifest)

        return assemble_scenes_audio(
            scenes=scenes,
            scenes_dir=scenes_dir,
            out_wav=out_wav,
            out_srt=out_srt,
            sample_rate=sample_rate,
            default_scene_pause_ms=int(cfg.get("scene_pause_ms", 500)),
            voice_id=voice_id,
            provider=provider,
        )

    cache_dir.mkdir(parents=True, exist_ok=True)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_srt.parent.mkdir(parents=True, exist_ok=True)

    lead_in_sec = 0.65
    tail_out_sec = 1.60
    chunks: list[np.ndarray] = [np.zeros(int(sample_rate * lead_in_sec), dtype=np.float32)]
    cursor = lead_in_sec

    scene_timings: list[dict[str, Any]] = []
    subtitle_cues: list[dict[str, Any]] = []
    srt_lines: list[str] = []
    srt_idx = 1

    for s_idx, scene in enumerate(scenes):
        scene_start = 0.0 if s_idx == 0 else cursor
        cues = scene.get("cues", [])
        for c_idx, cue in enumerate(cues):
            tts_text = cue["tts_tamil"] if (prefer_tamil and cue.get("tts_tamil")) else cue["tts_thanglish"]
            subtitle_text = cue.get("subtitle_tamil", tts_text)
            raw_ext = ".wav" if provider in ("sarvam", "voicestudio") else ".mp3"
            seg_raw = cache_dir / f"s{s_idx:02d}_c{c_idx:02d}{raw_ext}"
            seg_wav = cache_dir / f"s{s_idx:02d}_c{c_idx:02d}_48k.wav"

            if provider == "voicestudio":
                _synth_voicestudio_wav(tts_text, cfg, seg_raw)
            elif provider == "sarvam":
                _synth_sarvam_wav(tts_text, cfg, seg_raw)
            else:
                _synth_elevenlabs_mp3(tts_text, cfg, seg_raw)

            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(seg_raw), "-ac", "1", "-ar", str(sample_rate), str(seg_wav)],
                check=True,
            )
            data, _ = sf.read(str(seg_wav), dtype="float32")
            data = _trim_silence(data, sample_rate)
            fade = min(len(data) // 4, int(sample_rate * 0.02))
            if fade > 2:
                data[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
                data[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)

            dur = len(data) / float(sample_rate)
            cue_start = cursor
            cue_end = cue_start + dur
            chunks.append(data)
            cursor = cue_end

            subtitle_cues.append({
                "scene_index": s_idx,
                "text": subtitle_text,
                "start_sec": round(cue_start, 3),
                "end_sec": round(cue_end + 0.16, 3),
            })
            srt_lines.append(
                f"{srt_idx}\n{_fmt_srt_time(cue_start)} --> {_fmt_srt_time(cue_end + 0.16)}\n{subtitle_text}\n"
            )
            srt_idx += 1

            pause_ms = cue.get("pause_after_ms", cfg.get("sentence_pause_ms", 380))
            if c_idx < len(cues) - 1:
                chunks.append(np.zeros(int(sample_rate * (pause_ms / 1000.0)), dtype=np.float32))
                cursor += pause_ms / 1000.0

        min_dur = float(scene.get("min_duration_sec", 0.0))
        scene_pause_ms = scene.get("scene_pause_ms", cfg.get("scene_pause_ms", 500))
        elapsed = cursor - scene_start
        pad_sec = max(scene_pause_ms / 1000.0, min_dur - elapsed)
        if s_idx == len(scenes) - 1:
            pad_sec = max(tail_out_sec, min_dur - elapsed)
        chunks.append(np.zeros(int(sample_rate * pad_sec), dtype=np.float32))
        cursor += pad_sec
        scene_timings.append({
            "index": s_idx,
            "id": scene["id"],
            "start_sec": round(scene_start, 3),
            "end_sec": round(cursor, 3),
            "duration_sec": round(cursor - scene_start, 3),
        })

    full_audio = np.concatenate(chunks)
    peak = float(np.max(np.abs(full_audio))) + 1e-6
    full_audio = full_audio * (0.80 / peak)
    sf.write(str(out_wav), full_audio, sample_rate, subtype="PCM_16")
    out_srt.write_text("\n".join(srt_lines), encoding="utf-8")

    return {
        "voice_id": voice_id,
        "provider": provider,
        "duration_sec": round(len(full_audio) / float(sample_rate), 3),
        "scene_timings": scene_timings,
        "subtitle_cues": subtitle_cues,
    }
