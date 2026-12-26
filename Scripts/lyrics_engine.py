#!/usr/bin/env python3
"""Whisper & manual lyrics synchronization engine generating Assets/cache/lyrics.json."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.analyzers.media_inspector import inspect_media  # noqa: E402
from Scripts.config.paths import CACHE_DIR  # noqa: E402

DEFAULT_AUDIO_BEATS = CACHE_DIR / "audio_beats.json"
DEFAULT_LYRICS_OUTPUT = CACHE_DIR / "lyrics.json"
DEFAULT_WHISPER_CACHE = Path.home() / ".cache" / "whisper"

LARGE_WHISPER_MODELS = {"medium", "medium.en", "large", "large-v1", "large-v2", "large-v3", "turbo"}
TAMIL_CHAR_RE = re.compile(r"[\u0B80-\u0BFF]")
LRC_LINE_RE = re.compile(r"^\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]\s*(.*)$")


def detect_script_language(text: str, requested_language: str = "auto") -> str:
    """Detect whether lyrics contain Tamil script or English/Latin text."""
    if requested_language in {"ta", "en"}:
        return requested_language
    if TAMIL_CHAR_RE.search(text):
        return "ta"
    return "en"


def _distribute_words_in_window(
    line_text: str,
    start_sec: float,
    end_sec: float,
) -> list[dict[str, Any]]:
    """Allocate monotonically increasing word timestamps weighted by character length."""
    tokens = [tok for tok in line_text.strip().split() if tok]
    if not tokens:
        return []

    span = max(0.15, end_sec - start_sec)
    weights = [max(1, len(tok)) for tok in tokens]
    total_w = float(sum(weights))

    words: list[dict[str, Any]] = []
    cursor = float(start_sec)
    for idx, (tok, w) in enumerate(zip(tokens, weights)):
        word_dur = (span * w / total_w) if idx < len(tokens) - 1 else max(0.05, end_sec - cursor)
        w_start = round(cursor, 3)
        w_end = round(min(end_sec, cursor + word_dur), 3)
        if w_end <= w_start:
            w_end = round(w_start + 0.05, 3)
        words.append(
            {
                "word": tok,
                "start_sec": w_start,
                "end_sec": w_end,
                "confidence": 1.0,
            }
        )
        cursor = w_end
    return words


def align_manual_lyrics(
    lyrics_text: str,
    duration_sec: float,
    beat_times: list[float] | None = None,
    language: str = "auto",
) -> dict[str, Any]:
    """Parse LRC or plain-text lyrics (Tamil/English) and align onto audio duration/beats."""
    raw_lines = [ln.strip() for ln in lyrics_text.splitlines() if ln.strip()]
    if not raw_lines:
        raise ValueError("Manual lyrics text is empty")

    safe_dur = max(0.5, float(duration_sec))
    lrc_entries: list[tuple[float, str]] = []
    plain_lines: list[str] = []

    for ln in raw_lines:
        match = LRC_LINE_RE.match(ln)
        if match:
            mins = int(match.group(1))
            secs = int(match.group(2))
            frac_str = match.group(3) or "0"
            frac = int(frac_str) / (1000.0 if len(frac_str) == 3 else 100.0 if len(frac_str) == 2 else 10.0)
            ts = round(mins * 60.0 + secs + frac, 3)
            txt = match.group(4).strip()
            if txt:
                lrc_entries.append((ts, txt))
        else:
            plain_lines.append(ln)

    segments: list[dict[str, Any]] = []
    if lrc_entries:
        lrc_entries.sort(key=lambda item: item[0])
        for idx, (st, txt) in enumerate(lrc_entries):
            if st >= safe_dur:
                break
            next_st = lrc_entries[idx + 1][0] if idx + 1 < len(lrc_entries) else safe_dur
            en = round(min(safe_dur, max(st + 0.35, next_st - 0.05)), 3)
            words = _distribute_words_in_window(txt, st, en)
            segments.append(
                {
                    "segment_index": len(segments),
                    "text": txt,
                    "start_sec": round(st, 3),
                    "end_sec": en,
                    "language": detect_script_language(txt, language),
                    "words": words,
                }
            )
        source_mode = "manual_lrc"
        verified_sync = True
    else:
        n = len(plain_lines)
        start_pad = min(0.2, safe_dur * 0.05)
        end_pad = min(0.2, safe_dur * 0.05)
        usable_span = max(0.4, safe_dur - start_pad - end_pad)
        step = usable_span / float(n)
        beats = sorted(float(b) for b in (beat_times or []) if start_pad <= float(b) < safe_dur - 0.25)

        for idx, txt in enumerate(plain_lines):
            raw_st = start_pad + idx * step
            # Snap line start to nearest beat if within 0.25s and non-overlapping
            if beats:
                nearest = min(beats, key=lambda b: abs(b - raw_st))
                prev_end = segments[-1]["end_sec"] if segments else 0.0
                if abs(nearest - raw_st) <= 0.25 and nearest >= prev_end + 0.05:
                    raw_st = nearest
            raw_en = min(safe_dur - end_pad, (start_pad + (idx + 1) * step) - 0.05)
            if raw_en <= raw_st + 0.25:
                raw_en = min(safe_dur, raw_st + max(0.25, step * 0.9))

            st = round(raw_st, 3)
            en = round(raw_en, 3)
            words = _distribute_words_in_window(txt, st, en)
            segments.append(
                {
                    "segment_index": idx,
                    "text": txt,
                    "start_sec": st,
                    "end_sec": en,
                    "language": detect_script_language(txt, language),
                    "words": words,
                }
            )
        source_mode = "manual_text"
        verified_sync = False

    combined_text = " ".join(s["text"] for s in segments)
    return {
        "source_mode": source_mode,
        "language": detect_script_language(combined_text, language),
        "verified_sync": verified_sync,
        "segments": segments,
    }


def _check_whisper_model_cached(model_name: str, download_root: Path = DEFAULT_WHISPER_CACHE) -> bool:
    if not download_root.is_dir():
        return False
    return any(p.name.startswith(model_name) and p.suffix == ".pt" for p in download_root.iterdir())


def transcribe_with_whisper(
    audio_path: Path,
    language: str = "auto",
    model_name: str = "tiny",
    allow_download: bool = False,
    allow_large_model: bool = False,
) -> dict[str, Any]:
    """Run CPU Whisper transcription with word-level timestamps."""
    import whisper

    if model_name in LARGE_WHISPER_MODELS and not allow_large_model:
        raise PermissionError(
            f"Whisper model '{model_name}' requires explicit user permission (allow_large_model=True)."
        )

    if not allow_download and not _check_whisper_model_cached(model_name):
        raise FileNotFoundError(
            f"Whisper model '{model_name}' is not cached in {DEFAULT_WHISPER_CACHE}. "
            "Pass allow_download=True or provide manual lyrics."
        )

    model = whisper.load_model(model_name, device="cpu")
    transcribe_kwargs: dict[str, Any] = {
        "word_timestamps": True,
        "fp16": False,
    }
    if language in {"en", "ta"}:
        transcribe_kwargs["language"] = language

    result = model.transcribe(str(audio_path), **transcribe_kwargs)
    raw_segments = result.get("segments") or []
    detected_lang = str(result.get("language") or ("ta" if language == "ta" else "en"))

    segments: list[dict[str, Any]] = []
    for idx, seg in enumerate(raw_segments):
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        st = round(float(seg.get("start") or 0.0), 3)
        en = round(max(st + 0.1, float(seg.get("end") or st + 0.5)), 3)

        raw_words = seg.get("words") or []
        words: list[dict[str, Any]] = []
        for w in raw_words:
            w_txt = str(w.get("word") or "").strip()
            if not w_txt:
                continue
            w_st = round(float(w.get("start") or st), 3)
            w_en = round(max(w_st + 0.05, float(w.get("end") or w_st + 0.15)), 3)
            words.append(
                {
                    "word": w_txt,
                    "start_sec": w_st,
                    "end_sec": w_en,
                    "confidence": round(float(w.get("probability") or 1.0), 3),
                }
            )
        if not words:
            words = _distribute_words_in_window(text, st, en)

        segments.append(
            {
                "segment_index": idx,
                "text": text,
                "start_sec": st,
                "end_sec": en,
                "language": detect_script_language(text, detected_lang),
                "words": words,
            }
        )

    return {
        "source_mode": "whisper",
        "model_name": model_name,
        "language": detected_lang,
        "verified_sync": bool(segments),
        "segments": segments,
    }


def generate_lyrics(
    audio_path: str | Path | None = None,
    audio_beats_path: str | Path = DEFAULT_AUDIO_BEATS,
    manual_lyrics_path: str | Path | None = None,
    manual_lyrics_text: str | None = None,
    output_path: str | Path = DEFAULT_LYRICS_OUTPUT,
    language: str = "auto",
    model_name: str = "tiny",
    allow_download: bool = False,
    allow_large_model: bool = False,
    duration_override: float | None = None,
) -> dict[str, Any]:
    """Generate synchronized lyrics.json via manual lyrics or CPU Whisper."""
    beats_data: dict[str, Any] | None = None
    beats_p = Path(audio_beats_path).expanduser().resolve()
    if beats_p.is_file():
        beats_data = json.loads(beats_p.read_text(encoding="utf-8"))

    resolved_audio: Path | None = Path(audio_path).expanduser().resolve() if audio_path else None
    beat_times: list[float] = []
    audio_duration: float = float(duration_override or 0.0)

    if resolved_audio is None and beats_data:
        tracks = [t for t in (beats_data.get("tracks") or []) if not t.get("is_silent")]
        if tracks:
            resolved_audio = Path(tracks[0]["path"]).expanduser().resolve()
            beat_times = list(tracks[0].get("beat_times") or [])
            if audio_duration <= 0.0:
                audio_duration = float(tracks[0].get("duration_sec") or 0.0)
    elif beats_data and resolved_audio is not None:
        for tr in beats_data.get("tracks") or []:
            if Path(tr["path"]).resolve() == resolved_audio:
                beat_times = list(tr.get("beat_times") or [])
                if audio_duration <= 0.0:
                    audio_duration = float(tr.get("duration_sec") or 0.0)
                break

    if resolved_audio is not None and resolved_audio.is_file() and audio_duration <= 0.0:
        info = inspect_media(resolved_audio)
        audio_duration = info.duration

    warnings: list[str] = []
    error_message: str | None = None
    payload_core: dict[str, Any] = {
        "source_mode": "none",
        "language": language if language in {"en", "ta"} else "en",
        "verified_sync": False,
        "segments": [],
    }

    manual_txt = manual_lyrics_text
    if manual_txt is None and manual_lyrics_path is not None:
        mp = Path(manual_lyrics_path).expanduser().resolve()
        if not mp.is_file():
            error_message = f"Manual lyrics file not found: {mp}"
        else:
            manual_txt = mp.read_text(encoding="utf-8")

    if error_message is None and manual_txt is not None:
        try:
            payload_core = align_manual_lyrics(
                lyrics_text=manual_txt,
                duration_sec=audio_duration if audio_duration > 0.0 else 4.0,
                beat_times=beat_times,
                language=language,
            )
        except Exception as exc:
            error_message = f"Manual lyrics alignment failed: {exc}"
    elif error_message is None:
        if resolved_audio is None or not resolved_audio.is_file():
            error_message = "No valid audio file found for Whisper transcription."
        else:
            try:
                payload_core = transcribe_with_whisper(
                    audio_path=resolved_audio,
                    language=language,
                    model_name=model_name,
                    allow_download=allow_download,
                    allow_large_model=allow_large_model,
                )
            except Exception as exc:
                error_message = str(exc)

    status = "ok" if (error_message is None and payload_core["segments"]) else "error" if error_message else "empty"
    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "audio_path": str(resolved_audio) if resolved_audio else None,
        "duration_sec": round(audio_duration, 3),
        "source_mode": payload_core["source_mode"],
        "language": payload_core["language"],
        "verified_sync": payload_core["verified_sync"],
        "segment_count": len(payload_core["segments"]),
        "word_count": sum(len(s.get("words") or []) for s in payload_core["segments"]),
        "error": error_message,
        "warnings": warnings,
        "segments": payload_core["segments"],
    }

    out = Path(output_path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate word-level synchronized lyrics.json (Whisper or manual Tamil/English lyrics)."
    )
    parser.add_argument("--audio", help="Input audio/video file (defaults to audio_beats.json primary track)")
    parser.add_argument("--audio-beats", default=str(DEFAULT_AUDIO_BEATS))
    parser.add_argument("--manual-lyrics", help="Path to UTF-8 .txt or .lrc lyrics file")
    parser.add_argument("--text", help="Inline manual lyrics text (use \\n for line breaks)")
    parser.add_argument("--language", default="auto", choices=["auto", "en", "ta"])
    parser.add_argument("--model", default="tiny", help="Whisper model name (default: tiny)")
    parser.add_argument("--allow-download", action="store_true", help="Allow downloading non-large Whisper model")
    parser.add_argument("--allow-large-model", action="store_true", help="Allow medium/large Whisper models")
    parser.add_argument("--duration", type=float, help="Fallback duration in seconds when no audio file is given")
    parser.add_argument("--output", default=str(DEFAULT_LYRICS_OUTPUT))
    parser.add_argument("--json", action="store_true", help="Print JSON report to stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    inline_text = args.text.replace("\\n", "\n") if args.text else None
    report = generate_lyrics(
        audio_path=args.audio,
        audio_beats_path=args.audio_beats,
        manual_lyrics_path=args.manual_lyrics,
        manual_lyrics_text=inline_text,
        output_path=args.output,
        language=args.language,
        model_name=args.model,
        allow_download=args.allow_download,
        allow_large_model=args.allow_large_model,
        duration_override=args.duration,
    )
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(
            f"Lyrics Engine [{report['status']}]: mode={report['source_mode']}, "
            f"lang={report['language']}, segments={report['segment_count']}, "
            f"words={report['word_count']} -> {args.output}"
        )
        if report["error"]:
            print(f"  [ERROR] {report['error']}", file=sys.stderr)
    return 0 if report["status"] in {"ok", "empty"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
