"""End-to-end checks on the real dataset in data/. These protect the numbers quoted in the README."""
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

import movie_analyzer as ma

CSV = Path(__file__).resolve().parent.parent / "data" / "merged_dataset.csv"


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    path = tmp_path_factory.mktemp("real") / "movies.db"
    mp = pytest.MonkeyPatch()
    mp.setattr(ma, "DB_PATH", path)
    df = ma.load_and_clean(CSV)
    ma.add_weighted_rating(df)
    ma.store_in_sqlite(df)
    c = sqlite3.connect(path)
    yield c
    c.close()
    mp.undo()


def one(con, sql):
    return con.execute(sql).fetchone()[0]


def test_row_counts_match_readme(con):
    assert len(pd.read_csv(CSV)) == 1500
    assert one(con, "SELECT COUNT(*) FROM movies") == 1063
    assert one(con, "SELECT COUNT(*) FROM genres") == 18
    assert one(con, "SELECT COUNT(*) FROM movie_genres") == 2788


def test_no_duplicates_or_orphans(con):
    assert one(con, "SELECT COUNT(*) FROM (SELECT name, year FROM movies GROUP BY 1,2 HAVING COUNT(*)>1)") == 0
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def test_every_movie_has_a_runtime_and_a_genre(con):
    assert one(con, "SELECT COUNT(*) FROM movies WHERE runtime_min IS NULL") == 0
    assert one(con, "SELECT COUNT(*) FROM movies WHERE movie_id NOT IN (SELECT movie_id FROM movie_genres)") == 0


def test_most_common_genre_is_drama(con):
    top = con.execute("SELECT g.genre, COUNT(*) c FROM movie_genres mg JOIN genres g USING(genre_id) "
                      "GROUP BY 1 ORDER BY c DESC LIMIT 1").fetchone()
    assert top == ("Drama", 517)


def test_top_weighted_movie_is_shawshank(con):
    assert one(con, "SELECT name FROM movies ORDER BY weighted_rating DESC LIMIT 1") == "The Shawshank Redemption"


def test_suspicious_movie_is_pulled_down_by_weighting(con):
    rating, weighted = con.execute("SELECT rating, weighted_rating FROM movies WHERE name='The Mountain II'").fetchone()
    assert rating == 8.9 and weighted < 8.0


def test_every_saved_query_runs_and_returns_rows(con):
    queries = ma.read_named_queries()
    assert len(queries) >= 9
    for name, sql in queries.items():
        rows = con.execute(sql).fetchall()
        assert rows, f"query returned nothing: {name}"
