"""Create a second snapshot from the latest fetch so daily charts can be previewed."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from history_store import load_snapshots, save_daily_snapshot


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a previous-day snapshot from the latest fetch for chart preview."
    )
    parser.add_argument("--target", required=True, help="Instagram username")
    parser.add_argument("--history-dir", default="history", help="History directory")
    parser.add_argument(
        "--days-back",
        type=int,
        default=1,
        help="How many days before the latest snapshot to place the baseline (default: 1)",
    )
    return parser.parse_args()


def seed_comparison_snapshot(
    base_dir: Path,
    target_username: str,
    *,
    days_back: int = 1,
) -> Path:
    snapshots = load_snapshots(base_dir, target_username)
    if not snapshots:
        raise ValueError(f"No snapshots found for @{target_username}.")

    latest = snapshots[-1]
    latest_day = date.fromisoformat(latest["date"])
    baseline_day = latest_day - timedelta(days=days_back)

    if any(snapshot["date"] == baseline_day.isoformat() for snapshot in snapshots):
        raise ValueError(
            f"A snapshot already exists for {baseline_day.isoformat()}. "
            "Fetch on a new day or delete the existing baseline snapshot."
        )

    followers = latest.get("followers", [])
    following = latest.get("following", [])

    baseline_followers = followers[:-2] if len(followers) > 2 else followers[: max(len(followers) - 1, 0)]
    baseline_following = following[:-1] if len(following) > 1 else following[: max(len(following) - 1, 0)]

    if not baseline_followers and not baseline_following:
        raise ValueError("Latest snapshot is too small to build a preview baseline.")

    fetched_at = datetime.combine(
        baseline_day,
        datetime.min.time(),
        tzinfo=timezone.utc,
    ).replace(hour=9)

    return save_daily_snapshot(
        base_dir,
        target_username,
        baseline_followers,
        baseline_following,
        snapshot_date=baseline_day,
        fetched_at=fetched_at,
    )


def main() -> int:
    args = parse_args()
    path = seed_comparison_snapshot(
        Path(args.history_dir),
        args.target,
        days_back=args.days_back,
    )
    print(f"Created preview baseline snapshot: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
