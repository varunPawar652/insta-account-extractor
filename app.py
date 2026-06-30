#!/usr/bin/env python3
"""Streamlit UI for Instagram follower/following tracking."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import instaloader
import streamlit as st
from dotenv import load_dotenv

from create_demo_history import create_demo_history
from daily_workflow import DailyWorkflowError, SnapshotComparison, build_comparison_report, run_daily_workflow
from generate_daily_charts import (
    DailyChange,
    build_combined_dashboard,
    compute_daily_changes,
)
from history_store import list_tracked_accounts, load_snapshots, save_uploaded_snapshot
from session_import import SessionImportError, import_browser_session
from instagram_service import FetchConfig, FetchError, instagram_api_error_message, normalize_target_username, run_fetch

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_HISTORY_DIR = PROJECT_ROOT / "history"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
DEFAULT_SESSION_DIR = PROJECT_ROOT


def inject_css(is_dark: bool) -> None:
    bg = "#09090b" if is_dark else "#ffffff"
    bg_subtle = "#0c0c0f" if is_dark else "#f9fafb"
    card = "#0c0c0f" if is_dark else "#ffffff"
    border = "#1e1e24" if is_dark else "#e4e4e7"
    text = "#fafafa" if is_dark else "#09090b"
    text_muted = "#71717a"
    shadow = "none" if is_dark else "0 1px 3px rgba(0,0,0,0.04), 0 1px 2px rgba(0,0,0,0.03)"

    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
        header[data-testid="stHeader"], #MainMenu, footer, [data-testid="stDecoration"] {{
            display: none !important;
        }}
        html, body, [data-testid="stAppViewContainer"], [data-testid="stApp"], .main, .block-container {{
            background-color: {bg} !important;
            color: {text} !important;
            font-family: 'DM Sans', -apple-system, sans-serif !important;
        }}
        .block-container {{
            padding-top: 1.5rem !important;
            max-width: 1360px !important;
        }}
        .hero-title {{
            font-size: 2rem;
            font-weight: 700;
            margin-bottom: 0.25rem;
        }}
        .hero-subtitle {{
            color: {text_muted};
            margin-bottom: 1.5rem;
        }}
        div[data-testid="stMetric"] {{
            background: {card};
            border: 1px solid {border};
            border-radius: 10px;
            padding: 0.75rem 1rem;
            box-shadow: {shadow};
        }}
        div[data-testid="stMetricLabel"] {{
            color: {text_muted} !important;
        }}
        button[data-baseweb="tab"] {{
            background: transparent !important;
            color: {text_muted} !important;
            font-weight: 500 !important;
            border-radius: 7px !important;
        }}
        button[data-baseweb="tab"][aria-selected="true"] {{
            color: {text} !important;
            background: {card} !important;
            border: 1px solid {border} !important;
        }}
        [data-baseweb="tab-highlight"], [data-baseweb="tab-border"] {{
            display: none !important;
        }}
        [data-baseweb="tab-list"] {{
            gap: 4px !important;
            background: {bg_subtle} !important;
            border: 1px solid {border} !important;
            border-radius: 10px !important;
            padding: 3px;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def format_display_date(value: str) -> str:
    return datetime.strptime(value, "%Y-%m-%d").strftime("%b %d, %Y")


def changes_to_rows(changes: list[DailyChange], list_type: str) -> list[dict]:
    rows: list[dict] = []
    for change in changes:
        for account in change.added:
            rows.append(
                {
                    "Date": format_display_date(change.date),
                    "List": list_type,
                    "Change": "Added",
                    "User ID": account["user_id"],
                    "Username": account["username"],
                    "Profile": account["profile_url"],
                }
            )
        for account in change.removed:
            rows.append(
                {
                    "Date": format_display_date(change.date),
                    "List": list_type,
                    "Change": "Removed",
                    "User ID": account["user_id"],
                    "Username": account["username"],
                    "Profile": account["profile_url"],
                }
            )
    return rows


def render_account_table(rows: list[dict]) -> None:
    if not rows:
        st.info("No changes recorded for this filter.")
        return

    frame = pd.DataFrame(rows)
    st.dataframe(
        frame,
        width="stretch",
        hide_index=True,
        column_config={
            "Profile": st.column_config.LinkColumn("Profile link", display_text="Open profile"),
            "User ID": st.column_config.NumberColumn(format="%d"),
        },
    )


def normalize_target(target: str) -> str:
    return normalize_target_username(target)


def load_demo_for_target(target: str, history_dir: Path) -> str:
    username = normalize_target(target) or "demo_account"
    create_demo_history(username, history_dir)
    st.session_state["selected_target"] = username
    return username


def render_unlock_charts_panel(
    target: str,
    history_dir: Path,
    snapshots: list[dict],
    *,
    context: str,
) -> None:
    username = normalize_target(target) or "demo_account"

    st.warning(
        f"**@{username}** needs at least 2 daily snapshots before charts appear. "
        "Load sample data for this account, or import snapshot JSON files from the Import tab."
    )

    if snapshots:
        st.caption(f"Latest snapshot: {format_display_date(snapshots[-1]['date'])}")

    col_demo, col_preview = st.columns(2)

    with col_demo:
        st.markdown(f"**Sample charts for @{username}**")
        st.caption("Creates 3 demo days with adds, removes, user IDs, and profile links.")
        if st.button(f"Load sample data for @{username}", key=f"demo_{context}"):
            load_demo_for_target(username, history_dir)
            st.rerun()

    with col_preview:
        st.markdown("**Preview baseline**")
        if len(snapshots) == 1:
            st.caption("Builds a yesterday baseline from your latest imported snapshot.")
            if st.button("Create preview baseline", key=f"preview_{context}"):
                from seed_preview_history import seed_comparison_snapshot

                try:
                    seed_comparison_snapshot(history_dir, target)
                    st.success("Preview baseline created. Charts unlocked.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        elif len(snapshots) == 0:
            st.caption("Import a snapshot from the Import tab, then create a preview baseline.")
        else:
            st.caption("You already have multiple snapshots for this account.")


def render_dashboard(target: str, history_dir: Path) -> None:
    snapshots = load_snapshots(history_dir, target)
    follower_changes = compute_daily_changes(snapshots, "followers")
    following_changes = compute_daily_changes(snapshots, "following")

    latest = snapshots[-1] if snapshots else None
    latest_follower_change = follower_changes[-1] if follower_changes else None

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Followers", f"{latest['follower_count']:,}" if latest else "—")
    col2.metric("Following", f"{latest['following_count']:,}" if latest else "—")
    col3.metric("Snapshot days", len(snapshots))
    col4.metric(
        "Latest net change",
        f"{latest_follower_change.net_change:+d}" if latest_follower_change else "—",
    )

    if len(snapshots) < 2:
        render_unlock_charts_panel(target, history_dir, snapshots, context="dashboard")
        return

    dashboard = build_combined_dashboard(target, snapshots, follower_changes, following_changes)
    st.plotly_chart(dashboard, width="stretch")


def render_changes_tab(target: str, history_dir: Path) -> None:
    snapshots = load_snapshots(history_dir, target)
    follower_changes = compute_daily_changes(snapshots, "followers")
    following_changes = compute_daily_changes(snapshots, "following")
    rows = changes_to_rows(follower_changes, "Followers") + changes_to_rows(following_changes, "Following")

    if not rows:
        render_unlock_charts_panel(target, history_dir, snapshots, context="changes")
        return

    frame = pd.DataFrame(rows)
    dates = sorted(frame["Date"].unique())
    selected_date = st.selectbox("Filter by day", ["All days", *dates])
    list_filter = st.multiselect("List type", ["Followers", "Following"], default=["Followers", "Following"])
    change_filter = st.multiselect("Change type", ["Added", "Removed"], default=["Added", "Removed"])

    filtered = frame[frame["List"].isin(list_filter) & frame["Change"].isin(change_filter)]
    if selected_date != "All days":
        filtered = filtered[filtered["Date"] == selected_date]

    render_account_table(filtered.to_dict("records"))


def comparison_to_rows(comparison: SnapshotComparison, list_label: str) -> list[dict]:
    rows: list[dict] = []
    for account in comparison.added:
        rows.append(
            {
                "Change": "Added",
                "List": list_label,
                "User ID": account["user_id"],
                "Username": account["username"],
                "Profile": account["profile_url"],
            }
        )
    for account in comparison.removed:
        rows.append(
            {
                "Change": "Removed",
                "List": list_label,
                "User ID": account["user_id"],
                "Username": account["username"],
                "Profile": account["profile_url"],
            }
        )
    return rows


def render_comparison_block(comparison: SnapshotComparison | None, title: str) -> None:
    if comparison is None:
        st.info(f"No yesterday snapshot available for {title.lower()} comparison yet.")
        return

    st.markdown(f"**{title}** · {format_display_date(comparison.previous_date)} → {format_display_date(comparison.current_date)}")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Previous total", f"{comparison.previous_total:,}")
    col2.metric("Today total", f"{comparison.current_total:,}")
    col3.metric("Added", len(comparison.added))
    col4.metric("Net change", f"{comparison.net_change:+d}")

    rows = comparison_to_rows(comparison, title)
    if rows:
        render_account_table(rows)
    else:
        st.caption("No changes since yesterday.")


def render_daily_run_tab(
    target: str,
    login_user: str,
    password: str,
    history_dir: Path,
    output_dir: Path,
    session_dir: Path,
) -> None:
    st.subheader("Daily workflow")
    username = normalize_target(target)
    if not username:
        st.error("Enter a public username in the sidebar first.")
        return

    profile_link = f"https://www.instagram.com/{username}/"
    st.markdown(f"Target profile: [{profile_link}]({profile_link})")

    st.markdown(
        """
        This run will:
        1. Open the target Instagram profile
        2. Collect the complete **followers** list
        3. Collect the complete **following** list
        4. Save **today's snapshot**
        5. Compare with **yesterday's snapshot**
        """
    )

    session_file = session_dir / f"session-{login_user.strip()}" if login_user.strip() else None
    if not login_user.strip():
        st.warning("Add login credentials in the sidebar before running the daily workflow.")
    elif session_file and session_file.exists():
        st.success(f"Saved session found for @{login_user.strip()}.")

    if st.button("Run daily workflow", type="primary"):
        if not login_user.strip():
            st.error("Enter your Instagram login username in the sidebar.")
            return
        if not password and not (session_file and session_file.exists()):
            st.error("Enter your password, or use a saved session file.")
            return

        progress = st.progress(0, text="Step 1/5 · Opening profile...")
        status = st.empty()
        steps = st.empty()

        def on_progress(label: str, count: int) -> None:
            if label == "profile":
                status.info(f"Opening profile for @{username}...")
                progress.progress(0.1, text="Step 1/5 · Opening profile...")
                return
            if label == "status":
                status.info("Logging in and loading profile...")
                progress.progress(0.15, text="Step 1/5 · Opening profile...")
                return
            if label == "followers":
                status.info(f"Collecting followers: {count:,}...")
                progress.progress(min(0.2 + (count / max(count, 1)) * 0.35, 0.55), text="Step 2/5 · Collecting followers...")
                steps.markdown("✓ Profile opened  \n⏳ Followers  \n⏳ Following  \n⏳ Save snapshot  \n⏳ Compare with yesterday")
                return
            if label == "following":
                status.info(f"Collecting following: {count:,}...")
                progress.progress(min(0.55 + (count / max(count, 1)) * 0.25, 0.8), text="Step 3/5 · Collecting following...")
                steps.markdown("✓ Profile opened  \n✓ Followers  \n⏳ Following  \n⏳ Save snapshot  \n⏳ Compare with yesterday")
                return

        try:
            result = run_daily_workflow(
                target_username=username,
                login_username=login_user.strip(),
                password=password,
                history_dir=history_dir,
                output_dir=output_dir,
                session_dir=session_dir,
                on_progress=on_progress,
            )
        except DailyWorkflowError as exc:
            st.error(str(exc))
            return
        except instaloader.exceptions.InstaloaderException as exc:
            st.error(instagram_api_error_message(exc))
            return

        report_path = output_dir / f"{result.target_username.lower()}_daily_workflow_{result.today_date}.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(build_comparison_report(result), indent=2) + "\n", encoding="utf-8")

        progress.progress(1.0, text="Complete")
        steps.markdown(
            "✓ Profile opened  \n"
            "✓ Followers collected  \n"
            "✓ Following collected  \n"
            f"✓ Saved today's snapshot ({result.today_date})  \n"
            + (
                f"✓ Compared with yesterday ({result.yesterday_date})"
                if result.yesterday_date
                else "⚠ No yesterday snapshot yet — run again tomorrow to compare"
            )
        )
        status.success(
            f"Saved today's snapshot · {result.fetch_summary['follower_count']:,} followers · "
            f"{result.fetch_summary['following_count']:,} following"
        )
        st.session_state["selected_target"] = result.target_username
        st.session_state["last_daily_workflow"] = build_comparison_report(result)

    if "last_daily_workflow" in st.session_state:
        cached = st.session_state["last_daily_workflow"]
        if normalize_target(cached.get("target_username", "")) == username:
            st.divider()
            st.markdown("### Latest daily comparison")
            if cached.get("yesterday_date"):
                st.caption(
                    f"Compared {format_display_date(cached['today_date'])} with "
                    f"{format_display_date(cached['yesterday_date'])}"
                )
            followers_data = cached.get("followers")
            following_data = cached.get("following")
            if followers_data:
                render_comparison_block(SnapshotComparison(**followers_data), "Followers")
            else:
                render_comparison_block(None, "Followers")
            if following_data:
                render_comparison_block(SnapshotComparison(**following_data), "Following")
            else:
                render_comparison_block(None, "Following")


def render_fetch_tab(
    target: str,
    login_user: str,
    password: str,
    history_dir: Path,
    output_dir: Path,
    session_dir: Path,
) -> None:
    st.subheader("Live fetch")
    st.caption(
        "Instagram requires a logged-in session to read follower and following lists, "
        "even for public profiles."
    )
    with st.expander("What if someone blocked me?"):
        st.markdown(
            """
            - **The target account blocked your login account** → you **cannot** fetch their
              followers or following. The fetch will fail or return no data.
            - **A random follower blocked you** → you **can still** fetch the target account's
              full lists. Their block only affects interaction between you and them.
            - **Private account you don't follow** → you **cannot** fetch their lists.
            """
        )

    username = normalize_target(target)
    if not username:
        st.error("Enter a public username in the sidebar first.")
        return

    session_file = session_dir / f"session-{login_user.strip()}" if login_user.strip() else None
    if session_file and session_file.exists():
        st.success(f"Saved session found for @{login_user.strip()}. Password may not be needed.")
    else:
        st.info("Enter login credentials in the sidebar, or import snapshots from the Import tab instead.")

    fetch_followers = st.checkbox("Fetch followers", value=True)
    fetch_following = st.checkbox("Fetch following", value=True)

    if st.button("Start live fetch", type="primary"):
        if not login_user.strip():
            st.error("Enter your Instagram login username in the sidebar.")
            return
        if not password and not (session_file and session_file.exists()):
            st.error("Enter your password, or use a saved session file.")
            return

        progress = st.progress(0, text="Starting...")
        status = st.empty()

        def on_progress(label: str, count: int) -> None:
            if label == "status":
                status.info("Logging in and loading profile...")
                return
            status.info(f"Fetching {label}: {count:,} accounts...")
            progress.progress(0.5, text=f"Fetching {label}...")

        try:
            result = run_fetch(
                FetchConfig(
                    target_username=username,
                    login_username=login_user.strip(),
                    password=password,
                    output_dir=output_dir,
                    session_dir=session_dir,
                    history_dir=history_dir,
                    fetch_followers=fetch_followers,
                    fetch_following=fetch_following,
                    save_history=True,
                ),
                on_progress=on_progress,
            )
        except FetchError as exc:
            st.error(str(exc))
            return

        progress.progress(1.0, text="Complete")
        status.success(
            f"Fetched @{result.summary['target_username']} · "
            f"{result.summary['follower_count']:,} followers · "
            f"{result.summary['following_count']:,} following"
        )
        st.session_state["selected_target"] = result.summary["target_username"]
        st.rerun()


def render_import_tab(target: str, history_dir: Path) -> None:
    st.subheader("Import snapshot data")
    st.info(
        "Import snapshot JSON files here if you do not want to use live fetch. "
        "Sample data and manual imports work without login credentials."
    )

    st.markdown("**Upload a daily snapshot**")
    uploaded = st.file_uploader("Snapshot JSON file", type=["json"])

    import_target = st.text_input(
        "Account username for this snapshot",
        value=target,
        help="Used when the JSON file does not include target_username.",
    )

    if uploaded is not None and st.button("Save imported snapshot", type="primary"):
        try:
            payload = json.loads(uploaded.getvalue().decode("utf-8"))
            if not payload.get("target_username") and import_target.strip():
                payload["target_username"] = import_target.strip()
            saved_path = save_uploaded_snapshot(history_dir, payload)
            st.success(f"Saved snapshot to {saved_path.name}")
            st.session_state["selected_target"] = payload["target_username"]
            st.rerun()
        except (json.JSONDecodeError, ValueError) as exc:
            st.error(f"Could not import snapshot: {exc}")

    st.divider()
    st.markdown("**Quick start**")
    username = normalize_target(target) or "demo_account"
    col1, col2 = st.columns(2)
    with col1:
        if st.button(f"Load sample data for @{username}", width="stretch"):
            load_demo_for_target(username, history_dir)
            st.rerun()
    with col2:
        snapshots = load_snapshots(history_dir, target)
        if len(snapshots) == 1 and st.button("Create preview baseline", width="stretch"):
            from seed_preview_history import seed_comparison_snapshot

            try:
                seed_comparison_snapshot(history_dir, target)
                st.success("Preview baseline created.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


def render_snapshots_tab(target: str, history_dir: Path) -> None:
    snapshots = load_snapshots(history_dir, target)
    if not snapshots:
        st.info("No snapshots yet. Import data from the Import tab or load demo data.")
        return

    for snapshot in reversed(snapshots):
        with st.expander(
            f"{format_display_date(snapshot['date'])} · "
            f"{snapshot['follower_count']:,} followers · "
            f"{snapshot['following_count']:,} following"
        ):
            st.write(f"Fetched at: {snapshot['fetched_at']}")
            st.download_button(
                label="Download snapshot JSON",
                data=json.dumps(snapshot, indent=2),
                file_name=f"{snapshot['date']}.json",
                mime="application/json",
                key=f"download_{snapshot['date']}",
            )


def main() -> None:
    st.set_page_config(
        page_title="Instagram Tracker",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    if "theme" not in st.session_state:
        st.session_state.theme = "light"

    history_dir = DEFAULT_HISTORY_DIR
    history_dir.mkdir(parents=True, exist_ok=True)

    tracked = list_tracked_accounts(history_dir)
    default_target = os.getenv("TARGET_USERNAME", tracked[0] if tracked else "demo_account")

    login_user = ""
    password = ""

    with st.sidebar:
        st.header("Settings")
        dark_mode = st.toggle("Dark mode", value=st.session_state.theme == "dark")
        if dark_mode != (st.session_state.theme == "dark"):
            st.session_state.theme = "dark" if dark_mode else "light"
            st.rerun()

        target_options = sorted(set(tracked + ([default_target] if default_target else [])))
        if "demo_account" not in target_options:
            target_options.append("demo_account")

        selected_target = st.selectbox(
            "Target account",
            options=target_options,
            index=target_options.index(st.session_state.get("selected_target", default_target))
            if st.session_state.get("selected_target", default_target) in target_options
            else 0,
        )
        st.session_state["selected_target"] = selected_target

        custom_target = st.text_input(
            "Public username",
            value=st.session_state.get("custom_target", ""),
            placeholder="the.ai.engineer",
        )
        if custom_target.strip():
            selected_target = normalize_target(custom_target)
            st.session_state["selected_target"] = selected_target
            st.session_state["custom_target"] = custom_target.strip()

        snapshots_for_target = load_snapshots(history_dir, selected_target)
        if len(snapshots_for_target) < 2:
            if st.button(f"Unlock charts for @{normalize_target(selected_target)}"):
                load_demo_for_target(selected_target, history_dir)
                st.rerun()

        with st.expander("Login credentials (optional)", expanded=False):
            st.caption("Used for Fetch and Daily run tabs.")
            default_login = st.session_state.get("imported_login_user") or os.getenv("INSTAGRAM_USERNAME", "")
            login_user = st.text_input(
                "Instagram login username",
                value=default_login,
                help="Your Instagram account used to access follower lists.",
            )
            password = st.text_input(
                "Instagram password",
                value=os.getenv("INSTAGRAM_PASSWORD", ""),
                type="password",
                help="Used once to create a local session file. Optional if session already exists.",
            )

        with st.expander("Import browser session", expanded=False):
            st.caption(
                "Use this if Instagram shows a security checkpoint. "
                "Log in to instagram.com in your browser first, complete any verification, then import."
            )
            browser = st.selectbox("Browser", ["chrome", "firefox", "safari", "edge", "brave"])
            if st.button("Import session from browser"):
                try:
                    imported_user = import_browser_session(browser, DEFAULT_SESSION_DIR)
                    st.success(f"Imported session for @{imported_user}. You can run Daily workflow without a password.")
                    st.session_state["imported_login_user"] = imported_user
                    st.rerun()
                except SessionImportError as exc:
                    st.error(str(exc))

        st.divider()
        st.caption("History folder")
        st.code(str(history_dir), language=None)

        if st.button("Load sample data for selected account"):
            load_demo_for_target(selected_target, history_dir)
            st.success(f"Sample snapshots created for @{normalize_target(selected_target)}")
            st.rerun()

    output_dir = DEFAULT_OUTPUT_DIR
    session_dir = DEFAULT_SESSION_DIR

    inject_css(st.session_state.theme == "dark")

    st.markdown('<div class="hero-title">Instagram Account Tracker</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="hero-subtitle">Daily follower changes with user IDs and profile links.</div>',
        unsafe_allow_html=True,
    )

    daily_tab, dashboard_tab, changes_tab, fetch_tab, import_tab, snapshots_tab = st.tabs(
        ["Daily run", "Dashboard", "Daily changes", "Fetch", "Import", "Snapshots"]
    )

    with daily_tab:
        render_daily_run_tab(
            selected_target,
            login_user,
            password,
            history_dir,
            output_dir,
            session_dir,
        )

    with dashboard_tab:
        render_dashboard(selected_target, history_dir)

    with changes_tab:
        render_changes_tab(selected_target, history_dir)

    with fetch_tab:
        render_fetch_tab(
            selected_target,
            login_user,
            password,
            history_dir,
            output_dir,
            session_dir,
        )

    with import_tab:
        render_import_tab(selected_target, history_dir)

    with snapshots_tab:
        render_snapshots_tab(selected_target, history_dir)


if __name__ == "__main__":
    main()
