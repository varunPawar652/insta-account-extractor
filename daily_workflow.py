"""Fetch today's snapshot and compare it with yesterday."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from generate_daily_charts import DailyChange, compute_daily_changes
from history_store import load_snapshots, profile_url
from instagram_service import FetchConfig, FetchError, FetchResult, ProgressCallback, run_fetch


@dataclass
class SnapshotComparison:
    list_type: str
    previous_date: str
    current_date: str
    added: list[dict[str, Any]]
    removed: list[dict[str, Any]]
    previous_total: int
    current_total: int
    net_change: int


@dataclass
class DailyWorkflowResult:
    target_username: str
    profile_link: str
    today_date: str
    today_snapshot_path: Path
    yesterday_date: str | None
    followers: SnapshotComparison | None
    following: SnapshotComparison | None
    fetch_summary: dict[str, Any]


class DailyWorkflowError(Exception):
    pass


def normalize_username(value: str) -> str:
    return value.strip().lstrip("@")


def find_yesterday_snapshot(
    snapshots: list[dict[str, Any]],
    today: date,
) -> dict[str, Any] | None:
    if not snapshots:
        return None

    yesterday = (today - timedelta(days=1)).isoformat()
    for snapshot in reversed(snapshots):
        if snapshot["date"] == yesterday:
            return snapshot

    today_iso = today.isoformat()
    prior = [snapshot for snapshot in snapshots if snapshot["date"] < today_iso]
    return prior[-1] if prior else None


def compare_lists(
    previous: dict[str, Any],
    current: dict[str, Any],
    list_key: str,
    list_type: str,
) -> SnapshotComparison:
    change = compute_daily_changes([previous, current], list_key)[0]
    return SnapshotComparison(
        list_type=list_type,
        previous_date=previous["date"],
        current_date=current["date"],
        added=change.added,
        removed=change.removed,
        previous_total=change.previous_total,
        current_total=change.total_count,
        net_change=change.net_change,
    )


def build_comparison_report(result: DailyWorkflowResult) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "target_username": result.target_username,
        "profile_link": result.profile_link,
        "today_date": result.today_date,
        "today_snapshot_path": str(result.today_snapshot_path),
        "yesterday_date": result.yesterday_date,
        "fetch_summary": result.fetch_summary,
    }

    if result.followers:
        payload["followers"] = asdict(result.followers)
    if result.following:
        payload["following"] = asdict(result.following)

    return payload


def run_daily_workflow(
    *,
    target_username: str,
    login_username: str,
    password: str,
    history_dir: Path,
    output_dir: Path,
    session_dir: Path,
    on_progress: ProgressCallback | None = None,
) -> DailyWorkflowResult:
    target = normalize_username(target_username)
    if not target:
        raise DailyWorkflowError("Target username is required.")
    if not login_username.strip():
        raise DailyWorkflowError("Login username is required for live fetch.")

    if on_progress:
        on_progress("profile", 0)

    try:
        fetch_result = run_fetch(
            FetchConfig(
                target_username=target,
                login_username=login_username.strip(),
                password=password,
                output_dir=output_dir,
                session_dir=session_dir,
                history_dir=history_dir,
                fetch_followers=True,
                fetch_following=True,
                save_history=True,
            ),
            on_progress=on_progress,
        )
    except FetchError as exc:
        raise DailyWorkflowError(str(exc)) from exc

    if not fetch_result.history_path:
        raise DailyWorkflowError("Today's snapshot was not saved.")

    today = datetime.now(timezone.utc).date()
    snapshots = load_snapshots(history_dir, fetch_result.summary["target_username"])
    today_snapshot = snapshots[-1]
    yesterday_snapshot = find_yesterday_snapshot(snapshots[:-1], today)

    followers_comparison = None
    following_comparison = None
    yesterday_date = None

    if yesterday_snapshot:
        yesterday_date = yesterday_snapshot["date"]
        followers_comparison = compare_lists(
            yesterday_snapshot,
            today_snapshot,
            "followers",
            "followers",
        )
        following_comparison = compare_lists(
            yesterday_snapshot,
            today_snapshot,
            "following",
            "following",
        )

    return DailyWorkflowResult(
        target_username=fetch_result.summary["target_username"],
        profile_link=profile_url(fetch_result.summary["target_username"]),
        today_date=today_snapshot["date"],
        today_snapshot_path=fetch_result.history_path,
        yesterday_date=yesterday_date,
        followers=followers_comparison,
        following=following_comparison,
        fetch_summary=fetch_result.summary,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Open a target profile, fetch followers and following, "
            "save today's snapshot, and compare with yesterday."
        )
    )
    parser.add_argument("--target", help="Public Instagram username to track")
    parser.add_argument("--login-user", help="Instagram login username")
    parser.add_argument("--password", help="Instagram password")
    parser.add_argument("--history-dir", default="history")
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--session-dir", default=".")
    parser.add_argument("--report-dir", default="output")
    return parser.parse_args()


def print_comparison(label: str, comparison: SnapshotComparison | None) -> None:
    if comparison is None:
        print(f"{label}: no yesterday snapshot to compare")
        return

    print(
        f"{label}: +{len(comparison.added)} added, "
        f"-{len(comparison.removed)} removed, "
        f"net {comparison.net_change:+d} "
        f"({comparison.previous_total} -> {comparison.current_total})"
    )
    for account in comparison.added:
        print(f"  added  {account['user_id']} @{account['username']} {account['profile_url']}")
    for account in comparison.removed:
        print(f"  removed {account['user_id']} @{account['username']} {account['profile_url']}")


def main() -> int:
    load_dotenv()
    args = parse_args()

    target = args.target or os.getenv("TARGET_USERNAME", "")
    login_user = args.login_user or os.getenv("INSTAGRAM_USERNAME", "")
    password = args.password or os.getenv("INSTAGRAM_PASSWORD", "")

    if not target:
        print("Target username required. Use --target.", file=sys.stderr)
        return 1

    try:
        result = run_daily_workflow(
            target_username=target,
            login_username=login_user,
            password=password,
            history_dir=Path(args.history_dir),
            output_dir=Path(args.output_dir),
            session_dir=Path(args.session_dir),
            on_progress=lambda label, count: print(f"{label}: {count}", flush=True),
        )
    except DailyWorkflowError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{result.target_username.lower()}_daily_workflow_{result.today_date}.json"
    report_path.write_text(json.dumps(build_comparison_report(result), indent=2) + "\n", encoding="utf-8")

    print(f"Profile: {result.profile_link}")
    print(f"Saved today's snapshot: {result.today_snapshot_path}")
    if result.yesterday_date:
        print(f"Compared with yesterday: {result.yesterday_date}")
    else:
        print("No yesterday snapshot found. Run again tomorrow to compare day-over-day changes.")
    print_comparison("Followers", result.followers)
    print_comparison("Following", result.following)
    print(f"Report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
