#!/usr/bin/env python3
"""Fetch Instagram followers and following lists for a public account."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import instaloader
from dotenv import load_dotenv

from history_store import enrich_accounts, save_daily_snapshot


@dataclass
class AccountEntry:
    username: str
    full_name: str
    user_id: int
    is_private: bool
    is_verified: bool


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Fetch followers and following for a public Instagram account. "
            "Instagram requires a logged-in session even for public profiles."
        )
    )
    parser.add_argument(
        "--target",
        help="Public Instagram username to fetch (or set TARGET_USERNAME in .env)",
    )
    parser.add_argument(
        "--username",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        help="Directory for exported files (default: output)",
    )
    parser.add_argument(
        "--session-dir",
        default=".",
        help="Directory to store/load session files (default: current directory)",
    )
    parser.add_argument(
        "--login-user",
        help="Your Instagram login used for API access (pass on command line only)",
    )
    parser.add_argument(
        "--password",
        help="Instagram password (pass on command line only; never stored in this app)",
    )
    parser.add_argument(
        "--followers-only",
        action="store_true",
        help="Fetch followers only",
    )
    parser.add_argument(
        "--history-dir",
        default="history",
        help="Directory for daily snapshots used by charts (default: history)",
    )
    parser.add_argument(
        "--following-only",
        action="store_true",
        help="Fetch following only",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="Skip saving the daily history snapshot",
    )
    return parser.parse_args()


def profile_to_entry(profile: instaloader.Profile) -> AccountEntry:
    return AccountEntry(
        username=profile.username,
        full_name=profile.full_name or "",
        user_id=profile.userid,
        is_private=profile.is_private,
        is_verified=profile.is_verified,
    )


def login(loader: instaloader.Instaloader, username: str, password: str, session_dir: Path) -> None:
    session_file = session_dir / f"session-{username}"

    if session_file.exists():
        try:
            loader.load_session_from_file(username, str(session_file))
            print(f"Loaded saved session for @{username}")
            return
        except Exception as exc:
            print(f"Saved session invalid ({exc}); logging in again...")

    if not password:
        raise SystemExit(
            "Password required. Pass --password on the command line."
        )

    print(f"Logging in as @{username}...")
    loader.login(username, password)
    loader.save_session_to_file(str(session_file))
    print(f"Session saved to {session_file}")


def fetch_profiles(
    iterator: instaloader.NodeIterator[instaloader.Profile],
    label: str,
) -> list[AccountEntry]:
    entries: list[AccountEntry] = []
    for index, profile in enumerate(iterator, start=1):
        entries.append(profile_to_entry(profile))
        if index % 100 == 0:
            print(f"  {label}: fetched {index}...")
    return entries


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_csv(path: Path, entries: list[AccountEntry]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["username", "full_name", "user_id", "is_private", "is_verified"],
        )
        writer.writeheader()
        writer.writerows(asdict(entry) for entry in entries)


def main() -> int:
    load_dotenv()
    args = parse_args()

    if args.followers_only and args.following_only:
        print("Choose at most one of --followers-only and --following-only.", file=sys.stderr)
        return 1

    fetch_followers = not args.following_only
    fetch_following = not args.followers_only

    target_username = args.target or args.username
    login_username = args.login_user or args.target or args.username
    password = args.password or ""

    if not target_username:
        print(
            "Public target account required. Use --target.",
            file=sys.stderr,
        )
        return 1

    if not login_username:
        print(
            "Login required. Pass --login-user and --password on the command line.",
            file=sys.stderr,
        )
        return 1

    output_dir = Path(args.output_dir)
    session_dir = Path(args.session_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    session_dir.mkdir(parents=True, exist_ok=True)

    loader = instaloader.Instaloader(
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        download_geotags=False,
        download_comments=False,
        save_metadata=False,
        compress_json=False,
        quiet=True,
    )

    try:
        login(loader, login_username, password, session_dir)
        profile = instaloader.Profile.from_username(loader.context, target_username)
    except instaloader.exceptions.BadCredentialsException:
        print("Login failed: invalid username or password.", file=sys.stderr)
        return 1
    except instaloader.exceptions.TwoFactorAuthRequiredException:
        print(
            "Two-factor authentication is enabled. Import a browser session instead:\n"
            "  https://instaloader.github.io/troubleshooting.html",
            file=sys.stderr,
        )
        return 1
    except instaloader.exceptions.ConnectionException as exc:
        print(f"Could not reach Instagram: {exc}", file=sys.stderr)
        return 1
    except instaloader.exceptions.ProfileNotExistsException:
        print(f"Profile @{target_username} does not exist.", file=sys.stderr)
        return 1

    if profile.is_private:
        print(
            f"@{profile.username} is private. Follow it with @{login_username} "
            "or choose a public account.",
            file=sys.stderr,
        )
        return 1

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    prefix = output_dir / f"{target_username}_{timestamp}"

    followers: list[AccountEntry] = []
    following: list[AccountEntry] = []

    print(
        f"Public target: @{profile.username} "
        f"({profile.followers:,} followers, {profile.followees:,} following)"
    )

    if fetch_followers:
        print("Fetching followers...")
        followers = fetch_profiles(profile.get_followers(), "followers")
        print(f"Fetched {len(followers)} followers")

    if fetch_following:
        print("Fetching following...")
        following = fetch_profiles(profile.get_followees(), "following")
        print(f"Fetched {len(following)} following")

    summary = {
        "target_username": profile.username,
        "is_public": not profile.is_private,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "follower_count": len(followers),
        "following_count": len(following),
        "followers": enrich_accounts([asdict(entry) for entry in followers]),
        "following": enrich_accounts([asdict(entry) for entry in following]),
    }

    if followers and following:
        follower_names = {entry.username for entry in followers}
        following_names = {entry.username for entry in following}
        summary["not_following_back"] = sorted(following_names - follower_names)
        summary["not_followed_back"] = sorted(follower_names - following_names)

    json_path = Path(f"{prefix}.json")
    write_json(json_path, summary)
    print(f"Wrote {json_path}")

    if followers:
        followers_csv = Path(f"{prefix}_followers.csv")
        write_csv(followers_csv, followers)
        print(f"Wrote {followers_csv}")

    if following:
        following_csv = Path(f"{prefix}_following.csv")
        write_csv(following_csv, following)
        print(f"Wrote {following_csv}")

    if summary.get("not_following_back") is not None:
        print(f"Not following you back: {len(summary['not_following_back'])}")
        print(f"You don't follow back: {len(summary['not_followed_back'])}")

    if not args.no_history:
        history_path = save_daily_snapshot(
            Path(args.history_dir),
            profile.username,
            summary["followers"],
            summary["following"],
        )
        print(f"Saved daily history snapshot: {history_path}")
        print("Run generate_daily_charts.py after you have at least 2 daily snapshots.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
