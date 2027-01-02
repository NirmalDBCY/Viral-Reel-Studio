#!/usr/bin/env python3
"""
Weekly Google Drive cleanup for Indraiya Punithar.

Safely clears past-week images and videos strictly inside the configured
Indraiya Punithar Drive folder (15qYzCDygxMYFiW_VR9FhrUUqRtI8fIGe) using
recoverable Drive Trash (`gdrive mutate trash FILE_ID` — NEVER `empty-trash`).

Features:
  - Parses YYYY-MM-DD from filename prefix (falls back to IST modifiedTime).
  - Keeps anything within the configured retention window (default: 7 days).
  - Touches ONLY video/image files inside the target folder ID.
  - Exclusive lockfile prevents overlapping cron runs.
  - Logs every run & file decision to logs/DRIVE_CLEANUP_LOG.jsonl and updates
    history/DRIVE_CLEANUP_HISTORY.json.
  - Supports --dry-run (preview decisions without deleting) and --apply.
  - After --apply, re-lists the folder to confirm every trashed file is cleared.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

PROJECT_DIR = Path(__file__).resolve().parents[1]
AUTOMATION_CFG_PATH = PROJECT_DIR / "config" / "automation.json"
HISTORY_PATH = PROJECT_DIR / "history" / "DRIVE_CLEANUP_HISTORY.json"
LOG_PATH = PROJECT_DIR / "logs" / "DRIVE_CLEANUP_LOG.jsonl"
LOCK_PATH = PROJECT_DIR / "logs" / ".drive_cleanup.lock"

DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-")
MEDIA_EXTS = {".mp4", ".mov", ".png", ".jpg", ".jpeg", ".webp"}


def _ist_now() -> datetime:
    return datetime.now(ZoneInfo("Asia/Kolkata"))


def _append_log(record: dict[str, Any]) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    entry = {"timestamp_ist": _ist_now().isoformat(timespec="seconds"), **record}
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _load_history() -> dict[str, Any]:
    if not HISTORY_PATH.exists():
        return {"schema_version": 1, "runs": [], "trashed_files": []}
    return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))


def _save_history(data: dict[str, Any]) -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _is_media_file(item: dict[str, Any]) -> bool:
    mime = (item.get("mimeType") or "").lower()
    name = (item.get("name") or "").lower()
    if mime == "application/vnd.google-apps.folder":
        return False
    if mime.startswith("video/") or mime.startswith("image/"):
        return True
    return Path(name).suffix in MEDIA_EXTS


def _extract_item_date(item: dict[str, Any], tz: ZoneInfo) -> tuple[date, str]:
    name = item.get("name") or ""
    m = DATE_PREFIX_RE.match(name)
    if m:
        return date.fromisoformat(m.group(1)), "filename"
    mt = item.get("modifiedTime") or ""
    if mt:
        dt = datetime.fromisoformat(mt.replace("Z", "+00:00")).astimezone(tz)
        return dt.date(), "modifiedTime"
    raise ValueError(f"Cannot determine date for Drive item: {name}")


import time

ALLOWED_FOLDER_ID = "15qYzCDygxMYFiW_VR9FhrUUqRtI8fIGe"
ALLOWED_FOLDER_NAMES = {"indraiya punithar", "indraiya-punithar"}


def _run_gdrive_with_retry(cmd: list[str], retries: int = 4) -> subprocess.CompletedProcess[str]:
    last: subprocess.CompletedProcess[str] | None = None
    for attempt in range(1, retries + 1):
        res = subprocess.run(cmd, capture_output=True, text=True)
        last = res
        if res.returncode == 0:
            return res
        combined = f"{res.stderr or ''}\n{res.stdout or ''}".upper()
        if any(k in combined for k in ("RATE_LIMIT", "QUOTA EXCEEDED", "403", "429")) and attempt < retries:
            time.sleep(6 * attempt)
            continue
        break
    assert last is not None
    return last


def _verify_single_target_folder(gdrive_bin: str, folder_id: str) -> str:
    """Strict safety order: refuse to inspect or trash outside the single Indraiya Punithar folder."""
    if folder_id != ALLOWED_FOLDER_ID:
        raise RuntimeError(
            f"BLOCKED: Cleanup refused on unauthorized folder_id '{folder_id}'. "
            f"Strict single-folder policy allows ONLY '{ALLOWED_FOLDER_ID}' (Indraiya Punithar)."
        )
    res = _run_gdrive_with_retry([gdrive_bin, "readonly", "info", folder_id, "--json"])
    if res.returncode != 0:
        raise RuntimeError(f"gdrive readonly info failed: {(res.stderr or res.stdout).strip()[:400]}")
    info = json.loads((res.stdout or "{}").strip() or "{}")
    name = (info.get("name") or "").strip()
    mime = (info.get("mimeType") or "").strip()
    if mime and mime != "application/vnd.google-apps.folder":
        raise RuntimeError(f"BLOCKED: Target ID '{folder_id}' is not a folder ({mime}).")
    if name.lower() not in ALLOWED_FOLDER_NAMES:
        raise RuntimeError(
            f"BLOCKED: Target folder name '{name}' does not match allowed Indraiya Punithar folder."
        )
    return name


def _list_folder(gdrive_bin: str, folder_id: str) -> list[dict[str, Any]]:
    res = _run_gdrive_with_retry([gdrive_bin, "readonly", "ls", folder_id, "--json"])
    if res.returncode != 0:
        raise RuntimeError(f"gdrive readonly ls failed: {(res.stderr or res.stdout).strip()[:400]}")
    out = res.stdout.strip()
    return json.loads(out) if out else []


def main() -> int:
    parser = argparse.ArgumentParser(description="Clear past-week media from Indraiya Punithar Drive folder.")
    parser.add_argument("--apply", action="store_true", help="Move expired files to Google Drive Trash (recoverable).")
    parser.add_argument("--dry-run", action="store_true", help="Inspect and report without trashing (default).")
    parser.add_argument("--retention-days", type=int, help="Override retention window in days (default from config: 7).")
    parser.add_argument("--as-of", help="Override reference date YYYY-MM-DD (IST) for testing cutoff logic.")
    args = parser.parse_args()

    do_apply = bool(args.apply) and not bool(args.dry_run)

    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_fh = LOCK_PATH.open("w")
    try:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        _append_log({"status": "skipped", "reason": "lock_held_by_another_run"})
        return 0

    try:
        auto_cfg = json.loads(AUTOMATION_CFG_PATH.read_text(encoding="utf-8"))
        folder_id = auto_cfg["storage_policy"]["drive_folder_id"]
        cleanup_cfg = auto_cfg.get("weekly_drive_cleanup", {})
        retention_days = int(args.retention_days if args.retention_days is not None else cleanup_cfg.get("retention_days", 7))
        tz = ZoneInfo(auto_cfg["schedule"].get("timezone", "Asia/Kolkata"))
        today_ist = date.fromisoformat(args.as_of) if args.as_of else datetime.now(tz).date()
        cutoff_date = today_ist - timedelta(days=retention_days)

        gdrive_bin = shutil.which("gdrive") or ("/opt/antigravity/bin/gdrive" if Path("/opt/antigravity/bin/gdrive").exists() else None)
        if not gdrive_bin:
            raise RuntimeError("gdrive CLI not found in PATH or /opt/antigravity/bin")

        verified_name = _verify_single_target_folder(gdrive_bin, folder_id)
        items = _list_folder(gdrive_bin, folder_id)
        to_trash: list[dict[str, Any]] = []
        kept: list[dict[str, Any]] = []
        ignored: list[dict[str, Any]] = []

        for item in items:
            if not _is_media_file(item):
                ignored.append({"id": item.get("id"), "name": item.get("name"), "reason": "non_media_or_folder"})
                continue
            item_date, source = _extract_item_date(item, tz)
            age_days = (today_ist - item_date).days
            rec = {
                "id": item.get("id"),
                "name": item.get("name"),
                "mimeType": item.get("mimeType"),
                "size": int(item.get("size") or 0),
                "item_date": item_date.isoformat(),
                "date_source": source,
                "age_days": age_days,
            }
            # Strictly older than cutoff_date (e.g., age_days > 7) -> clear past week
            if item_date < cutoff_date:
                to_trash.append(rec)
            else:
                kept.append(rec)

        trashed: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        if do_apply and to_trash:
            for rec in to_trash:
                res = _run_gdrive_with_retry([gdrive_bin, "mutate", "trash", rec["id"]])
                if res.returncode == 0:
                    trashed.append({**rec, "trashed_at_ist": _ist_now().isoformat(timespec="seconds")})
                else:
                    errors.append({**rec, "error": (res.stderr or res.stdout).strip()[:300]})

            # Post-cleanup verification: confirm trashed IDs are no longer listed
            remaining_ids = {i.get("id") for i in _list_folder(gdrive_bin, folder_id)}
            still_present = [r["id"] for r in trashed if r["id"] in remaining_ids]
            if still_present:
                errors.append({"verify_error": "items_still_present_after_trash", "ids": still_present})

        summary = {
            "mode": "apply" if do_apply else "dry_run",
            "folder_id": folder_id,
            "folder_name": verified_name,
            "today_ist": today_ist.isoformat(),
            "retention_days": retention_days,
            "cutoff_date": cutoff_date.isoformat(),
            "total_items": len(items),
            "kept_count": len(kept),
            "eligible_count": len(to_trash),
            "trashed_count": len(trashed),
            "ignored_count": len(ignored),
            "errors_count": len(errors),
            "kept": kept,
            "eligible_or_trashed": trashed if do_apply else to_trash,
            "errors": errors,
        }

        _append_log(summary)
        hist = _load_history()
        hist.setdefault("runs", []).append({
            "timestamp_ist": _ist_now().isoformat(timespec="seconds"),
            "mode": summary["mode"],
            "cutoff_date": summary["cutoff_date"],
            "kept_count": summary["kept_count"],
            "eligible_count": summary["eligible_count"],
            "trashed_count": summary["trashed_count"],
            "errors_count": summary["errors_count"],
        })
        if trashed:
            hist.setdefault("trashed_files", []).extend(trashed)
        _save_history(hist)

        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 1 if errors else 0
    except Exception as exc:
        _append_log({"status": "failed", "error": str(exc)})
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    finally:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        lock_fh.close()


if __name__ == "__main__":
    raise SystemExit(main())
