#!/usr/bin/env bash
# run_pipeline.sh - automated, cron-safe runner for the Movie Data Analyzer.
#
# Usage:  ./run_pipeline.sh [path/to/data.csv]   (default: data/merged_dataset.csv)
# Env:    KEEP=7        number of DB backups to keep
#         LOG_DAYS=30   delete logs older than this many days
#         PYTHON=python3
set -Eeuo pipefail

cd "$(dirname "$(readlink -f "$0")")"          # always run from project dir (cron-safe)

# CSV: argument > $MOVIE_CSV > data/merged_dataset.csv > merged_dataset*.csv
pick_csv() {
  local f
  for f in "${1:-}" "${MOVIE_CSV:-}" data/merged_dataset.csv merged_dataset.csv; do
    [[ -n "$f" && -s "$f" ]] && { readlink -f "$f"; return; }
  done
  f="$(ls -1 data/merged_dataset*.csv merged_dataset*.csv 2>/dev/null | head -n1 || true)"
  [[ -n "$f" ]] && readlink -f "$f" || readlink -f "${1:-merged_dataset.csv}"
}
CSV="$(pick_csv "${1:-}")"
PYTHON="${PYTHON:-python3}"
KEEP="${KEEP:-7}"
LOG_DAYS="${LOG_DAYS:-30}"
TS="$(date +%Y%m%d_%H%M%S)"
mkdir -p logs backups output

# 1. Prevent overlapping runs (cron fires while a previous run is still going)
exec 9>.pipeline.lock
flock -n 9 || { echo "[$(date -Is)] another run is in progress, exiting"; exit 1; }

# 2. Send everything to the console AND a timestamped log file
LOG="logs/run_${TS}.log"
exec > >(tee -a "$LOG") 2>&1
log() { echo "[$(date '+%F %T')] $*"; }

# 3. Record success/failure so monitoring can check one file
trap 'rc=$?; echo "FAILED rc=$rc at $(date -Is)" > logs/last_status; log "FAILED (exit $rc) - see $LOG"; exit $rc' ERR

log "Starting pipeline  csv=$CSV"

# 4. Validate input
[[ -s "$CSV" ]] || { log "ERROR: $CSV missing or empty"; false; }
head -n1 "$CSV" | grep -q '^name,year,movie_rated' || { log "ERROR: unexpected CSV header"; false; }
log "Input OK: $(( $(wc -l < "$CSV") - 1 )) data rows, $(du -h "$CSV" | cut -f1)"

# 5. Make sure Python deps exist; fall back to a local virtualenv if not
if ! "$PYTHON" -c 'import pandas, matplotlib' 2>/dev/null; then
  log "Installing dependencies into .venv"
  "$PYTHON" -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
  PYTHON=.venv/bin/python
fi

# 6. Back up the previous database, then prune old backups
if [[ -f output/movies.db ]]; then
  cp output/movies.db "backups/movies_${TS}.db"
  log "Backed up previous DB -> backups/movies_${TS}.db"
fi
{ ls -1t backups/movies_*.db 2>/dev/null || true; } | tail -n +$((KEEP + 1)) | xargs -r rm --   # '|| true': no backups yet on first run
find logs -name 'run_*.log' -mtime +"$LOG_DAYS" -delete

# 7. Run the Python + SQL pipeline
"$PYTHON" movie_analyzer.py "$CSV"

# 8. Post-run sanity check with the sqlite3 CLI
if command -v sqlite3 >/dev/null; then
  n=$(sqlite3 output/movies.db 'SELECT COUNT(*) FROM movies;')
  [[ "$n" -gt 0 ]] || { log "ERROR: movies table is empty"; false; }
  log "Verified: output/movies.db contains $n movies"
fi

echo "OK $(date -Is)" > logs/last_status
log "Done. Log: $LOG"
