#!/usr/bin/env python3
"""Create sample daily snapshots so charts can be previewed before real history exists."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from history_store import save_daily_snapshot


def account(user_id: int, username: str, full_name: str = "") -> dict:
    return {
        "username": username,
        "full_name": full_name or username.title(),
        "user_id": user_id,
        "is_private": False,
        "is_verified": False,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create demo daily snapshot history.")
    parser.add_argument("--target", default="demo_account", help="Demo target username")
    parser.add_argument("--history-dir", default="history", help="History directory")
    return parser.parse_args()


def create_demo_history(target: str = "demo_account", history_dir: Path | str = "history") -> None:
    base_dir = Path(history_dir)
    normalized_target = target.strip() or "demo_account"

    day_three = datetime.now(timezone.utc).date()
    day_two = day_three - timedelta(days=1)
    day_one = day_three - timedelta(days=2)

    save_daily_snapshot(
        base_dir,
        normalized_target,
        followers=[
            account(1001, "alex_photo"),
            account(1002, "maya_travels"),
            account(1003, "code_daily"),
            account(1004, "foodie_nyc"),
        ],
        following=[
            account(2001, "design_hub"),
            account(2002, "startup_news"),
        ],
        snapshot_date=day_one,
        fetched_at=datetime.combine(day_one, datetime.min.time(), tzinfo=timezone.utc).replace(hour=9),
    )

    save_daily_snapshot(
        base_dir,
        normalized_target,
        followers=[
            account(1001, "alex_photo"),
            account(1002, "maya_travels"),
            account(1003, "code_daily"),
            account(1005, "music_lab"),
            account(1006, "fitness_go"),
        ],
        following=[
            account(2001, "design_hub"),
            account(2003, "photo_class"),
        ],
        snapshot_date=day_two,
        fetched_at=datetime.combine(day_two, datetime.min.time(), tzinfo=timezone.utc).replace(hour=9),
    )

    save_daily_snapshot(
        base_dir,
        normalized_target,
        followers=[
            account(1001, "alex_photo"),
            account(1003, "code_daily"),
            account(1005, "music_lab"),
            account(1006, "fitness_go"),
            account(1007, "art_corner"),
        ],
        following=[
            account(2001, "design_hub"),
            account(2003, "photo_class"),
            account(2004, "travel_maps"),
        ],
        snapshot_date=day_three,
        fetched_at=datetime.combine(day_three, datetime.min.time(), tzinfo=timezone.utc).replace(hour=9),
    )

    print(f"Created 3 demo snapshots for @{normalized_target} in {base_dir / normalized_target.lower()}")


def main() -> int:
    args = parse_args()
    create_demo_history(args.target, args.history_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
