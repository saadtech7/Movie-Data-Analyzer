"""
Movie Data Analyzer  (Python + SQL mini project)

Pipeline
  1. Load the CSV with pandas
  2. Clean it (dedupe, parse runtime/date, split genres, fix 'Null' ratings)
  3. Analyze it in pandas (top genres, ratings, decades) and save charts
  4. Store it in SQLite (normalized: movies / genres / movie_genres)
  5. Run the SQL queries in queries.sql and print the results

Run:  python movie_analyzer.py [path/to/data.csv]   (default: data/merged_dataset.csv)
Outputs go to output/ (movies.db, cleaned_movies.csv, charts/). Dashboard: streamlit run dashboard.py
"""
import os
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"        # input CSV lives here
OUT_DIR = HERE / "output"       # database, cleaned CSV and charts are written here


def find_csv() -> Path:
    """CSV to load: argv[1] > $MOVIE_CSV > data/merged_dataset*.csv > merged_dataset*.csv next to this script."""
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    if os.environ.get("MOVIE_CSV"):
        return Path(os.environ["MOVIE_CSV"])
    for folder in (DATA_DIR, HERE):
        exact = folder / "merged_dataset.csv"
        if exact.is_file():
            return exact
        matches = sorted(folder.glob("merged_dataset*.csv"))
        if matches:
            return matches[0]
    sys.exit("ERROR: no input CSV found. Put merged_dataset.csv in the data/ folder "
             "or run: python movie_analyzer.py path/to/file.csv")


DB_PATH = OUT_DIR / "movies.db"
CLEAN_CSV = OUT_DIR / "cleaned_movies.csv"
SQL_PATH = HERE / "queries.sql"
CHART_DIR = OUT_DIR / "charts"

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 30)



# --------------------------------------------------------------------------
# SAFE FILE WRITING  (Windows locks files that are open in Excel / a viewer)
# --------------------------------------------------------------------------
def _fallback_name(path: Path) -> Path:
    return path.with_name(f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}{path.suffix}")


def save_csv(df: pd.DataFrame, path: Path) -> Path:
    """Write a CSV; if the target is locked, save a timestamped copy instead of crashing."""
    try:
        df.to_csv(path, index=False)
        return path
    except PermissionError:
        alt = _fallback_name(path)
        df.to_csv(alt, index=False)
        print(f"WARNING: {path.name} is locked (open in Excel/VS Code?). "
              f"Saved to {alt.name} instead. Close the file to overwrite it next run.")
        return alt


def save_chart(fig, path: Path) -> None:
    """Save a chart PNG; fall back to a timestamped name if the image is open in a viewer."""
    try:
        fig.savefig(path, dpi=150)
    except PermissionError:
        alt = _fallback_name(path)
        fig.savefig(alt, dpi=150)
        print(f"WARNING: {path.name} is locked. Saved to {alt.name} instead.")
    finally:
        plt.close(fig)

# --------------------------------------------------------------------------
# 1 + 2. LOAD & CLEAN
# --------------------------------------------------------------------------
def parse_runtime(text: str):
    """'2h 28min' -> 148 ; '95min' -> 95 ; '3h' -> 180"""
    h = re.search(r"(\d+)\s*h", text)
    m = re.search(r"(\d+)\s*min", text)
    if not (h or m):
        return None
    return (int(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)


def parse_release(text: str):
    """'16 July 2010 (USA)' -> (Timestamp('2010-07-16'), 'USA').
    Partial dates such as 'September 1954 (USA)' give (NaT, 'USA') rather than a made-up day."""
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", text)
    date_part, country = (m.group(1), m.group(2)) if m else (text, None)
    if not re.match(r"^\d{1,2}\s", date_part):      # month/year only -> no exact day known
        return pd.NaT, country
    return pd.to_datetime(date_part, errors="coerce"), country


def load_and_clean(path: Path) -> pd.DataFrame:
    print(f"Loading {path}")
    df = pd.read_csv(path)
    report = {"raw_rows": len(df)}

    # tidy text columns
    for col in ["name", "movie_rated", "run_length", "genres", "release_date"]:
        df[col] = df[col].astype(str).str.strip()

    # the string 'Null' is really a missing value
    df["movie_rated"] = df["movie_rated"].replace({"Null": "Unknown", "nan": "Unknown"})

    # numeric features
    df["runtime_min"] = df["run_length"].map(parse_runtime)
    parsed = df["release_date"].map(parse_release)
    df["release_dt"] = parsed.map(lambda t: t[0])
    df["release_country"] = parsed.map(lambda t: t[1])
    df["decade"] = (df["year"] // 10) * 10

    # genres: 'Action; Adventure; Sci-Fi; ' -> ['Action', 'Adventure', 'Sci-Fi']
    df["genre_list"] = df["genres"].map(
        lambda s: [g.strip() for g in s.split(";") if g.strip()]
    )
    df["n_genres"] = df["genre_list"].map(len)

    # De-duplicate on (name, year). The merged file contains the same movie
    # scraped twice with slightly different rater counts / genre lists, so keep
    # the most complete record: most genres first, then most raters.
    df = df.sort_values(["n_genres", "num_raters"], ascending=False)
    df = df.drop_duplicates(subset=["name", "year"], keep="first")
    report["after_dedupe"] = len(df)

    # sanity filters
    df = df[df["rating"].between(1, 10) & (df["num_raters"] > 0)]
    df = df.sort_values("num_raters", ascending=False).reset_index(drop=True)
    df.insert(0, "movie_id", df.index + 1)
    report["clean_rows"] = len(df)

    print("=== CLEANING REPORT ===")
    print(f"raw rows            : {report['raw_rows']}")
    print(f"duplicates removed  : {report['raw_rows'] - report['after_dedupe']}")
    print(f"clean rows          : {report['clean_rows']}")
    print(f"unparsed runtimes   : {df['runtime_min'].isna().sum()}")
    print(f"month-only dates    : {df['release_dt'].isna().sum()}  (stored as NULL)\n")
    return df


def add_weighted_rating(df: pd.DataFrame, quantile: float = 0.75) -> pd.DataFrame:
    """Add an IMDb-style weighted (Bayesian) rating, in place.

    A rating backed by few votes is pulled toward the overall mean, so a 9.0 from 500 votes
    does not outrank an 8.8 from 2 million votes.
        weighted = v/(v+m) * rating + m/(v+m) * mean_rating
    where v = the movie's votes and m = the vote count at the given quantile.
    """
    C = df["rating"].mean()
    m = df["num_raters"].quantile(quantile)
    df["weighted_rating"] = (
        df["num_raters"] / (df["num_raters"] + m) * df["rating"]
        + m / (df["num_raters"] + m) * C
    ).round(3)
    return df


# --------------------------------------------------------------------------
# 3. PANDAS ANALYSIS
# --------------------------------------------------------------------------
def analyze(df: pd.DataFrame) -> None:
    CHART_DIR.mkdir(parents=True, exist_ok=True)

    # one row per (movie, genre)
    g = df.explode("genre_list").rename(columns={"genre_list": "genre"})

    genre_stats = (
        g.groupby("genre")
        .agg(movies=("movie_id", "count"), avg_rating=("rating", "mean"),
             total_raters=("num_raters", "sum"))
        .round({"avg_rating": 2})
        .sort_values("movies", ascending=False)
    )
    print("=== TOP 10 GENRES BY NUMBER OF MOVIES ===")
    print(genre_stats.head(10), "\n")

    print("=== TOP 10 GENRES BY AVG RATING (min 15 movies) ===")
    print(genre_stats[genre_stats.movies >= 15]
          .sort_values("avg_rating", ascending=False).head(10), "\n")

    add_weighted_rating(df)

    print("=== TOP 10 MOVIES BY WEIGHTED RATING ===")
    print(df.nlargest(10, "weighted_rating")[
        ["name", "year", "rating", "num_raters", "weighted_rating"]], "\n")

    print("=== RATING BY MPAA CLASSIFICATION ===")
    print(df.groupby("movie_rated")
            .agg(movies=("movie_id", "count"), avg_rating=("rating", "mean"))
            .round(2).sort_values("movies", ascending=False).head(6), "\n")

    print("=== AVERAGE RATING & RUNTIME BY DECADE ===")
    print(df.groupby("decade")
            .agg(movies=("movie_id", "count"), avg_rating=("rating", "mean"),
                 avg_runtime=("runtime_min", "mean")).round(2), "\n")

    print("=== CORRELATIONS ===")
    print(df[["rating", "num_raters", "num_reviews", "runtime_min"]].corr().round(2), "\n")

    # ---- charts -----------------------------------------------------------
    top = genre_stats.head(10).iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.barh(top.index, top.movies, color="#4C72B0")
    ax.set(title="Top 10 genres by number of movies", xlabel="Movies")
    fig.tight_layout(); save_chart(fig, CHART_DIR / "top_genres.png")

    rated = genre_stats[genre_stats.movies >= 15].sort_values("avg_rating").tail(12)
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.barh(rated.index, rated.avg_rating, color="#55A868")
    ax.set(title="Average rating by genre (genres with 15+ movies)",
           xlabel="Average rating", xlim=(rated.avg_rating.min() - 0.3, rated.avg_rating.max() + 0.2))
    fig.tight_layout(); save_chart(fig, CHART_DIR / "genre_ratings.png")

    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.hist(df["rating"], bins=25, color="#C44E52", edgecolor="white")
    ax.set(title="Distribution of ratings", xlabel="Rating", ylabel="Movies")
    fig.tight_layout(); save_chart(fig, CHART_DIR / "rating_distribution.png")

    # Only decades with 10+ movies: 1910s (1 film) and 2020s (2 films) would distort the trend.
    dec = df.groupby("decade")["rating"].agg(["mean", "count"])
    dec = dec[dec["count"] >= 10]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.plot(dec.index, dec["mean"], marker="o", color="#8172B2")
    for x, row in dec.iterrows():
        ax.annotate(f"n={int(row['count'])}", (x, row["mean"]), textcoords="offset points",
                    xytext=(0, 8), ha="center", fontsize=7, color="#555555")
    ax.set(title="Average rating by decade (decades with 10+ movies)",
           xlabel="Decade", ylabel="Avg rating")
    ax.margins(y=0.15)                                  # room for the n= labels
    fig.tight_layout(); save_chart(fig, CHART_DIR / "rating_by_decade.png")
    print(f"Charts saved to {CHART_DIR}/\n")


# --------------------------------------------------------------------------
# 4. SQLITE STORAGE
# --------------------------------------------------------------------------
SCHEMA = """
DROP TABLE IF EXISTS movie_genres;
DROP TABLE IF EXISTS genres;
DROP TABLE IF EXISTS movies;

CREATE TABLE movies (
    movie_id        INTEGER PRIMARY KEY,
    name            TEXT    NOT NULL,
    year            INTEGER NOT NULL,
    decade          INTEGER NOT NULL,
    mpaa_rating     TEXT,
    runtime_min     INTEGER,
    release_date    TEXT,            -- ISO yyyy-mm-dd (NULL when only month/year is known)
    release_country TEXT,
    rating          REAL    NOT NULL CHECK (rating BETWEEN 1 AND 10),
    num_raters      INTEGER NOT NULL,
    num_reviews     INTEGER NOT NULL,
    weighted_rating REAL,
    UNIQUE (name, year)
);

CREATE TABLE genres (
    genre_id INTEGER PRIMARY KEY AUTOINCREMENT,
    genre    TEXT NOT NULL UNIQUE
);

CREATE TABLE movie_genres (
    movie_id INTEGER NOT NULL REFERENCES movies(movie_id),
    genre_id INTEGER NOT NULL REFERENCES genres(genre_id),
    PRIMARY KEY (movie_id, genre_id)
);

CREATE INDEX idx_movies_year   ON movies(year);
CREATE INDEX idx_movies_rating ON movies(rating);
CREATE INDEX idx_mg_genre      ON movie_genres(genre_id);
"""


def store_in_sqlite(df: pd.DataFrame) -> None:
    movies = pd.DataFrame({
        "movie_id": df["movie_id"],
        "name": df["name"],
        "year": df["year"],
        "decade": df["decade"],
        "mpaa_rating": df["movie_rated"],
        "runtime_min": df["runtime_min"].astype("Int64"),
        "release_date": df["release_dt"].dt.strftime("%Y-%m-%d"),
        "release_country": df["release_country"],
        "rating": df["rating"],
        "num_raters": df["num_raters"],
        "num_reviews": df["num_reviews"],
        "weighted_rating": df["weighted_rating"],
    })

    genre_names = sorted({g for lst in df["genre_list"] for g in lst})
    genres = pd.DataFrame({"genre_id": range(1, len(genre_names) + 1), "genre": genre_names})
    gid = dict(zip(genres.genre, genres.genre_id))
    movie_genres = pd.DataFrame(
        [(mid, gid[g]) for mid, lst in zip(df.movie_id, df.genre_list) for g in lst],
        columns=["movie_id", "genre_id"],
    )

    try:
        con = sqlite3.connect(DB_PATH)
        con.executescript(SCHEMA)
    except (sqlite3.OperationalError, PermissionError) as exc:
        sys.exit(f"ERROR: cannot write {DB_PATH.name} ({exc}). "
                 "Close it in DB Browser / other tools and run again.")
    with con:
        movies.to_sql("movies", con, if_exists="append", index=False)
        genres.to_sql("genres", con, if_exists="append", index=False)
        movie_genres.to_sql("movie_genres", con, if_exists="append", index=False)
    con.close()                      # release the file handle (matters on Windows)
    print(f"=== SQLITE ===\nSaved {DB_PATH.name}: {len(movies)} movies, "
          f"{len(genres)} genres, {len(movie_genres)} movie-genre links\n")


# --------------------------------------------------------------------------
# 5. RUN SQL QUERIES FROM queries.sql
# --------------------------------------------------------------------------
def read_named_queries(path: Path = None) -> dict:
    """Parse queries.sql into {name: sql}. Each query starts with a '-- name:' comment line."""
    text = (path or SQL_PATH).read_text()
    blocks = re.split(r"^-- name:\s*(.+)$", text, flags=re.M)[1:]
    return {title.strip(): sql.strip().rstrip(";") for title, sql in zip(blocks[0::2], blocks[1::2])}


def run_queries() -> None:
    con = sqlite3.connect(DB_PATH)
    try:
        for title, sql in read_named_queries().items():
            print(f"--- SQL: {title} ---")
            print(pd.read_sql_query(sql, con).to_string(index=False), "\n")
    finally:
        con.close()


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    data = load_and_clean(find_csv())
    analyze(data)
    save_csv(data.drop(columns=["genre_list"]), CLEAN_CSV)
    store_in_sqlite(data)
    run_queries()
