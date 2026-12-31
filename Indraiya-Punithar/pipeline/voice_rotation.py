"""
Unique Tamil voice rotation & acoustic QA manager for Indraiya Punithar.

Policy (user-specified 2026-12-31):
  - Never reuse a voice profile_id across videos unless explicitly instructed.
  - Even calendar dates (day % 2 == 0): unique younger female voice ("young adult").
  - Odd calendar dates  (day % 2 == 1): BOTH unique younger female AND unique younger male
    voices ("young adult"), alternating cleanly across scenes.
  - Flat edge-tts voices (ta-IN-PallaviNeural, ta-SG-VenbaNeural) are permanently banned.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import librosa
import numpy as np
import requests

from .voicestudio_client import VoiceStudioClient

PROJECT_DIR = Path(__file__).resolve().parents[1]
VOICE_HISTORY_PATH = PROJECT_DIR / "history" / "VOICE_HISTORY.json"

PITCH_ROTATION = ["moderate pitch", "low pitch", "high pitch"]
ACCENT_ROTATION = ["indian accent", "Auto"]


def load_voice_history(path: Path = VOICE_HISTORY_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "used_voices": []}
    return json.loads(path.read_text(encoding="utf-8"))


def save_voice_history(data: dict[str, Any], path: Path = VOICE_HISTORY_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def required_genders_for_date(date_str: str) -> list[str]:
    """Honor locked female-only policy in config/automation.json (fallback: even=female, odd=female+male)."""
    auto_cfg_path = PROJECT_DIR / "config" / "automation.json"
    if auto_cfg_path.exists():
        vp = json.loads(auto_cfg_path.read_text(encoding="utf-8")).get("voice_pool_policy", {})
        if not vp.get("male_voice_allowed", True):
            return ["female"]
    day = date.fromisoformat(date_str).day
    return ["female"] if (day % 2 == 0) else ["female", "male"]


def create_unique_voicestudio_profiles(
    date_str: str,
    saint_name: str,
    client: VoiceStudioClient | None = None,
    history_path: Path = VOICE_HISTORY_PATH,
) -> list[dict[str, Any]]:
    """Create fresh, non-reused young VoiceStudio Tamil profiles matching the even/odd date rule."""
    client = client or VoiceStudioClient()
    hist = load_voice_history(history_path)
    used_entries = hist.get("used_voices", [])
    used_ids = {e.get("profile_id") for e in used_entries}
    used_seeds = {int(e["seed"]) for e in used_entries if e.get("seed") is not None}

    genders = required_genders_for_date(date_str)
    existing_for_date = [e for e in used_entries if e.get("date") == date_str]
    if existing_for_date and {e.get("gender") for e in existing_for_date} >= set(genders):
        return existing_for_date

    day_num = date.fromisoformat(date_str).toordinal()
    created: list[dict[str, Any]] = []
    for idx, gender in enumerate(genders):
        pitch = PITCH_ROTATION[(day_num + idx) % len(PITCH_ROTATION)]
        accent = ACCENT_ROTATION[(day_num + idx) % len(ACCENT_ROTATION)]
        seed = 300 + ((day_num * 7 + idx * 53) % 8900)
        while seed in used_seeds:
            seed += 1
        used_seeds.add(seed)

        vd_states = json.dumps({
            "Gender": gender,
            "Age": "young adult",
            "Pitch": pitch,
            "Style": "Auto",
            "EnglishAccent": accent,
            "ChineseDialect": "Auto",
        })
        instruct = ", ".join(x for x in [gender, "young adult", pitch, accent] if x != "Auto")
        name = f"Indraiya Punithar Young {gender.title()} {date_str}"
        resp = requests.post(
            client.base_url + "/profiles",
            headers=client._headers(),
            data={
                "name": name,
                "kind": "design",
                "language": "Tamil",
                "seed": str(seed),
                "instruct": instruct,
                "vd_states": vd_states,
                "description": f"Unique younger Tamil {gender} devotional storyteller for {date_str} ({saint_name}).",
                "engine": "omnivoice",
            },
            timeout=60,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"POST /profiles failed HTTP {resp.status_code}: {resp.text[:300]}")
        prof = resp.json()
        pid = prof["id"]
        if pid in used_ids:
            raise RuntimeError(f"VoiceStudio returned previously used profile_id '{pid}'.")
        entry = {
            "date": date_str,
            "saint": saint_name,
            "provider": "voicestudio",
            "profile_id": pid,
            "name": name,
            "gender": gender,
            "age": "young adult",
            "pitch": pitch,
            "accent": accent,
            "instruct": instruct,
            "seed": seed,
            "role": "duet_alternating" if len(genders) == 2 else "single_narrator",
        }
        created.append(entry)
        used_entries.append(entry)

    hist["used_voices"] = used_entries
    save_voice_history(hist, history_path)
    return created


def check_scene_audio_qa(wav_path: Path, expected_gender: str) -> dict[str, Any]:
    """Validate Tamil speech audio quality, loudness, register, and natural pitch inflection."""
    y, sr = librosa.load(str(wav_path), sr=None)
    dur = len(y) / float(sr)
    rms = float(np.sqrt(np.mean(y ** 2)))
    f0, voiced, _ = librosa.pyin(y, fmin=60, fmax=450, sr=sr)
    vf0 = f0[voiced & ~np.isnan(f0)]
    med_f0 = float(np.median(vf0)) if len(vf0) else 0.0
    std_f0 = float(np.std(vf0)) if len(vf0) else 0.0

    issues: list[str] = []
    if dur < 1.0:
        issues.append(f"too_short ({dur:.2f}s)")
    if rms < 0.06:
        issues.append(f"too_quiet (rms={rms:.4f})")
    if std_f0 < 15.0:
        issues.append(f"too_flat (std_f0={std_f0:.1f}Hz)")
    if expected_gender == "female" and med_f0 < 160.0:
        issues.append(f"female_register_low (F0={med_f0:.1f}Hz)")
    if expected_gender == "male" and (med_f0 < 75.0 or med_f0 > 195.0):
        issues.append(f"male_register_out_of_range (F0={med_f0:.1f}Hz)")

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "duration_sec": round(dur, 3),
        "rms": round(rms, 4),
        "median_f0_hz": round(med_f0, 1),
        "std_f0_hz": round(std_f0, 1),
        "expected_gender": expected_gender,
    }
