#!/usr/bin/env bash
# explore.sh - inspect the dataset and database using plain Linux tools.
# Usage: ./explore.sh [file.csv]   (default: data/merged_dataset.csv)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
CSV="${1:-${MOVIE_CSV:-}}"
if [[ -z "$CSV" ]]; then
  for f in data/merged_dataset.csv merged_dataset.csv; do [[ -s $f ]] && { CSV=$f; break; }; done
  [[ -z "$CSV" ]] && CSV="$(ls -1 data/merged_dataset*.csv merged_dataset*.csv 2>/dev/null | head -n1 || true)"
fi
[[ -s "$CSV" ]] || { echo "No CSV found. Usage: ./explore.sh [file.csv]"; exit 1; }
DB=output/movies.db
hr() { printf '\n=== %s ===\n' "$*"; }

hr "File basics: size, line count, header"
ls -lh "$CSV" | awk '{print $5, $9}'
wc -l "$CSV"
head -n1 "$CSV" | tr -d "\r"     # tr strips Windows CRLF line endings

hr "First 3 movies (cut: name,year,rating  -> fields counted from the right,"
echo "    because movie names may contain commas)"
head -n4 "$CSV" | tail -n3 | awk -F, '{print $1 " | " $2 " | rating=" $(NF-2)}'

hr "MPAA rating counts (awk + sort + uniq -c)"
tail -n +2 "$CSV" | awk -F, '{print $(NF-6)}' | sort | uniq -c | sort -rn | head -6

hr "Movies per decade"
tail -n +2 "$CSV" | awk -F, '{print int($(NF-7)/10)*10 "s"}' | sort | uniq -c

hr "Distinct (name,year) keys that appear more than once in the RAW file (sort | uniq -d)"
tail -n +2 "$CSV" | awk -F, '{print $1 "," $(NF-7)}' | sort | uniq -d | wc -l

hr "Average rating (awk)"
tail -n +2 "$CSV" | awk -F, '{s+=$(NF-2); n++} END {printf "%.2f over %d rows\n", s/n, n}'

hr "grep + awk: Sci-Fi movies rated >= 8.5"
tail -n +2 "$CSV" | grep 'Sci-Fi' | awk -F, '$(NF-2) >= 8.5 {print $1 " (" $(NF-7) ") " $(NF-2)}' | sort -u | head -8

hr "Most-used genres straight from the CSV (tr + sort + uniq)"
tail -n +2 "$CSV" | awk -F, '{print $(NF-4)}' | tr ';' '\n' | sed 's/^ *//' | grep -v '^$' \
  | sort | uniq -c | sort -rn | head -5

if [[ -f "$DB" ]] && command -v sqlite3 >/dev/null; then
  hr "SQLite CLI: tables"
  sqlite3 "$DB" '.tables'
  hr "SQLite CLI: schema of movies"
  sqlite3 "$DB" '.schema movies' | head -20
  hr "SQLite CLI: top 5 genres (column mode)"
  sqlite3 -header -column "$DB" "
    SELECT g.genre, COUNT(*) AS movies, ROUND(AVG(m.rating),2) AS avg_rating
    FROM movie_genres mg JOIN genres g USING(genre_id) JOIN movies m USING(movie_id)
    GROUP BY g.genre ORDER BY movies DESC LIMIT 5;"
  hr "SQLite CLI: export a query to CSV (stdout)"
  sqlite3 -header -csv "$DB" "SELECT name,year,rating FROM movies ORDER BY rating DESC LIMIT 3;"
fi

hr "Project artifacts"
ls -lh output/ output/charts/ 2>/dev/null
[[ -f logs/last_status ]] && { hr "Last pipeline status"; cat logs/last_status; }
