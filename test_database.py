import sqlite3

import pytest

import movie_analyzer as ma


@pytest.fixture
def db(sample_csv, tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setattr(ma, "DB_PATH", path)
    df = ma.load_and_clean(sample_csv)
    ma.add_weighted_rating(df)
    ma.store_in_sqlite(df)
    con = sqlite3.connect(path)
    yield con
    con.close()


def count(con, table):
    return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_row_counts(db):
    assert count(db, "movies") == 4
    assert count(db, "genres") == 6          # Action, Sci-Fi, Mystery, Thriller, Comedy, Drama
    assert count(db, "movie_genres") == 7    # Alpha 2 + Beta 2 + Gamma 1 + Delta 2


def test_no_orphan_links(db):
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_genre_join_gives_expected_counts(db):
    rows = dict(db.execute(
        "SELECT g.genre, COUNT(*) FROM movie_genres mg JOIN genres g USING(genre_id) GROUP BY g.genre"))
    assert rows["Comedy"] == 2 and rows["Sci-Fi"] == 1


def test_month_only_date_stored_as_null(db):
    assert db.execute("SELECT release_date FROM movies WHERE name='Beta'").fetchone()[0] is None
    assert db.execute("SELECT release_date FROM movies WHERE name='Alpha'").fetchone()[0] == "2010-07-16"


def test_rating_must_be_between_1_and_10(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO movies (movie_id,name,year,decade,rating,num_raters,num_reviews) "
                   "VALUES (99,'X',2000,2000,11,1,1)")


def test_name_and_year_must_be_unique(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO movies (movie_id,name,year,decade,rating,num_raters,num_reviews) "
                   "VALUES (98,'Alpha',2010,2010,5,1,1)")
