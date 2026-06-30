#!/usr/bin/env python3
"""Build daily follower/following change charts from saved history snapshots."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import plotly.graph_objects as go
from dotenv import load_dotenv
from plotly.subplots import make_subplots

from history_store import accounts_by_id, load_snapshots, profile_url


@dataclass
class DailyChange:
    date: str
    added: list[dict[str, Any]]
    removed: list[dict[str, Any]]
    total_count: int
    previous_total: int
    net_change: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate daily Instagram follower/following change charts."
    )
    parser.add_argument(
        "--target",
        help="Instagram username (defaults to TARGET_USERNAME in .env)",
    )
    parser.add_argument(
        "--history-dir",
        default="history",
        help="Directory containing daily snapshots (default: history)",
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        help="Directory for generated report files (default: output)",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the HTML report in your browser",
    )
    return parser.parse_args()


def compute_daily_changes(
    snapshots: list[dict[str, Any]],
    list_key: str,
) -> list[DailyChange]:
    if len(snapshots) < 2:
        return []

    changes: list[DailyChange] = []
    for previous, current in zip(snapshots, snapshots[1:]):
        previous_map = accounts_by_id(previous.get(list_key, []))
        current_map = accounts_by_id(current.get(list_key, []))

        added_ids = set(current_map) - set(previous_map)
        removed_ids = set(previous_map) - set(current_map)

        added = sorted(
            (current_map[user_id] for user_id in added_ids),
            key=lambda item: item["username"],
        )
        removed = sorted(
            (previous_map[user_id] for user_id in removed_ids),
            key=lambda item: item["username"],
        )

        total_count = len(current_map)
        previous_total = len(previous_map)
        changes.append(
            DailyChange(
                date=current["date"],
                added=added,
                removed=removed,
                total_count=total_count,
                previous_total=previous_total,
                net_change=total_count - previous_total,
            )
        )
    return changes


def build_bar_chart(changes: list[DailyChange], title: str) -> go.Figure:
    dates = [change.date for change in changes]
    added_counts = [len(change.added) for change in changes]
    removed_counts = [len(change.removed) for change in changes]

    figure = go.Figure()
    figure.add_bar(name="Added", x=dates, y=added_counts, marker_color="#16a34a")
    figure.add_bar(name="Removed", x=dates, y=[-count for count in removed_counts], marker_color="#dc2626")
    figure.update_layout(
        title=title,
        barmode="relative",
        xaxis_title="Date",
        yaxis_title="Accounts",
        legend_title="Change",
        template="plotly_white",
    )
    return figure


def build_net_change_chart(changes: list[DailyChange], title: str) -> go.Figure:
    dates = [change.date for change in changes]
    net_values = [change.net_change for change in changes]
    colors = ["#16a34a" if value >= 0 else "#dc2626" for value in net_values]

    figure = go.Figure(
        data=[
            go.Bar(
                x=dates,
                y=net_values,
                marker_color=colors,
                text=[f"{value:+d}" for value in net_values],
                textposition="outside",
                name="Net change",
            )
        ]
    )
    figure.update_layout(
        title=title,
        xaxis_title="Date",
        yaxis_title="Net followers",
        template="plotly_white",
    )
    return figure


def build_total_chart(snapshots: list[dict[str, Any]], count_key: str, title: str) -> go.Figure:
    dates = [snapshot["date"] for snapshot in snapshots]
    totals = [snapshot[count_key] for snapshot in snapshots]

    figure = go.Figure(
        data=[
            go.Scatter(
                x=dates,
                y=totals,
                mode="lines+markers",
                line={"color": "#2563eb", "width": 3},
                marker={"size": 8},
                name="Total",
            )
        ]
    )
    figure.update_layout(
        title=title,
        xaxis_title="Date",
        yaxis_title="Count",
        template="plotly_white",
    )
    return figure


def build_combined_dashboard(
    target_username: str,
    snapshots: list[dict[str, Any]],
    follower_changes: list[DailyChange],
    following_changes: list[DailyChange],
) -> go.Figure:
    figure = make_subplots(
        rows=2,
        cols=2,
        subplot_titles=(
            "Daily followers added vs removed",
            "Daily net follower change",
            "Daily following added vs removed",
            "Total followers over time",
        ),
        vertical_spacing=0.14,
        horizontal_spacing=0.08,
    )

    if follower_changes:
        dates = [change.date for change in follower_changes]
        figure.add_trace(
            go.Bar(name="Followers added", x=dates, y=[len(c.added) for c in follower_changes], marker_color="#16a34a"),
            row=1,
            col=1,
        )
        figure.add_trace(
            go.Bar(
                name="Followers removed",
                x=dates,
                y=[-len(c.removed) for c in follower_changes],
                marker_color="#dc2626",
            ),
            row=1,
            col=1,
        )
        figure.add_trace(
            go.Bar(
                name="Net follower change",
                x=dates,
                y=[c.net_change for c in follower_changes],
                marker_color=["#16a34a" if c.net_change >= 0 else "#dc2626" for c in follower_changes],
                showlegend=False,
            ),
            row=1,
            col=2,
        )

    if following_changes:
        dates = [change.date for change in following_changes]
        figure.add_trace(
            go.Bar(name="Following added", x=dates, y=[len(c.added) for c in following_changes], marker_color="#0891b2"),
            row=2,
            col=1,
        )
        figure.add_trace(
            go.Bar(
                name="Following removed",
                x=dates,
                y=[-len(c.removed) for c in following_changes],
                marker_color="#f97316",
            ),
            row=2,
            col=1,
        )

    if snapshots:
        figure.add_trace(
            go.Scatter(
                x=[snapshot["date"] for snapshot in snapshots],
                y=[snapshot["follower_count"] for snapshot in snapshots],
                mode="lines+markers",
                line={"color": "#2563eb", "width": 3},
                name="Total followers",
                showlegend=False,
            ),
            row=2,
            col=2,
        )

    figure.update_layout(
        title=f"@{target_username} daily Instagram changes",
        barmode="relative",
        height=900,
        template="plotly_white",
    )
    return figure


def render_change_table(changes: list[DailyChange], label: str) -> str:
    if not changes:
        return f"<h2>{label}</h2><p>Need at least two daily snapshots to compute changes.</p>"

    sections: list[str] = [f"<h2>{label}</h2>"]
    for change in changes:
        sections.append(
            f"<h3>{change.date} · added {len(change.added)} · removed {len(change.removed)} · net {change.net_change:+d}</h3>"
        )

        sections.append("<h4>Added</h4>")
        if change.added:
            sections.append("<table><thead><tr><th>User ID</th><th>Username</th><th>Profile link</th></tr></thead><tbody>")
            for account in change.added:
                sections.append(
                    "<tr>"
                    f"<td>{account['user_id']}</td>"
                    f"<td>@{account['username']}</td>"
                    f"<td><a href=\"{account['profile_url']}\" target=\"_blank\">{account['profile_url']}</a></td>"
                    "</tr>"
                )
            sections.append("</tbody></table>")
        else:
            sections.append("<p>None</p>")

        sections.append("<h4>Removed</h4>")
        if change.removed:
            sections.append("<table><thead><tr><th>User ID</th><th>Username</th><th>Profile link</th></tr></thead><tbody>")
            for account in change.removed:
                sections.append(
                    "<tr>"
                    f"<td>{account['user_id']}</td>"
                    f"<td>@{account['username']}</td>"
                    f"<td><a href=\"{account['profile_url']}\" target=\"_blank\">{account['profile_url']}</a></td>"
                    "</tr>"
                )
            sections.append("</tbody></table>")
        else:
            sections.append("<p>None</p>")

    return "\n".join(sections)


def write_daily_changes_csv(path: Path, follower_changes: list[DailyChange], following_changes: list[DailyChange]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "date",
                "list_type",
                "change_type",
                "user_id",
                "username",
                "profile_url",
            ],
        )
        writer.writeheader()

        for change in follower_changes:
            for account in change.added:
                writer.writerow(
                    {
                        "date": change.date,
                        "list_type": "followers",
                        "change_type": "added",
                        "user_id": account["user_id"],
                        "username": account["username"],
                        "profile_url": account["profile_url"],
                    }
                )
            for account in change.removed:
                writer.writerow(
                    {
                        "date": change.date,
                        "list_type": "followers",
                        "change_type": "removed",
                        "user_id": account["user_id"],
                        "username": account["username"],
                        "profile_url": account["profile_url"],
                    }
                )

        for change in following_changes:
            for account in change.added:
                writer.writerow(
                    {
                        "date": change.date,
                        "list_type": "following",
                        "change_type": "added",
                        "user_id": account["user_id"],
                        "username": account["username"],
                        "profile_url": account["profile_url"],
                    }
                )
            for account in change.removed:
                writer.writerow(
                    {
                        "date": change.date,
                        "list_type": "following",
                        "change_type": "removed",
                        "user_id": account["user_id"],
                        "username": account["username"],
                        "profile_url": account["profile_url"],
                    }
                )


def build_html_report(
    target_username: str,
    dashboard: go.Figure,
    follower_changes: list[DailyChange],
    following_changes: list[DailyChange],
) -> str:
    chart_html = dashboard.to_html(full_html=False, include_plotlyjs="cdn")
    follower_table = render_change_table(follower_changes, "Follower changes by day")
    following_table = render_change_table(following_changes, "Following changes by day")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>@{target_username} daily Instagram report</title>
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      margin: 0;
      background: #f8fafc;
      color: #0f172a;
    }}
    main {{
      max-width: 1200px;
      margin: 0 auto;
      padding: 24px;
    }}
    h1 {{
      margin-bottom: 8px;
    }}
    .subtitle {{
      color: #475569;
      margin-bottom: 24px;
    }}
    .card {{
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 12px;
      padding: 16px;
      margin-bottom: 24px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin-bottom: 16px;
    }}
    th, td {{
      border: 1px solid #e2e8f0;
      padding: 8px 10px;
      text-align: left;
      font-size: 14px;
    }}
    th {{
      background: #f1f5f9;
    }}
    a {{
      color: #2563eb;
    }}
  </style>
</head>
<body>
  <main>
    <h1>@{target_username} daily Instagram report</h1>
    <p class="subtitle">Daily added/removed accounts with Instagram user ID and profile links.</p>
    <div class="card">{chart_html}</div>
    <div class="card">{follower_table}</div>
    <div class="card">{following_table}</div>
  </main>
</body>
</html>
"""


def main() -> int:
    load_dotenv()
    args = parse_args()

    target_username = args.target or os.getenv("TARGET_USERNAME")
    if not target_username:
        print("Target username required. Use --target or set TARGET_USERNAME in .env.", file=sys.stderr)
        return 1

    history_base = Path(args.history_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    snapshots = load_snapshots(history_base, target_username)
    if len(snapshots) < 2:
        print(
            f"Need at least 2 daily snapshots in {history_base / target_username.lower()}. "
            "Run fetch_followers.py on consecutive days first.",
            file=sys.stderr,
        )
        return 1

    follower_changes = compute_daily_changes(snapshots, "followers")
    following_changes = compute_daily_changes(snapshots, "following")

    dashboard = build_combined_dashboard(
        target_username,
        snapshots,
        follower_changes,
        following_changes,
    )

    report_path = output_dir / f"{target_username.lower()}_daily_report.html"
    csv_path = output_dir / f"{target_username.lower()}_daily_changes.csv"

    report_path.write_text(
        build_html_report(target_username, dashboard, follower_changes, following_changes),
        encoding="utf-8",
    )
    write_daily_changes_csv(csv_path, follower_changes, following_changes)

    summary = {
        "target_username": target_username,
        "snapshot_days": [snapshot["date"] for snapshot in snapshots],
        "follower_days_with_changes": len(follower_changes),
        "following_days_with_changes": len(following_changes),
        "report_path": str(report_path.resolve()),
        "csv_path": str(csv_path.resolve()),
    }
    summary_path = output_dir / f"{target_username.lower()}_daily_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {report_path}")
    print(f"Wrote {csv_path}")
    print(f"Wrote {summary_path}")

    if args.open:
        webbrowser.open(report_path.resolve().as_uri())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
