"""Validator and loader for Assets/audio/music_manifest.json."""

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any

from Scripts.analyzers.media_inspector import inspect_media
from Scripts.config.paths import AUDIO_DIR, DEFAULT_MUSIC_MANIFEST

ALLOWED_LICENSE_TYPES = {
    "royalty-free",
    "creative-commons",
    "licensed-commercial",
    "original",
    "public-domain",
}

REQUIRED_TRACK_FIELDS = (
    "id",
    "filename",
    "title",
    "artist",
    "license_type",
    "source",
    "authorized",
)


@dataclass(frozen=True)
class TrackValidationIssue:
    """Single validation error or warning for a manifest or track entry."""

    severity: str
    track_id: str | None
    message: str


@dataclass
class ManifestValidationResult:
    """Aggregated outcome of validating music_manifest.json."""

    manifest_path: str
    valid: bool
    schema_version: int | None
    total_tracks: int
    valid_tracks: list[dict[str, Any]] = field(default_factory=list)
    errors: list[TrackValidationIssue] = field(default_factory=list)
    warnings: list[TrackValidationIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize validation report into a JSON-friendly dictionary."""
        return {
            "manifest_path": self.manifest_path,
            "valid": self.valid,
            "schema_version": self.schema_version,
            "total_tracks": self.total_tracks,
            "valid_track_count": len(self.valid_tracks),
            "valid_tracks": self.valid_tracks,
            "errors": [asdict(e) for e in self.errors],
            "warnings": [asdict(w) for w in self.warnings],
        }


def _resolve_audio_file(audio_dir: Path, filename: str) -> Path | None:
    """Resolve filename safely inside audio_dir, blocking path traversal."""
    base = audio_dir.resolve()
    candidate = (base / filename).resolve()
    if not candidate.is_relative_to(base):
        return None
    return candidate


def _validate_single_track(
    track: Any,
    index: int,
    seen_ids: set[str],
    audio_dir: Path,
    probe_audio: bool,
) -> tuple[dict[str, Any] | None, list[TrackValidationIssue], list[TrackValidationIssue]]:
    errors: list[TrackValidationIssue] = []
    warnings: list[TrackValidationIssue] = []

    if not isinstance(track, dict):
        errors.append(
            TrackValidationIssue("error", None, f"Track at index {index} must be a JSON object")
        )
        return None, errors, warnings

    track_id = str(track.get("id") or f"index-{index}")

    for req_field in REQUIRED_TRACK_FIELDS:
        val = track.get(req_field)
        if val is None or (isinstance(val, str) and not val.strip()):
            errors.append(
                TrackValidationIssue(
                    "error", track_id, f"Missing or empty required field '{req_field}'"
                )
            )

    if isinstance(track.get("id"), str):
        if track["id"] in seen_ids:
            errors.append(
                TrackValidationIssue("error", track_id, f"Duplicate track id '{track['id']}'")
            )
        seen_ids.add(track["id"])

    authorized = track.get("authorized")
    if authorized is not True:
        errors.append(
            TrackValidationIssue(
                "error",
                track_id,
                "Track is not explicitly authorized (requires 'authorized': true)",
            )
        )

    license_type = track.get("license_type")
    if isinstance(license_type, str) and license_type not in ALLOWED_LICENSE_TYPES:
        errors.append(
            TrackValidationIssue(
                "error",
                track_id,
                f"Unsupported license_type '{license_type}'; allowed: {sorted(ALLOWED_LICENSE_TYPES)}",
            )
        )

    if license_type == "creative-commons" and not str(track.get("attribution") or "").strip():
        warnings.append(
            TrackValidationIssue(
                "warning",
                track_id,
                "Creative Commons track has no 'attribution' field recorded",
            )
        )

    resolved_path: Path | None = None
    filename = track.get("filename")
    if isinstance(filename, str) and filename.strip():
        resolved_path = _resolve_audio_file(audio_dir, filename)
        if resolved_path is None:
            errors.append(
                TrackValidationIssue(
                    "error",
                    track_id,
                    f"Path traversal blocked for filename '{filename}'",
                )
            )
        elif not resolved_path.is_file():
            errors.append(
                TrackValidationIssue(
                    "error",
                    track_id,
                    f"Referenced audio file does not exist: {resolved_path}",
                )
            )
        elif probe_audio:
            try:
                info = inspect_media(resolved_path)
                if not info.has_audio or info.duration <= 0:
                    errors.append(
                        TrackValidationIssue(
                            "error",
                            track_id,
                            f"File has no valid audio stream or zero duration: {resolved_path.name}",
                        )
                    )
            except Exception as exc:
                errors.append(
                    TrackValidationIssue(
                        "error", track_id, f"ffprobe failed on '{resolved_path.name}': {exc}"
                    )
                )

    if errors:
        return None, errors, warnings

    validated_entry = dict(track)
    if resolved_path is not None:
        validated_entry["resolved_path"] = str(resolved_path)
    return validated_entry, errors, warnings


def validate_manifest(
    manifest_path: str | Path | None = None,
    audio_dir: str | Path | None = None,
    probe_audio: bool = False,
) -> ManifestValidationResult:
    """Validate music_manifest.json schema, authorization flags, and referenced files."""
    m_path = Path(manifest_path or DEFAULT_MUSIC_MANIFEST).expanduser().resolve()
    a_dir = Path(audio_dir or m_path.parent or AUDIO_DIR).expanduser().resolve()

    result = ManifestValidationResult(
        manifest_path=str(m_path),
        valid=False,
        schema_version=None,
        total_tracks=0,
    )

    if not m_path.is_file():
        result.errors.append(
            TrackValidationIssue("error", None, f"Manifest file not found: {m_path}")
        )
        return result

    try:
        data = json.loads(m_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        result.errors.append(
            TrackValidationIssue("error", None, f"Invalid JSON in manifest: {exc}")
        )
        return result

    if not isinstance(data, dict):
        result.errors.append(
            TrackValidationIssue("error", None, "Manifest root must be a JSON object")
        )
        return result

    schema_version = data.get("schema_version")
    if schema_version != 1:
        result.errors.append(
            TrackValidationIssue(
                "error", None, f"Unsupported schema_version '{schema_version}' (expected 1)"
            )
        )
    else:
        result.schema_version = schema_version

    tracks = data.get("tracks")
    if not isinstance(tracks, list):
        result.errors.append(
            TrackValidationIssue("error", None, "Manifest must contain a 'tracks' list")
        )
        return result

    result.total_tracks = len(tracks)
    if len(tracks) == 0:
        result.warnings.append(
            TrackValidationIssue(
                "warning",
                None,
                "Manifest contains 0 tracks; add authorized audio before rendering with music",
            )
        )

    seen_ids: set[str] = set()
    for idx, track in enumerate(tracks):
        validated_entry, errs, warns = _validate_single_track(
            track, idx, seen_ids, a_dir, probe_audio
        )
        result.errors.extend(errs)
        result.warnings.extend(warns)
        if validated_entry is not None:
            result.valid_tracks.append(validated_entry)

    result.valid = len(result.errors) == 0
    return result


def get_authorized_track(
    track_id: str,
    manifest_path: str | Path | None = None,
    audio_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Return a single authorized track entry or raise ValueError if missing/invalid."""
    report = validate_manifest(manifest_path=manifest_path, audio_dir=audio_dir, probe_audio=True)
    if not report.valid:
        details = "; ".join(e.message for e in report.errors)
        raise ValueError(f"Music manifest validation failed: {details}")

    for track in report.valid_tracks:
        if track["id"] == track_id:
            return track
    raise ValueError(f"Authorized track '{track_id}' not found in {report.manifest_path}")
