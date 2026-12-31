"""
VoiceStudio REST API client for Indraiya Punithar.

Connects cleanly to a running headless VoiceStudio backend (default http://127.0.0.1:3900)
using documented REST endpoints — never invents engine names or voice IDs, never exposes
bearer tokens in logs or errors, and probes every generated file with ffprobe before
accepting it as valid audio.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import requests

PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ENV_PATH = PROJECT_DIR / ".env"


def load_project_env(env_path: Path = DEFAULT_ENV_PATH) -> None:
    """Load key=value pairs from Indraiya-Punithar/.env without overriding exported env vars."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def probe_audio_file(audio_path: Path) -> dict[str, Any]:
    """Validate audio file via ffprobe; raises RuntimeError if unreadable or zero-duration."""
    if not audio_path.exists() or audio_path.stat().st_size == 0:
        raise RuntimeError(f"Generated audio file is missing or empty: {audio_path}")
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,format_name,size:stream=codec_name,sample_rate,channels",
            "-of",
            "json",
            str(audio_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed to decode {audio_path.name} (file may be an API error body): "
            f"{proc.stderr.strip()[:240]}"
        )
    info = json.loads(proc.stdout)
    duration = float((info.get("format") or {}).get("duration") or 0.0)
    if duration <= 0.05:
        raise RuntimeError(f"Decoded audio duration too short ({duration:.3f}s): {audio_path}")
    stream = (info.get("streams") or [{}])[0]
    return {
        "path": str(audio_path),
        "duration_sec": round(duration, 3),
        "format_name": (info.get("format") or {}).get("format_name"),
        "size_bytes": int((info.get("format") or {}).get("size") or audio_path.stat().st_size),
        "codec": stream.get("codec_name"),
        "sample_rate": int(stream.get("sample_rate") or 0),
        "channels": int(stream.get("channels") or 0),
    }


class VoiceStudioClient:
    """Thin REST client targeting the running VoiceStudio backend."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_s: int = 900,
    ) -> None:
        load_project_env()
        self.base_url = (base_url or os.environ.get("VOICESTUDIO_URL") or "http://127.0.0.1:3900").rstrip("/")
        self.api_key = (api_key if api_key is not None else os.environ.get("OMNIVOICE_API_KEY", "")).strip()
        self.timeout_s = int(timeout_s)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers: dict[str, str] = {"X-OmniVoice-Client-Id": "indraiya-punithar"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if extra:
            headers.update(extra)
        return headers

    def _get_json(self, path: str, timeout: int = 30) -> Any:
        url = f"{self.base_url}{path}"
        resp = requests.get(url, headers=self._headers(), timeout=timeout)
        if resp.status_code in (401, 403):
            raise RuntimeError(
                f"VoiceStudio authentication failed (HTTP {resp.status_code}) on {path}. "
                "Verify OMNIVOICE_API_KEY in Indraiya-Punithar/.env."
            )
        if resp.status_code != 200:
            raise RuntimeError(f"VoiceStudio GET {path} HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def check_health(self) -> dict[str, Any]:
        return self._get_json("/health", timeout=15)

    def get_capabilities(self) -> dict[str, Any]:
        return self._get_json("/.well-known/voicestudio-speech", timeout=15)

    def get_openapi(self) -> dict[str, Any]:
        return self._get_json("/openapi.json", timeout=20)

    def list_tts_engines(self) -> Any:
        return self._get_json("/engines/tts", timeout=20)

    def list_models(self) -> Any:
        return self._get_json("/models", timeout=20)

    def list_voices(self) -> Any:
        return self._get_json("/v1/audio/voices", timeout=20)

    def install_model(self, repo_id: str) -> Any:
        url = f"{self.base_url}/models/install"
        resp = requests.post(
            url,
            headers=self._headers({"Content-Type": "application/json"}),
            json={"repo_id": repo_id},
            timeout=60,
        )
        if resp.status_code not in (200, 201, 202):
            raise RuntimeError(f"POST /models/install HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def get_model_install_status(self) -> Any:
        return self._get_json("/models/install/status", timeout=20)

    def generate_speech(
        self,
        text: str,
        voice: str,
        out_path: Path,
        model: str = "omnivoice",
        response_format: str = "wav",
        language: str | None = None,
        speed: float | None = None,
        instruct: str | None = None,
        instructions: str | None = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        """Call POST /v1/audio/speech and validate the decoded audio output via ffprobe."""
        if not text.strip():
            raise ValueError("Cannot synthesize empty text.")
        if not voice.strip():
            raise ValueError("voice must be a discovered VoiceStudio profile ID or preset voice.")

        payload: dict[str, Any] = {
            "model": model,
            "voice": voice,
            "input": text.strip(),
            "response_format": response_format,
        }
        if language:
            payload["language"] = language
        if speed is not None:
            payload["speed"] = float(speed)
        if instruct:
            payload["instruct"] = instruct
        if instructions:
            payload["instructions"] = instructions
        if seed is not None:
            payload["seed"] = int(seed)

        url = f"{self.base_url}/v1/audio/speech"
        resp = requests.post(
            url,
            headers=self._headers({"Content-Type": "application/json"}),
            json=payload,
            timeout=self.timeout_s,
        )
        if resp.status_code in (401, 403):
            if "model_licence_required" in resp.text:
                raise RuntimeError(
                    f"VoiceStudio model licence acceptance required (HTTP 403): {resp.text[:400]}"
                )
            raise RuntimeError(
                f"VoiceStudio authentication failed (HTTP {resp.status_code}) on /v1/audio/speech: {resp.text[:250]}"
            )
        if resp.status_code != 200:
            raise RuntimeError(
                f"VoiceStudio POST /v1/audio/speech HTTP {resp.status_code}: {resp.text[:400]}"
            )

        content_type = resp.headers.get("Content-Type", "").lower()
        if "application/json" in content_type or "text/html" in content_type:
            raise RuntimeError(
                f"VoiceStudio returned non-audio Content-Type '{content_type}': {resp.text[:300]}"
            )

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(resp.content)
        try:
            probe = probe_audio_file(out_path)
        except Exception:
            out_path.unlink(missing_ok=True)
            raise
        probe["voice"] = voice
        probe["model"] = model
        return probe

    def generate_native(
        self,
        endpoint: str,
        payload: dict[str, Any],
        out_path: Path,
    ) -> dict[str, Any]:
        """Call a native VoiceStudio endpoint discovered from /openapi.json (e.g. /generate)."""
        url = f"{self.base_url}{endpoint}"
        resp = requests.post(
            url,
            headers=self._headers({"Content-Type": "application/json"}),
            json=payload,
            timeout=self.timeout_s,
        )
        if resp.status_code != 200:
            raise RuntimeError(
                f"VoiceStudio POST {endpoint} HTTP {resp.status_code}: {resp.text[:400]}"
            )
        content_type = resp.headers.get("Content-Type", "").lower()
        if "audio/" in content_type or "octet-stream" in content_type:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(resp.content)
            return probe_audio_file(out_path)
        return resp.json()


def _cli() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Inspect a running VoiceStudio backend.")
    parser.add_argument(
        "command",
        choices=["health", "engines", "models", "voices", "capabilities", "openapi-paths"],
    )
    args = parser.parse_args()
    client = VoiceStudioClient()
    if args.command == "health":
        data = client.check_health()
    elif args.command == "engines":
        data = client.list_tts_engines()
    elif args.command == "models":
        data = client.list_models()
    elif args.command == "voices":
        data = client.list_voices()
    elif args.command == "capabilities":
        data = client.get_capabilities()
    else:
        spec = client.get_openapi()
        data = sorted(spec.get("paths", {}).keys())
    print(json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    _cli()
