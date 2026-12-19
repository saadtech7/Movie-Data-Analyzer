# Movie Data Analyzer (Python + SQL)

## Run it
```bash
pip install pandas matplotlib
python movie_analyzer.py            # auto-detects merged_dataset.csv / merged_dataset_1.csv
python movie_analyzer.py my.csv     # or pass any CSV with the same columns
sqlite3 movies.db < queries.sql     # or run the SQL by hand
```

## Files
| File | Purpose |
|---|---|
| `movie_analyzer.py` | Load -> clean -> analyze -> store in SQLite -> run SQL |
| `queries.sql` | 8 queries (joins, GROUP BY/HAVING, subquery, window function) |
| `movies.db` | SQLite database (`movies`, `genres`, `movie_genres`) |
| `cleaned_movies.csv` | Cleaned dataset |
| `charts/` | 4 PNG charts |

## Cleaning steps
1. Trimmed text, turned the string `"Null"` MPAA rating into `Unknown`
2. Removed **437 duplicate (name, year) rows** (1500 -> 1063), keeping the most complete record
3. `run_length` "2h 28min" -> `runtime_min` 148
4. `release_date` "16 July 2010 (USA)" -> ISO date + `release_country` (month-only dates become NULL, not a fake day)
5. `genres` "Action; Adventure; Sci-Fi;" -> list, then normalized into a many-to-many table
6. Added `decade` and an IMDb-style `weighted_rating`

## Schema
```
movies(movie_id PK, name, year, decade, mpaa_rating, runtime_min, release_date,
       release_country, rating, num_raters, num_reviews, weighted_rating)
genres(genre_id PK, genre)
movie_genres(movie_id FK, genre_id FK)      -- one row per movie/genre pair
```

## Notes
- The decade chart only shows decades with 10+ movies (the 1910s and 2020s have 1-2 films and would distort the trend).
- Keep the file names exactly as listed above (no `_1` suffixes): the scripts look for `queries.sql` and `movie_analyzer.py` by name.
- Shell scripts need LF line endings; `.gitattributes` enforces this. If you see `$'\r': command not found`, run `sed -i 's/\r$//' *.sh Makefile`.

## Ideas to extend
- Swap SQLite for PostgreSQL (`pandas.to_sql` with a SQLAlchemy engine works the same way)
- Add a director/cast table if you merge in another dataset
- Wrap the charts in a Streamlit dashboard

## Linux commands & automation
```bash
chmod +x *.sh
./run_pipeline.sh              # one-shot run: validate -> backup DB -> run -> verify -> log
./run_pipeline.sh other.csv    # run against a different CSV
./explore.sh                   # inspect data with wc/head/awk/sort/uniq/grep + sqlite3 CLI
./install_cron.sh              # schedule daily at 02:00
./install_cron.sh --schedule "*/30 * * * *"   # custom cron expression
./install_cron.sh --dry-run    # preview the crontab line
./install_cron.sh --remove     # unschedule
make run | explore | cron | cron-remove | status | clean
```
What `run_pipeline.sh` adds on top of the Python script:
- `flock` lock so overlapping runs cannot corrupt the DB
- Input validation (file exists, non-empty, expected header)
- Timestamped logs in `logs/` (old ones auto-deleted after 30 days)
- DB backup before each run in `backups/` (keeps the last 7)
- `logs/last_status` holds `OK ...` or `FAILED rc=...` for monitoring
- Non-zero exit code on failure, so cron/CI can react
- Installs dependencies into `.venv` automatically if pandas/matplotlib are missing

Handy one-liners:
```bash
tail -f logs/cron.log                       # watch scheduled runs
cat logs/last_status                        # did the last run succeed?
crontab -l | grep movie-analyzer            # confirm the schedule
sqlite3 -header -column movies.db "SELECT * FROM genres;"
```
