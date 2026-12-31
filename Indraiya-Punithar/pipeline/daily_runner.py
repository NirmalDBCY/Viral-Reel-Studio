#!/usr/bin/env python3
"""
Idempotent daily scheduler runner for Indraiya Punithar (4:00 PM IST / Asia/Kolkata).

Responsibilities:
  1. Acquire exclusive lockfile so overlapping cron retries never duplicate generation.
  2. Read config/automation.json — enforce drive_only_video_storage=true and
     github_video_upload_enabled=false (never push videos to GitHub).
  3. Compute target date (default: tomorrow in Asia/Kolkata IST).
  4. Skip cleanly if target date already completed in history/GENERATED_VIDEOS.json.
  5. Log every attempt, voice ID(s), video filename, Drive destination, and errors to
     logs/AUTOMATION_LOG.jsonl.
  6. Never mark a run as completed if rendering or Drive upload fails.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT_DIR = Path(__file__).resolve().parents[1]
AUTOMATION_CFG_PATH = PROJECT_DIR / "config" / "automation.json"
GEN_HISTORY_PATH = PROJECT_DIR / "history" / "GENERATED_VIDEOS.json"
LOG_PATH = PROJECT_DIR / "logs" / "AUTOMATION_LOG.jsonl"
LOCK_PATH = PROJECT_DIR / "logs" / ".daily_runner.lock"


def _ist_now() -> datetime:
    return datetime.now(ZoneInfo("Asia/Kolkata"))


def _append_log(record: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {"timestamp_ist": _ist_now().isoformat(timespec="seconds"), **record}
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _find_config_for_date(date_str: str) -> Path | None:
    matches = sorted((PROJECT_DIR / "daily_configs").glob(f"{date_str}-*.json"))
    return matches[0] if matches else None


def _already_generated(date_str: str) -> dict | None:
    if not GEN_HISTORY_PATH.exists():
        return None
    data = json.loads(GEN_HISTORY_PATH.read_text(encoding="utf-8"))
    for v in data.get("videos", []):
        if v.get("date") == date_str and v.get("drive_uploaded", False):
            return v
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily Indraiya Punithar scheduled runner (IST).")
    parser.add_argument("--date", help="Explicit target date YYYY-MM-DD (defaults to tomorrow IST).")
    parser.add_argument("--dry-run", action="store_true", help="Check schedule/config/dedup without generating.")
    args = parser.parse_args()

    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_fh = LOCK_PATH.open("w")
    try:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        _append_log({"status": "skipped", "reason": "lock_held_by_another_run"})
        return 0

    try:
        auto_cfg = json.loads(AUTOMATION_CFG_PATH.read_text(encoding="utf-8"))
        storage = auto_cfg["storage_policy"]
        if storage.get("github_video_upload_enabled", False):
            raise RuntimeError("Unexpected github_video_upload_enabled=true; held per policy.")

        tz = ZoneInfo(auto_cfg["schedule"].get("timezone", "Asia/Kolkata"))
        now_ist = datetime.now(tz)
        target_date = args.date or (now_ist.date() + timedelta(days=int(auto_cfg["schedule"].get("target_offset_days", 1)))).isoformat()

        existing = _already_generated(target_date)
        if existing:
            _append_log({"status": "skipped", "target_date": target_date, "reason": "already_generated_and_uploaded", "video": existing.get("video_path")})
            print(f"[SKIP] {target_date} already generated and uploaded to Drive.")
            return 0

        cfg_path = _find_config_for_date(target_date)
        if args.dry_run:
            _append_log({
                "status": "dry_run",
                "target_date": target_date,
                "config_found": str(cfg_path) if cfg_path else None,
                "drive_folder_id": storage["drive_folder_id"],
                "github_video_upload_enabled": storage["github_video_upload_enabled"],
            })
            print(json.dumps({
                "now_ist": now_ist.isoformat(timespec="seconds"),
                "target_date": target_date,
                "config_found": str(cfg_path) if cfg_path else None,
                "drive_folder_id": storage["drive_folder_id"],
                "github_video_upload_enabled": storage["github_video_upload_enabled"],
            }, indent=2))
            return 0

        if not cfg_path:
            _append_log({
                "status": "pending_config",
                "target_date": target_date,
                "reason": f"No daily_configs/{target_date}-*.json found yet. Prepare daily config before rendering.",
            })
            print(f"[WAIT] No config prepared yet for {target_date}.", file=sys.stderr)
            return 2

        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        out_mp4 = PROJECT_DIR / "output" / "videos" / f"{target_date}-{cfg['meta']['slug']}.mp4"
        drive_folder_id = storage["drive_folder_id"]

        if not out_mp4.exists():
            cmd = [
                str(PROJECT_DIR.parent / ".venv" / "bin" / "python"),
                str(PROJECT_DIR / "pipeline" / "build_reel.py"),
                "--config", str(cfg_path),
                "--provider", "voicestudio",
                "--script-mode", "tamil",
            ]
            res = subprocess.run(cmd, cwd=str(PROJECT_DIR.parent), capture_output=True, text=True)
            if res.returncode != 0:
                _append_log({
                    "status": "failed_render",
                    "target_date": target_date,
                    "config": str(cfg_path),
                    "error": (res.stderr or res.stdout)[-500:],
                })
                return 1

        # Upload completed MP4 to Google Drive ONLY (never GitHub)
        gdrive_bin = shutil.which("gdrive")
        if not gdrive_bin:
            _append_log({
                "status": "failed_drive_upload",
                "target_date": target_date,
                "video": str(out_mp4),
                "drive_folder_id": drive_folder_id,
                "error": "gdrive CLI not found in PATH",
            })
            return 3

        up = subprocess.run(
            [gdrive_bin, "mutate", "upload", str(out_mp4), "--parent", drive_folder_id],
            capture_output=True,
            text=True,
        )
        if up.returncode != 0:
            _append_log({
                "status": "failed_drive_upload",
                "target_date": target_date,
                "video": str(out_mp4),
                "drive_folder_id": drive_folder_id,
                "error": (up.stderr or up.stdout)[-500:],
            })
            return 4

        _append_log({
            "status": "completed",
            "target_date": target_date,
            "video": str(out_mp4),
            "drive_folder_id": drive_folder_id,
            "drive_output": up.stdout.strip()[:300],
            "github_upload": "disabled",
        })
        print(f"[DONE] {target_date} uploaded to Google Drive folder {drive_folder_id}.")
        return 0
    finally:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        lock_fh.close()


if __name__ == "__main__":
    raise SystemExit(main())
