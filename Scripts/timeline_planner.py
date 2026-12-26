#!/usr/bin/env python3
"""Beat-synchronized Reel timeline planner generating Assets/cache/timeline.json."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Scripts.config.paths import CACHE_DIR  # noqa: E402
from Scripts.config.reels_presets import (  # noqa: E402
    FINAL_CPU_PRESET,
    PREVIEW_CPU_PRESET,
    REELS_FINAL_SAFE_ZONE,
    REELS_PREVIEW_SAFE_ZONE,
)
from Scripts.planner.crop_planner import compute_smart_9x16_crop  # noqa: E402

DEFAULT_STYLE_PROFILE = CACHE_DIR / "style_profile.json"
DEFAULT_CLIPS_METADATA = CACHE_DIR / "clips_metadata.json"
DEFAULT_AUDIO_BEATS = CACHE_DIR / "audio_beats.json"
DEFAULT_TIMELINE_OUTPUT = CACHE_DIR / "timeline.json"

ALLOWED_XFADE_TRANSITIONS = (
    "fade",
    "smoothleft",
    "slideup",
    "dissolve",
    "zoomin",
    "wipeleft",
    "fadeblack",
)

STYLE_TO_XFADE_MAP = {
    "hard_cut": ["fade", "zoomin", "smoothleft"],
    "dissolve_or_fade": ["dissolve", "fade", "smoothleft"],
    "flash_cut": ["fadeblack", "zoomin", "fade"],
}


def _load_json_optional(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _build_beat_grid(
    beat_times: list[float],
    bpm: float,
    target_duration: float,
) -> list[float]:
    """Build a monotonically increasing beat timestamp grid spanning [0.0, target_duration]."""
    safe_bpm = bpm if bpm > 20.0 else 120.0
    beat_interval = 60.0 / safe_bpm

    grid = sorted({round(float(t), 3) for t in beat_times if 0.0 <= float(t) <= target_duration + 0.05})
    if not grid:
        t = beat_interval
        while t < target_duration:
            grid.append(round(t, 3))
            t += beat_interval
    else:
        last_t = grid[-1]
        while last_t + beat_interval < target_duration:
            last_t += beat_interval
            grid.append(round(last_t, 3))

    return [t for t in grid if 0.0 < t < target_duration]


def _select_cut_timestamps(
    beat_grid: list[float],
    bpm: float,
    target_duration: float,
    hook_shot_sec: float,
    body_shot_sec: float,
    min_segment_sec: float,
) -> list[float]:
    """Select beat-aligned cut boundaries [0.0, ..., target_duration]."""
    if target_duration <= min_segment_sec * 1.5:
        return [0.0, round(target_duration, 3)]

    safe_bpm = bpm if bpm > 20.0 else 120.0
    beat_interval = 60.0 / safe_bpm
    hook_beats = max(1, int(round(hook_shot_sec / beat_interval)))
    body_beats = max(1, int(round(body_shot_sec / beat_interval)))

    cuts = [0.0]
    idx = 0
    is_hook = True
    while idx < len(beat_grid):
        step = hook_beats if is_hook else body_beats
        candidate_idx = idx + step - 1
        if candidate_idx >= len(beat_grid):
            break
        candidate_t = beat_grid[candidate_idx]
        if (candidate_t - cuts[-1]) >= min_segment_sec and (target_duration - candidate_t) >= min_segment_sec:
            cuts.append(round(candidate_t, 3))
            is_hook = False
            idx = candidate_idx + 1
        else:
            idx += 1

    # If beat grid was too sparse for multiple cuts, synthesize one beat-spaced midpoint if feasible
    if len(cuts) == 1 and target_duration >= min_segment_sec * 2.2:
        mid = round(min(target_duration - min_segment_sec, max(min_segment_sec, body_shot_sec)), 3)
        cuts.append(mid)

    cuts.append(round(target_duration, 3))
    return cuts


def _flatten_candidate_scenes(clips_data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Flatten clips_metadata.json scenes and rank by quality."""
    warnings: list[str] = []
    usable: list[dict[str, Any]] = []
    fallback: list[dict[str, Any]] = []

    for clip in clips_data.get("clips") or []:
        clip_path = clip.get("path")
        res = clip.get("resolution") or {}
        fps = float(clip.get("fps") or 30.0)
        has_audio = bool(clip.get("has_audio", False))
        for scene in clip.get("scenes") or []:
            dur = float(scene.get("duration_sec") or 0.0)
            if dur < 0.25 or not clip_path:
                continue
            entry = {
                "scene_id": scene["scene_id"],
                "source_path": clip_path,
                "source_filename": clip.get("filename") or Path(clip_path).name,
                "source_width": int(res.get("width") or 1080),
                "source_height": int(res.get("height") or 1920),
                "source_fps": fps,
                "source_has_audio": has_audio,
                "scene_start_sec": float(scene.get("start_sec") or 0.0),
                "scene_end_sec": float(scene.get("end_sec") or dur),
                "scene_duration_sec": dur,
                "quality_score": float(scene.get("quality_score") or 0.0),
                "sharpness_score": float(scene.get("sharpness_score") or 0.0),
                "usable": bool(scene.get("usable", False)),
                "roi_center": scene.get("roi_center") or {"x": 0.5, "y": 0.5},
                "motion": scene.get("motion") or {"motion_type": "static", "motion_energy": 0.0},
            }
            if entry["usable"]:
                usable.append(entry)
            else:
                fallback.append(entry)

    usable.sort(key=lambda s: (s["quality_score"], s["sharpness_score"]), reverse=True)
    fallback.sort(key=lambda s: (s["quality_score"], s["sharpness_score"]), reverse=True)

    if usable:
        return usable, warnings
    if fallback:
        warnings.append(
            "No scenes passed usable quality threshold; falling back to highest-scoring raw scenes."
        )
        return fallback, warnings
    return [], warnings


def _pick_scene_for_slot(
    candidates: list[dict[str, Any]],
    slot_index: int,
    needed_dur: float,
    used_scene_counts: dict[str, int],
    used_source_counts: dict[str, int],
    prev_scene_id: str | None,
    prev_source_path: str | None,
) -> dict[str, Any]:
    """Select best scene minimizing repetition and respecting quality + duration fit."""
    def score_candidate(sc: dict[str, Any]) -> tuple[Any, ...]:
        sid = sc["scene_id"]
        spath = sc["source_path"]
        not_same_scene = 1 if sid != prev_scene_id else 0
        not_same_file = 1 if spath != prev_source_path else 0
        unused_scene = 1 if used_scene_counts.get(sid, 0) == 0 else 0
        duration_fit = 1 if sc["scene_duration_sec"] >= needed_dur else 0
        # For slot 0 (hook), slightly reward higher motion energy alongside quality
        motion_bonus = min(3.0, float(sc["motion"].get("motion_energy", 0.0))) if slot_index == 0 else 0.0
        return (
            not_same_scene,
            unused_scene,
            not_same_file,
            duration_fit,
            -used_scene_counts.get(sid, 0),
            -used_source_counts.get(spath, 0),
            round(sc["quality_score"] + motion_bonus, 2),
        )

    best = max(candidates, key=score_candidate)
    used_scene_counts[best["scene_id"]] = used_scene_counts.get(best["scene_id"], 0) + 1
    used_source_counts[best["source_path"]] = used_source_counts.get(best["source_path"], 0) + 1
    return best


def _resolve_transition_cycle(
    style_profile: dict[str, Any] | None,
    transition_override: str,
) -> list[str]:
    if transition_override and transition_override != "auto":
        if transition_override not in ALLOWED_XFADE_TRANSITIONS:
            raise ValueError(
                f"Unsupported transition '{transition_override}'. "
                f"Allowed: {', '.join(ALLOWED_XFADE_TRANSITIONS)}"
            )
        return [transition_override]

    preferred = (
        (style_profile or {}).get("aggregated_profile", {}).get("preferred_transitions")
        or ["hard_cut"]
    )
    cycle: list[str] = []
    for item in preferred:
        for xf in STYLE_TO_XFADE_MAP.get(item, ["fade", "smoothleft"]):
            if xf not in cycle:
                cycle.append(xf)
    return cycle or ["fade", "smoothleft", "zoomin"]


def build_timeline(
    style_profile_path: str | Path = DEFAULT_STYLE_PROFILE,
    clips_metadata_path: str | Path = DEFAULT_CLIPS_METADATA,
    audio_beats_path: str | Path = DEFAULT_AUDIO_BEATS,
    output_path: str | Path = DEFAULT_TIMELINE_OUTPUT,
    target_duration_sec: float | None = None,
    transition_duration_sec: float = 0.25,
    transition_mode: str = "auto",
    zoom_strength: float = 0.12,
    audio_override_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compile style, clips, and beat analysis into a beat-synced timeline.json."""
    clips_path = Path(clips_metadata_path).expanduser().resolve()
    clips_data = _load_json_optional(clips_path)
    if not clips_data:
        raise FileNotFoundError(f"clips_metadata.json not found: {clips_path}")

    candidates, warnings = _flatten_candidate_scenes(clips_data)
    if not candidates:
        raise ValueError("No valid video scenes found in clips_metadata.json")

    style_data = _load_json_optional(Path(style_profile_path).expanduser().resolve())
    beats_data = _load_json_optional(Path(audio_beats_path).expanduser().resolve())

    agg_style = (style_data or {}).get("aggregated_profile") or {}
    hook_shot_sec = float(agg_style.get("hook_shot_duration_sec") or 1.2)
    body_shot_sec = float(agg_style.get("target_shot_duration_sec") or 1.5)
    style_target_dur = float(agg_style.get("target_duration_sec") or 15.0)
    style_bpm = float(agg_style.get("estimated_bpm") or 120.0)

    # Resolve audio track & beat grid
    selected_track: dict[str, Any] | None = None
    if audio_override_path is not None:
        override_p = Path(audio_override_path).expanduser().resolve()
        if not override_p.is_file():
            raise FileNotFoundError(f"Audio override file not found: {override_p}")
        selected_track = {"path": str(override_p), "filename": override_p.name}
        if beats_data:
            for tr in beats_data.get("tracks") or []:
                if Path(tr["path"]).resolve() == override_p:
                    selected_track = tr
                    break
    elif beats_data:
        non_silent = [t for t in (beats_data.get("tracks") or []) if not t.get("is_silent")]
        if non_silent:
            selected_track = non_silent[0]

    bpm = float((selected_track or {}).get("bpm") or style_bpm or 120.0)
    beat_times = list((selected_track or {}).get("beat_times") or [])
    strong_beat_times = {
        round(float(sb["time_sec"]), 3) for sb in ((selected_track or {}).get("strong_beats") or [])
    }

    if target_duration_sec is not None:
        total_duration = round(float(target_duration_sec), 3)
    elif selected_track and selected_track.get("duration_sec"):
        total_duration = round(min(style_target_dur, float(selected_track["duration_sec"])), 3)
        if total_duration < 1.5:
            total_duration = round(float(selected_track["duration_sec"]), 3)
    else:
        total_duration = round(style_target_dur, 3)

    if total_duration <= 0.4:
        raise ValueError(f"target_duration_sec must be > 0.4s (got {total_duration})")

    tr_dur = max(0.0, round(float(transition_duration_sec), 3))
    min_seg_dur = max(0.6, round(tr_dur * 2.5 + 0.1, 3)) if tr_dur > 0 else 0.5

    beat_grid = _build_beat_grid(beat_times, bpm=bpm, target_duration=total_duration)
    cuts = _select_cut_timestamps(
        beat_grid=beat_grid,
        bpm=bpm,
        target_duration=total_duration,
        hook_shot_sec=hook_shot_sec,
        body_shot_sec=body_shot_sec,
        min_segment_sec=min_seg_dur,
    )

    num_segments = len(cuts) - 1
    if num_segments <= 1:
        tr_dur = 0.0
    else:
        shortest_slot = min(cuts[i + 1] - cuts[i] for i in range(num_segments))
        max_safe_tr = round(shortest_slot * 0.4, 3)
        if tr_dur > max_safe_tr:
            warnings.append(
                f"Clamped transition_duration from {tr_dur}s to {max_safe_tr}s to fit shortest beat segment ({shortest_slot:.3f}s)."
            )
            tr_dur = max_safe_tr

    transition_cycle = _resolve_transition_cycle(style_data, transition_mode)
    used_scene_counts: dict[str, int] = {}
    used_source_counts: dict[str, int] = {}
    prev_scene_id: str | None = None
    prev_source_path: str | None = None

    segments: list[dict[str, Any]] = []
    half_tr = tr_dur / 2.0
    accumulated_dur = 0.0

    for idx in range(num_segments):
        beat_start = cuts[idx]
        beat_end = cuts[idx + 1]
        slot_dur = round(beat_end - beat_start, 3)

        in_pad = half_tr if (idx > 0 and tr_dur > 0) else 0.0
        out_pad = half_tr if (idx < num_segments - 1 and tr_dur > 0) else 0.0
        render_dur = round(slot_dur + in_pad + out_pad, 3)

        scene = _pick_scene_for_slot(
            candidates=candidates,
            slot_index=idx,
            needed_dur=render_dur,
            used_scene_counts=used_scene_counts,
            used_source_counts=used_source_counts,
            prev_scene_id=prev_scene_id,
            prev_source_path=prev_source_path,
        )
        prev_scene_id = scene["scene_id"]
        prev_source_path = scene["source_path"]

        avail_dur = scene["scene_duration_sec"]
        if avail_dur >= render_dur:
            # Slice centered window within scene bounds
            slack = avail_dur - render_dur
            src_start = round(scene["scene_start_sec"] + slack * 0.5, 3)
            src_end = round(src_start + render_dur, 3)
            speed_factor = 1.0
        else:
            # Slow down smoothly (max 1.5x stretch -> speed_factor >= 0.67) or trim safely
            src_start = round(scene["scene_start_sec"], 3)
            src_end = round(scene["scene_end_sec"], 3)
            speed_factor = round(max(0.5, avail_dur / max(render_dur, 0.01)), 4)
            if avail_dur / render_dur < 0.5:
                warnings.append(
                    f"Segment {idx} ({scene['scene_id']}) is shorter ({avail_dur}s) than needed ({render_dur}s); slowed down to 0.5x."
                )

        roi = scene["roi_center"]
        crop_plan = compute_smart_9x16_crop(
            src_width=scene["source_width"],
            src_height=scene["source_height"],
            roi_x=float(roi.get("x", 0.5)),
            roi_y=float(roi.get("y", 0.5)),
            safe_zone=REELS_FINAL_SAFE_ZONE,
        )

        # Alternate zoom_in and zoom_out; favor zoom_in on hook or strong-beat cuts
        is_strong = any(abs(beat_start - sb) <= 0.12 for sb in strong_beat_times)
        zoom_type = "zoom_in" if (idx == 0 or is_strong or idx % 2 == 0) else "zoom_out"
        z_amt = max(0.0, min(0.35, float(zoom_strength)))
        zoom_start = 1.0 if zoom_type == "zoom_in" else round(1.0 + z_amt, 3)
        zoom_end = round(1.0 + z_amt, 3) if zoom_type == "zoom_in" else 1.0

        transition_out: dict[str, Any] | None = None
        if idx < num_segments - 1 and tr_dur > 0:
            accumulated_dur = round(accumulated_dur + render_dur - (tr_dur if idx > 0 else 0.0), 3)
            xfade_offset = round(max(0.0, accumulated_dur - tr_dur), 3)
            transition_out = {
                "type": transition_cycle[idx % len(transition_cycle)],
                "duration_sec": tr_dur,
                "offset_sec": xfade_offset,
                "beat_midpoint_sec": beat_end,
            }
        elif idx < num_segments - 1:
            accumulated_dur = round(accumulated_dur + render_dur, 3)

        segments.append(
            {
                "segment_index": idx,
                "scene_id": scene["scene_id"],
                "source_path": scene["source_path"],
                "source_filename": scene["source_filename"],
                "source_has_audio": scene["source_has_audio"],
                "source_start_sec": src_start,
                "source_end_sec": src_end,
                "source_fps": scene["source_fps"],
                "beat_start_sec": beat_start,
                "beat_end_sec": beat_end,
                "slot_duration_sec": slot_dur,
                "render_duration_sec": render_dur,
                "speed_factor": speed_factor,
                "quality_score": scene["quality_score"],
                "crop": crop_plan.to_dict(),
                "zoom": {
                    "type": zoom_type,
                    "start_scale": zoom_start,
                    "end_scale": zoom_end,
                },
                "transition_out": transition_out,
            }
        )

    # Audio configuration
    if selected_track is not None:
        track_dur = float(selected_track.get("duration_sec") or total_duration)
        audio_config: dict[str, Any] = {
            "mode": "music",
            "path": selected_track["path"],
            "filename": selected_track.get("filename") or Path(selected_track["path"]).name,
            "bpm": bpm,
            "start_offset_sec": 0.0,
            "duration_sec": total_duration,
            "loop_required": track_dur + 0.05 < total_duration,
            "beat_times_in_reel": [t for t in beat_grid if t <= total_duration],
        }
    elif all(seg["source_has_audio"] for seg in segments):
        audio_config = {
            "mode": "clip_audio",
            "path": None,
            "bpm": bpm,
            "duration_sec": total_duration,
            "loop_required": False,
            "beat_times_in_reel": [t for t in beat_grid if t <= total_duration],
        }
    else:
        audio_config = {
            "mode": "silent",
            "path": None,
            "bpm": bpm,
            "duration_sec": total_duration,
            "loop_required": False,
            "beat_times_in_reel": [t for t in beat_grid if t <= total_duration],
        }

    timeline = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "ok",
        "total_duration_sec": total_duration,
        "segment_count": len(segments),
        "unique_scenes_used": len(used_scene_counts),
        "unique_sources_used": len(used_source_counts),
        "transition_duration_sec": tr_dur,
        "bpm": bpm,
        "beat_cuts_sec": cuts,
        "targets": {
            "preview": {
                "width": PREVIEW_CPU_PRESET.width,
                "height": PREVIEW_CPU_PRESET.height,
                "fps": PREVIEW_CPU_PRESET.fps,
                "safe_zone": REELS_PREVIEW_SAFE_ZONE.to_dict(),
            },
            "final": {
                "width": FINAL_CPU_PRESET.width,
                "height": FINAL_CPU_PRESET.height,
                "fps": FINAL_CPU_PRESET.fps,
                "safe_zone": REELS_FINAL_SAFE_ZONE.to_dict(),
            },
        },
        "audio": audio_config,
        "warnings": warnings,
        "segments": segments,
    }

    out = Path(output_path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    return timeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build beat-synchronized timeline.json from style, clips, and beat metadata."
    )
    parser.add_argument("--style-profile", default=str(DEFAULT_STYLE_PROFILE))
    parser.add_argument("--clips-metadata", default=str(DEFAULT_CLIPS_METADATA))
    parser.add_argument("--audio-beats", default=str(DEFAULT_AUDIO_BEATS))
    parser.add_argument("--audio", help="Optional override audio file path")
    parser.add_argument("--output", default=str(DEFAULT_TIMELINE_OUTPUT))
    parser.add_argument("--duration", type=float, help="Target Reel duration in seconds")
    parser.add_argument(
        "--transition-duration",
        type=float,
        default=0.25,
        help="Crossfade duration in seconds (0 for hard cuts, default: 0.25)",
    )
    parser.add_argument(
        "--transition",
        default="auto",
        help=f"Transition mode: 'auto' or one of {', '.join(ALLOWED_XFADE_TRANSITIONS)}",
    )
    parser.add_argument(
        "--zoom-strength",
        type=float,
        default=0.12,
        help="Zoom magnitude (e.g. 0.12 = 12%% push-in/pull-out, default: 0.12)",
    )
    parser.add_argument("--json", action="store_true", help="Print timeline JSON to stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        timeline = build_timeline(
            style_profile_path=args.style_profile,
            clips_metadata_path=args.clips_metadata,
            audio_beats_path=args.audio_beats,
            output_path=args.output,
            target_duration_sec=args.duration,
            transition_duration_sec=args.transition_duration,
            transition_mode=args.transition,
            zoom_strength=args.zoom_strength,
            audio_override_path=args.audio,
        )
    except Exception as exc:
        print(f"Timeline Planner Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(timeline, indent=2))
    else:
        print(
            f"Timeline Built [ok]: {timeline['segment_count']} segment(s), "
            f"{timeline['total_duration_sec']}s @ {timeline['bpm']} BPM, "
            f"audio={timeline['audio']['mode']} -> {args.output}"
        )
        for seg in timeline["segments"]:
            tr = seg["transition_out"]
            tr_txt = f" -> xfade({tr['type']} {tr['duration_sec']}s @ {tr['offset_sec']}s)" if tr else ""
            print(
                f"  [{seg['segment_index']}] {seg['source_filename']} "
                f"({seg['source_start_sec']}s..{seg['source_end_sec']}s) "
                f"beat {seg['beat_start_sec']}s..{seg['beat_end_sec']}s "
                f"{seg['zoom']['type']}{tr_txt}"
            )
        for w in timeline["warnings"]:
            print(f"  [WARN] {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
