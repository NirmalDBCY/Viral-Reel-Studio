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
        _append_log({"status": "started", "target_date": target_date, "dry_run": bool(args.dry_run)})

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

        # Upload completed MP4 + preview PNG to Google Drive ONLY (never GitHub)
        import re
        import time

        gdrive_bin = shutil.which("gdrive") or ("/opt/antigravity/bin/gdrive" if Path("/opt/antigravity/bin/gdrive").exists() else None)
        if not gdrive_bin:
            _append_log({
                "status": "failed_drive_upload",
                "target_date": target_date,
                "video": str(out_mp4),
                "drive_folder_id": drive_folder_id,
                "error": "gdrive CLI not found in PATH or /opt/antigravity/bin",
            })
            return 3

        def _upload_with_retry(local_path: Path, retries: int = 3) -> tuple[bool, str, str]:
            last_err = ""
            for attempt in range(1, retries + 1):
                res_u = subprocess.run(
                    [gdrive_bin, "mutate", "upload", str(local_path), "--parent", drive_folder_id],
                    capture_output=True,
                    text=True,
                )
                out_txt = (res_u.stdout or "").strip()
                err_txt = (res_u.stderr or "").strip()
                if res_u.returncode == 0:
                    m_id = re.search(r"ID:\s*([A-Za-z0-9_-]{15,})", out_txt)
                    return True, (m_id.group(1) if m_id else ""), out_txt[:300]
                last_err = (err_txt or out_txt)[-500:]
                if "RATE_LIMIT" in last_err.upper() or "403" in last_err or "429" in last_err:
                    time.sleep(6 * attempt)
                    continue
                break
            return False, "", last_err

        out_preview = PROJECT_DIR / "output" / "previews" / f"{target_date}-{cfg['meta']['slug']}-preview.png"

        ok_v, vid_id, vid_msg = _upload_with_retry(out_mp4)
        if not ok_v:
            _append_log({
                "status": "failed_drive_upload",
                "target_date": target_date,
                "video": str(out_mp4),
                "drive_folder_id": drive_folder_id,
                "error": vid_msg,
            })
            return 4

        prev_id = ""
        prev_msg = ""
        if out_preview.exists():
            time.sleep(2)
            ok_p, prev_id, prev_msg = _upload_with_retry(out_preview)
            if not ok_p:
                _append_log({
                    "status": "partial_drive_upload",
                    "target_date": target_date,
                    "video": str(out_mp4),
                    "drive_video_id": vid_id,
                    "preview": str(out_preview),
                    "error": prev_msg,
                })
                return 5

        # Mark drive_uploaded in history/GENERATED_VIDEOS.json so future retries skip cleanly
        if GEN_HISTORY_PATH.exists():
            gh = json.loads(GEN_HISTORY_PATH.read_text(encoding="utf-8"))
            updated = False
            for item in gh.get("videos", []):
                if item.get("date") == target_date and item.get("slug") == cfg["meta"]["slug"]:
                    item["drive_uploaded"] = True
                    if vid_id:
                        item["drive_video_id"] = vid_id
                    if prev_id:
                        item["drive_preview_id"] = prev_id
                    updated = True
            if updated:
                GEN_HISTORY_PATH.write_text(json.dumps(gh, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        _append_log({
            "status": "completed",
            "target_date": target_date,
            "video": str(out_mp4),
            "preview": str(out_preview) if out_preview.exists() else None,
            "drive_folder_id": drive_folder_id,
            "drive_video_id": vid_id or None,
            "drive_preview_id": prev_id or None,
            "drive_output": vid_msg,
            "github_upload": "disabled",
        })
        print(f"[DONE] {target_date} video + preview uploaded to Google Drive folder {drive_folder_id}.")
        return 0
    finally:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        lock_fh.close()


if __name__ == "__main__":
    raise SystemExit(main())
