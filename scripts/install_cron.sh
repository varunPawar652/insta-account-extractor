#!/usr/bin/env bash
# Install a daily cron job (default: 9:00 AM local time).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUNNER="$ROOT/scripts/run_daily_cron.sh"
SCHEDULE="${1:-0 9 * * *}"

chmod +x "$RUNNER"

if [[ ! -f "$ROOT/.env" ]]; then
  echo "Create .env from .env.example before installing cron."
  exit 1
fi

CRON_LINE="$SCHEDULE $RUNNER"
TMP="$(mktemp)"
crontab -l 2>/dev/null | grep -Fv "$RUNNER" > "$TMP" || true
echo "$CRON_LINE" >> "$TMP"
crontab "$TMP"
rm "$TMP"

echo "Installed cron job:"
echo "  $CRON_LINE"
echo "Logs: $ROOT/logs/cron.log"
