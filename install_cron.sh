#!/usr/bin/env bash
# install_cron.sh - schedule (or unschedule) the pipeline via cron. Idempotent.
#
#   ./install_cron.sh                       # daily at 02:00
#   ./install_cron.sh --schedule "*/30 * * * *"
#   ./install_cron.sh --dry-run             # show the line, change nothing
#   ./install_cron.sh --remove
set -euo pipefail
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
SCHEDULE="0 2 * * *"
MODE=install
TAG="# movie-analyzer"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --schedule) SCHEDULE="$2"; shift 2 ;;
    --dry-run)  MODE=dry;      shift ;;
    --remove)   MODE=remove;   shift ;;
    -h|--help)  sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

LINE="$SCHEDULE $DIR/run_pipeline.sh >> $DIR/logs/cron.log 2>&1 $TAG"
current="$(crontab -l 2>/dev/null || true)"
others="$(printf '%s\n' "$current" | grep -v -F "$TAG" || true)"   # everything except our entry

case "$MODE" in
  dry)    echo "Would install:"; echo "$LINE" ;;
  remove) printf '%s\n' "$others" | crontab -; echo "Removed movie-analyzer cron entry." ;;
  install)
    mkdir -p "$DIR/logs"
    { printf '%s\n' "$others"; echo "$LINE"; } | sed '/^$/d' | crontab -
    echo "Installed:"; echo "$LINE" ;;
esac
