#!/usr/bin/env python3
"""
Reusable Daily Saint Reel Builder for Indraiya Punithar.

Usage:
  .venv/bin/python Indraiya-Punithar/pipeline/build_reel.py \
      --config Indraiya-Punithar/daily_configs/2026-12-26-saint-stephen.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from pipeline.music_synth import generate_sacred_ambient
from pipeline.renderer import render_reel
from pipeline.scene_audio_manager import mark_scene_approval
from pipeline.themes import record_theme_usage, select_daily_theme
from pipeline.tts_engine import synthesize_scene_narration


def main() -> None:
    parser = argparse.ArgumentParser(description="Build daily Indraiya Punithar 9:16 documentary Reel.")
    parser.add_argument("--config", required=True, type=Path, help="Path to daily saint JSON config.")
    parser.add_argument("--preview-only", action="store_true", help="Export only the opening preview poster PNG (no TTS).")
    parser.add_argument("--provider", choices=["voicestudio", "sarvam", "elevenlabs", "human"], help="Override TTS provider without altering locked voice_config.json.")
    parser.add_argument("--voicestudio-voice", help="Discovered VoiceStudio voice/profile ID.")
    parser.add_argument("--script-mode", choices=["tamil", "thanglish"], default="tamil", help="Narration text source for TTS synthesis.")
    parser.add_argument("--regen-scene", help="Regenerate audio for one scene ID while preserving all approved scene WAVs.")
    parser.add_argument("--approve-scene", help="Mark a single scene WAV as approved in manifest.json and exit.")
    parser.add_argument("--audio-only", action="store_true", help="Generate/assemble narration WAV + SRT without re-rendering video scenes.")
    parser.add_argument("--use-approved-audio", action="store_true", help="Assemble existing per-scene WAVs without making TTS API calls.")
    args = parser.parse_args()

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    date_str = cfg["meta"]["date"]
    slug = cfg["meta"]["slug"]
    saint_name = cfg["meta"]["saint_name_en"]

    history_theme_path = PROJECT_DIR / "history" / "COLOR_THEME_HISTORY.json"
    history_videos_path = PROJECT_DIR / "history" / "GENERATED_VIDEOS.json"

    out_audio_wav = PROJECT_DIR / "output" / "audio" / f"{date_str}-{slug}-narration.wav"
    scenes_dir = PROJECT_DIR / "output" / "audio" / f"{date_str}-{slug}-scenes"
    out_srt = PROJECT_DIR / "output" / "subtitles" / f"{date_str}-subtitles.srt"
    out_mp4 = PROJECT_DIR / "output" / "videos" / f"{date_str}-{slug}.mp4"
    out_preview = PROJECT_DIR / "output" / "previews" / f"{date_str}-{slug}-preview.png"
    fixed_preview = PROJECT_DIR / "previews" / "saint_preview.png"
    cache_dir = PROJECT_DIR / "output" / "audio" / f".tts_cache_{date_str}_{slug}"

    if args.approve_scene:
        entry = mark_scene_approval(scenes_dir, args.approve_scene, approved=True)
        print(f"[DONE] Approved scene '{args.approve_scene}': {entry['filename']} ({entry['duration_sec']:.2f}s)")
        return

    theme = select_daily_theme(
        history_theme_path,
        requested_theme_id=cfg["meta"].get("theme_id"),
        date_str=date_str,
    )
    print(f"[Theme] Selected unique theme: {theme['name']} ({theme['id']})")
    out_music_wav = PROJECT_DIR / "assets" / "background_music" / f"sacred_ambient_{theme['id']}.wav"

    if args.preview_only:
        from PIL import Image
        from pipeline.renderer import render_poster_frame

        portrait = Image.open(PROJECT_DIR / "assets" / cfg["scenes"][0]["image"]).convert("RGB")
        preview_img = render_poster_frame(
            cfg["meta"], theme, portrait, is_closing=False, ken_burns_p=0.15, is_preview=True
        )
        out_preview.parent.mkdir(parents=True, exist_ok=True)
        preview_img.convert("RGB").save(out_preview, quality=96)
        fixed_preview.parent.mkdir(parents=True, exist_ok=True)
        fixed_preview.write_bytes(out_preview.read_bytes())
        print(f"[DONE] Preview only: {out_preview}")
        return

    print("[TTS] Synthesizing/assembling narration per scene...")
    timing_data = synthesize_scene_narration(
        cfg["scenes"],
        out_wav=out_audio_wav,
        out_srt=out_srt,
        cache_dir=cache_dir,
        provider_override=args.provider,
        voice_id_override=args.voicestudio_voice,
        script_mode=args.script_mode,
        scenes_dir=scenes_dir,
        regen_scene_id=args.regen_scene,
        use_approved_audio=args.use_approved_audio,
    )
    print(
        f"[TTS] Provider={timing_data['provider']} | Voice={timing_data['voice_id']} | "
        f"Duration={timing_data['duration_sec']:.2f}s | "
        f"Scenes={len(timing_data['scene_timings'])} | Cues={len(timing_data['subtitle_cues'])}"
    )
    if args.audio_only:
        print(f"[DONE] Audio only: {out_audio_wav}")
        print(f"[DONE] Per-scene manifest: {scenes_dir / 'manifest.json'}")
        print(f"[DONE] Subtitles: {out_srt}")
        return

    # Save date-stamped narration copy for archival
    narration_archive = PROJECT_DIR / "output" / "subtitles" / f"{date_str}-narration.txt"
    narration_lines = []
    for sc in cfg["scenes"]:
        narration_lines.append(f"[{sc['id']}]")
        for c in sc.get("cues", []):
            narration_lines.append(c["tts_thanglish"])
        narration_lines.append("")
    narration_archive.write_text("\n".join(narration_lines).strip() + "\n", encoding="utf-8")

    print("[Music] Preparing unique slow copyright-free background music...")
    music_history_path = PROJECT_DIR / "history" / "MUSIC_HISTORY.json"
    m_hist = (
        json.loads(music_history_path.read_text(encoding="utf-8"))
        if music_history_path.exists()
        else {"schema_version": 1, "used_tracks": []}
    )
    used_other_dates = {
        t["track_id"] for t in m_hist.get("used_tracks", []) if t.get("date") != date_str
    }
    custom_music = cfg["meta"].get("music_file")
    if custom_music:
        track_id = cfg["meta"].get("music_track_id", Path(custom_music).stem)
        if track_id in used_other_dates:
            raise ValueError(
                f"Background music '{track_id}' was already used on a previous date. "
                "Pick a fresh unique copyright-free track."
            )
        music_src = PROJECT_DIR / "assets" / custom_music
        if not music_src.exists():
            raise FileNotFoundError(f"Configured music_file missing: {music_src}")
        out_music_wav = music_src
    else:
        track_id = f"synth_ambient_{theme['id']}"
        key_shift = int(cfg["meta"].get("music_key_shift", 0))
        generate_sacred_ambient(out_music_wav, duration_sec=timing_data["duration_sec"] + 1.0, key_shift=key_shift)

    print("[Render] Rendering 1080x1920 30 FPS Reel and opening preview poster...")
    result = render_reel(
        config=cfg,
        theme=theme,
        narration_wav=out_audio_wav,
        music_wav=out_music_wav,
        timing_data=timing_data,
        out_mp4=out_mp4,
        out_preview_png=out_preview,
        assets_root=PROJECT_DIR / "assets",
    )
    fixed_preview.parent.mkdir(parents=True, exist_ok=True)
    fixed_preview.write_bytes(out_preview.read_bytes())

    # Update music history (prevent repeats)
    tracks = [t for t in m_hist.get("used_tracks", []) if t.get("date") != date_str]
    tracks.append({
        "date": date_str,
        "saint": saint_name,
        "track_id": track_id,
        "title": cfg["meta"].get("music_title", track_id),
        "license": cfg["meta"].get("music_license", "Copyright-free / Public Domain"),
    })
    m_hist["used_tracks"] = tracks
    music_history_path.write_text(json.dumps(m_hist, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Update colour theme history & generated videos ledger
    record_theme_usage(history_theme_path, date_str, saint_name, theme)
    gen_hist = (
        json.loads(history_videos_path.read_text(encoding="utf-8"))
        if history_videos_path.exists()
        else {"schema_version": 1, "videos": []}
    )
    videos = [v for v in gen_hist.get("videos", []) if v.get("date") != date_str or v.get("slug") != slug]
    videos.append({
        "date": date_str,
        "slug": slug,
        "saint": saint_name,
        "theme_id": theme["id"],
        "voice_id": timing_data["voice_id"],
        "duration_sec": result["duration_sec"],
        "resolution": result["resolution"],
        "fps": result["fps"],
        "video_path": str(out_mp4.relative_to(PROJECT_DIR)),
        "preview_path": str(out_preview.relative_to(PROJECT_DIR)),
        "srt_path": str(out_srt.relative_to(PROJECT_DIR)),
    })
    gen_hist["videos"] = videos
    history_videos_path.parent.mkdir(parents=True, exist_ok=True)
    history_videos_path.write_text(json.dumps(gen_hist, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"[DONE] Video: {out_mp4}")
    print(f"[DONE] Preview: {out_preview}")
    print(f"[DONE] Subtitles: {out_srt}")


if __name__ == "__main__":
    main()
