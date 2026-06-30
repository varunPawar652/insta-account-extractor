"""Shared Instagram fetch logic for CLI and UI."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import instaloader

from history_store import enrich_accounts, save_daily_snapshot
from session_import import checkpoint_message


ProgressCallback = Callable[[str, int], None]


@dataclass
class AccountEntry:
    username: str
    full_name: str
    user_id: int
    is_private: bool
    is_verified: bool


@dataclass
class FetchConfig:
    target_username: str
    login_username: str
    password: str
    output_dir: Path
    session_dir: Path
    history_dir: Path
    fetch_followers: bool = True
    fetch_following: bool = True
    save_history: bool = True


@dataclass
class FetchResult:
    summary: dict
    json_path: Path
    followers_csv: Path | None
    following_csv: Path | None
    history_path: Path | None


class FetchError(Exception):
    pass


def normalize_target_username(value: str) -> str:
    value = value.strip().lstrip("@")
    if "instagram.com/" in value.lower():
        path = value.split("instagram.com/")[-1].split("?")[0].strip("/")
        return path.split("/")[0]
    return value


def instagram_api_error_message(exc: Exception) -> str:
    return (
        "Instagram rejected the API request (400 invalid request). "
        "This usually means the session is invalid, expired, or flagged.\n\n"
        "Fix:\n"
        "1. Log in to instagram.com in your browser and complete any verification\n"
        "2. Sidebar → Import browser session\n"
        "3. Wait 15–30 minutes if rate-limited, then retry Daily run"
    )


def prepare_profile(profile: instaloader.Profile) -> instaloader.Profile:
    """Normalize profile fields in-memory to avoid extra GraphQL metadata calls."""
    if profile._has_full_metadata:
        return profile
    profile._node = profile._normalize_profile_data(profile._node)
    profile._node.setdefault("is_private", False)
    profile._node.setdefault("is_verified", False)
    if "edge_followed_by" not in profile._node and "follower_count" in profile._node:
        profile._node["edge_followed_by"] = {"count": profile._node["follower_count"]}
    if "edge_follow" not in profile._node and "following_count" in profile._node:
        profile._node["edge_follow"] = {"count": profile._node["following_count"]}
    profile._has_full_metadata = True
    return profile


def profile_is_private(profile: instaloader.Profile) -> bool:
    profile = prepare_profile(profile)
    return bool(profile._node.get("is_private", False))


def load_target_profile(
    loader: instaloader.Instaloader,
    username: str,
) -> instaloader.Profile:
    from instaloader.structures import TopSearchResults

    normalized = normalize_target_username(username)
    if not normalized:
        raise FetchError("Target username is required.")

    errors: list[str] = []

    try:
        return prepare_profile(instaloader.Profile.from_username(loader.context, normalized))
    except instaloader.exceptions.ProfileNotExistsException as exc:
        errors.append(str(exc))

    try:
        for profile in TopSearchResults(loader.context, normalized).get_profiles():
            candidate = prepare_profile(profile)
            if str(candidate._node.get("username", "")).lower() == normalized.lower():
                return candidate
    except Exception as exc:
        errors.append(f"Top search fallback failed: {exc}")

    try:
        data = loader.context.get_json(
            "api/v1/users/web_profile_info/",
            params={"username": normalized},
            host="i.instagram.com",
        )
        user = data.get("data", {}).get("user")
        if user:
            if "pk" in user and "id" not in user:
                user["id"] = user["pk"]
            return prepare_profile(instaloader.Profile(loader.context, user))
        errors.append("Profile API returned no user data.")
    except instaloader.exceptions.QueryReturnedNotFoundException:
        errors.append("Instagram API returned 404 for this username.")
    except instaloader.exceptions.LoginRequiredException:
        errors.append("Login session expired. Re-import your browser session.")
    except instaloader.exceptions.AbortDownloadException as exc:
        errors.append(str(exc))
    except Exception as exc:
        errors.append(f"Profile API fallback failed: {exc}")

    details = "\n".join(f"- {item}" for item in errors)
    raise FetchError(
        f"Could not load @{normalized} with your current Instagram session, even though "
        "it may open fine in the Instagram app or website.\n\n"
        f"Details:\n{details}\n\n"
        "Try this:\n"
        "1. Copy the exact username from the profile URL, e.g. instagram.com/the.ai.engineer/\n"
        "2. Sidebar → Import browser session (after logging in on instagram.com)\n"
        "3. If that account blocked your login, switch to a different Instagram login\n"
        "4. Confirm it is a public profile, or that your login follows it if private"
    )


def profile_to_entry(profile: instaloader.Profile) -> AccountEntry:
    prepare_profile(profile)
    node = profile._node
    return AccountEntry(
        username=str(node.get("username", "")).lower(),
        full_name=node.get("full_name") or "",
        user_id=int(node.get("id") or node.get("pk")),
        is_private=bool(node.get("is_private", False)),
        is_verified=bool(node.get("is_verified", False)),
    )


def login(
    loader: instaloader.Instaloader,
    username: str,
    password: str,
    session_dir: Path,
) -> None:
    session_file = session_dir / f"session-{username}"

    if session_file.exists():
        try:
            loader.load_session_from_file(username, str(session_file))
            verified = loader.test_login()
            if verified and verified.lower() == username.lower():
                return
        except Exception:
            pass

    if not password:
        raise FetchError(
            "Password required, or import a browser session from the sidebar after completing "
            "Instagram's security checkpoint."
        )

    try:
        loader.login(username, password)
    except instaloader.exceptions.LoginException as exc:
        raise FetchError(checkpoint_message(exc)) from exc

    loader.save_session_to_file(str(session_file))


def fetch_profiles(
    iterator: instaloader.NodeIterator[instaloader.Profile],
    label: str,
    on_progress: ProgressCallback | None = None,
) -> list[AccountEntry]:
    entries: list[AccountEntry] = []
    for index, profile in enumerate(iterator, start=1):
        entries.append(profile_to_entry(profile))
        if on_progress and index % 25 == 0:
            on_progress(label, index)
    if on_progress and entries:
        on_progress(label, len(entries))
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


def run_fetch(
    config: FetchConfig,
    on_progress: ProgressCallback | None = None,
) -> FetchResult:
    if not config.fetch_followers and not config.fetch_following:
        raise FetchError("Select followers, following, or both.")

    config.output_dir.mkdir(parents=True, exist_ok=True)
    config.session_dir.mkdir(parents=True, exist_ok=True)

    target_username = normalize_target_username(config.target_username)
    if not target_username:
        raise FetchError("Target username is required.")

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
        login(loader, config.login_username, config.password, config.session_dir)
        profile = load_target_profile(loader, target_username)
    except instaloader.exceptions.BadCredentialsException as exc:
        raise FetchError("Login failed: invalid username or password.") from exc
    except instaloader.exceptions.LoginException as exc:
        raise FetchError(checkpoint_message(exc)) from exc
    except instaloader.exceptions.TwoFactorAuthRequiredException as exc:
        raise FetchError(
            "Two-factor authentication is enabled. Import a browser session instead."
        ) from exc
    except instaloader.exceptions.ConnectionException as exc:
        raise FetchError(f"Could not reach Instagram: {exc}") from exc
    except FetchError:
        raise
    except instaloader.exceptions.QueryReturnedBadRequestException as exc:
        raise FetchError(instagram_api_error_message(exc)) from exc

    resolved_username = str(profile._node.get("username", target_username)).lower()

    if profile_is_private(profile):
        raise FetchError(
            f"@{resolved_username} is private. "
            f"Follow it with @{config.login_username} or choose a public account."
        )

    followers: list[AccountEntry] = []
    following: list[AccountEntry] = []

    try:
        if config.fetch_followers:
            if on_progress:
                on_progress("status", 0)
            followers = fetch_profiles(profile.get_followers(), "followers", on_progress)

        if config.fetch_following:
            following = fetch_profiles(profile.get_followees(), "following", on_progress)
    except instaloader.exceptions.QueryReturnedBadRequestException as exc:
        raise FetchError(instagram_api_error_message(exc)) from exc
    except instaloader.exceptions.LoginRequiredException as exc:
        raise FetchError("Login session expired. Re-import your browser session.") from exc

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    prefix = config.output_dir / f"{resolved_username}_{timestamp}"

    summary = {
        "target_username": resolved_username,
        "is_public": not profile_is_private(profile),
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

    followers_csv = None
    following_csv = None
    if followers:
        followers_csv = Path(f"{prefix}_followers.csv")
        write_csv(followers_csv, followers)
    if following:
        following_csv = Path(f"{prefix}_following.csv")
        write_csv(following_csv, following)

    history_path = None
    if config.save_history:
        history_path = save_daily_snapshot(
            config.history_dir,
            resolved_username,
            summary["followers"],
            summary["following"],
        )

    return FetchResult(
        summary=summary,
        json_path=json_path,
        followers_csv=followers_csv,
        following_csv=following_csv,
        history_path=history_path,
    )
