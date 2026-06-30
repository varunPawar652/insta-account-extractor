"""Persist and load daily Instagram follower/following snapshots."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


def profile_url(username: str) -> str:
    return f"https://www.instagram.com/{username}/"


def enrich_account(entry: dict[str, Any]) -> dict[str, Any]:
    enriched = dict(entry)
    enriched["profile_url"] = profile_url(entry["username"])
    return enriched


def enrich_accounts(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [enrich_account(entry) for entry in entries]


def history_dir(base_dir: Path, target_username: str) -> Path:
    return base_dir / target_username.lower()


def snapshot_path(base_dir: Path, target_username: str, snapshot_date: date) -> Path:
    return history_dir(base_dir, target_username) / f"{snapshot_date.isoformat()}.json"


def save_daily_snapshot(
    base_dir: Path,
    target_username: str,
    followers: list[dict[str, Any]],
    following: list[dict[str, Any]],
    *,
    snapshot_date: date | None = None,
    fetched_at: datetime | None = None,
) -> Path:
    day = snapshot_date or datetime.now(timezone.utc).date()
    moment = fetched_at or datetime.now(timezone.utc)
    directory = history_dir(base_dir, target_username)
    directory.mkdir(parents=True, exist_ok=True)

    payload = {
        "date": day.isoformat(),
        "target_username": target_username,
        "fetched_at": moment.isoformat(),
        "follower_count": len(followers),
        "following_count": len(following),
        "followers": enrich_accounts(followers),
        "following": enrich_accounts(following),
    }

    path = snapshot_path(base_dir, target_username, day)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load_snapshot(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_snapshots(base_dir: Path, target_username: str) -> list[dict[str, Any]]:
    directory = history_dir(base_dir, target_username)
    if not directory.exists():
        return []

    snapshots: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        snapshots.append(load_snapshot(path))
    return snapshots


def list_tracked_accounts(base_dir: Path) -> list[str]:
    if not base_dir.exists():
        return []
    return sorted(
        path.name
        for path in base_dir.iterdir()
        if path.is_dir() and any(path.glob("*.json"))
    )


def save_uploaded_snapshot(base_dir: Path, payload: dict[str, Any]) -> Path:
    target_username = payload.get("target_username")
    snapshot_date = payload.get("date")
    followers = payload.get("followers", [])
    following = payload.get("following", [])

    if not target_username or not snapshot_date:
        raise ValueError("Snapshot JSON must include target_username and date.")

    day = date.fromisoformat(snapshot_date)
    fetched_at_raw = payload.get("fetched_at")
    fetched_at = (
        datetime.fromisoformat(fetched_at_raw)
        if fetched_at_raw
        else datetime.now(timezone.utc)
    )

    return save_daily_snapshot(
        base_dir,
        str(target_username),
        followers,
        following,
        snapshot_date=day,
        fetched_at=fetched_at,
    )


def accounts_by_id(entries: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    return {int(entry["user_id"]): entry for entry in entries}
