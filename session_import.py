"""Import an Instagram session from a logged-in browser."""

from __future__ import annotations

import re
from pathlib import Path

import instaloader

SUPPORTED_BROWSERS = ("chrome", "firefox", "safari", "edge", "brave", "chromium")


class SessionImportError(Exception):
    pass


def checkpoint_message(exc: Exception) -> str:
    message = str(exc)
    if "Checkpoint required" not in message:
        return message

    match = re.search(r"Point your browser to (\S+)", message)
    url = match.group(1).rstrip(".") if match else "https://www.instagram.com/"
    if url.startswith("/"):
        url = f"https://www.instagram.com{url}"

    return (
        "Instagram blocked the password login and requires a security checkpoint.\n\n"
        f"1. Open this link and complete the verification: {url}\n"
        "2. Log in to Instagram in your browser (Chrome, Firefox, or Safari).\n"
        "3. In this app, use **Import browser session** in the sidebar (no password needed).\n"
        "4. Run Daily workflow again."
    )


def import_browser_session(browser: str, session_dir: Path) -> str:
    browser = browser.lower().strip()
    if browser not in SUPPORTED_BROWSERS:
        raise SessionImportError(f"Unsupported browser '{browser}'. Choose: {', '.join(SUPPORTED_BROWSERS)}")

    try:
        import browser_cookie3
    except ImportError as exc:
        raise SessionImportError(
            "Browser session import needs browser-cookie3. Run: "
            ".venv/bin/pip install browser-cookie3"
        ) from exc

    browser_loaders = {
        "brave": browser_cookie3.brave,
        "chrome": browser_cookie3.chrome,
        "chromium": browser_cookie3.chromium,
        "edge": browser_cookie3.edge,
        "firefox": browser_cookie3.firefox,
        "safari": browser_cookie3.safari,
    }

    cookies = {}
    for cookie in browser_loaders[browser]():
        if "instagram.com" in cookie.domain:
            cookies[cookie.name] = cookie.value

    if not cookies:
        raise SessionImportError(
            f"No Instagram cookies found in {browser}. "
            "Log in to instagram.com in that browser first, then retry."
        )

    loader = instaloader.Instaloader(quiet=True)
    loader.context.update_cookies(cookies)
    username = loader.test_login()
    if not username:
        raise SessionImportError(
            f"Could not verify Instagram login from {browser}. "
            "Complete the checkpoint in your browser, then try again."
        )

    session_dir.mkdir(parents=True, exist_ok=True)
    session_path = session_dir / f"session-{username}"
    loader.context.username = username
    loader.save_session_to_file(str(session_path))
    return username
