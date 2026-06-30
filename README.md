# Instagram Account Tracker

Fetch followers and following for a public Instagram account, save daily snapshots, and compare day-over-day changes.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# Edit .env with your values
```

## UI

```bash
.venv/bin/streamlit run app.py
```

## Daily cron (Mac/Linux)

```bash
chmod +x scripts/run_daily_cron.sh scripts/install_cron.sh
./scripts/install_cron.sh          # daily at 9:00 AM local
./scripts/install_cron.sh "0 21 * * *"  # daily at 9:00 PM local
tail -f logs/cron.log
```

Requires a valid `.env` and an Instagram session file (`session-{username}`) or password in `.env`.

## GitHub Actions (optional)

Add repository secrets:

- `TARGET_USERNAME`
- `INSTAGRAM_USERNAME`
- `INSTAGRAM_PASSWORD`

The workflow `.github/workflows/daily-fetch.yml` runs daily at 09:00 UTC. Instagram may block cloud IPs; local cron is more reliable.

## Manual CLI

```bash
.venv/bin/python daily_workflow.py --target USERNAME --login-user LOGIN --password PASS
```
