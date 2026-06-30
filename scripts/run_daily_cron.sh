#!/usr/bin/env bash
# Daily Instagram snapshot + comparison. Intended for cron / launchd.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

mkdir -p "$ROOT/logs"

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") Missing venv. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >> "$ROOT/logs/cron.log"
  exit 1
fi

if [[ -f "$ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/.env"
  set +a
fi

if [[ -z "${TARGET_USERNAME:-}" ]]; then
  echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") TARGET_USERNAME is not set in .env" >> "$ROOT/logs/cron.log"
  exit 1
fi

if [[ -z "${INSTAGRAM_USERNAME:-}" ]]; then
  echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") INSTAGRAM_USERNAME is not set in .env" >> "$ROOT/logs/cron.log"
  exit 1
fi

{
  echo "===== $(date -u +"%Y-%m-%dT%H:%M:%SZ") daily run started ====="
  "$ROOT/.venv/bin/python" "$ROOT/daily_workflow.py" \
    --target "$TARGET_USERNAME" \
    --login-user "$INSTAGRAM_USERNAME" \
    --password "${INSTAGRAM_PASSWORD:-}" \
    --history-dir "$ROOT/history" \
    --output-dir "$ROOT/output" \
    --session-dir "$ROOT" \
    --report-dir "$ROOT/output"
  echo "===== $(date -u +"%Y-%m-%dT%H:%M:%SZ") daily run finished ====="
} >> "$ROOT/logs/cron.log" 2>&1
