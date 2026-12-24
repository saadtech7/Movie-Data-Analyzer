"""Run the Streamlit dashboard headlessly against the committed output/movies.db."""
import logging
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
APP = str(ROOT / "dashboard.py")
DB = ROOT / "output" / "movies.db"
logging.disable(logging.CRITICAL)


def db_count(sql):
    con = sqlite3.connect(DB)
    try:
        return con.execute(sql).fetchone()[0]
    finally:
        con.close()


@pytest.fixture
def app():
    assert DB.exists(), "output/movies.db is missing: run `python movie_analyzer.py` first"
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def test_loads_without_errors(app):
    assert not app.exception
    assert len(app.tabs) == 6
    assert app.metric[0].value == f"{db_count('SELECT COUNT(*) FROM movies'):,}"


def test_genre_filter_matches_sql(app):
    expected = db_count("SELECT COUNT(DISTINCT movie_id) FROM movie_genres mg "
                        "JOIN genres g USING(genre_id) WHERE g.genre = 'Sci-Fi'")
    app.sidebar.multiselect[0].set_value(["Sci-Fi"]).run()
    assert not app.exception
    assert app.metric[0].value == f"{expected:,}"


def test_filters_with_no_match_show_a_warning(app):
    app.sidebar.text_input[0].set_value("zzzz-no-such-movie").run()
    assert not app.exception and app.warning


def test_decade_tab_works_with_and_without_top_voted_line(app):
    app.checkbox[0].set_value(False).run()
    assert not app.exception
    app.checkbox[0].set_value(True).run()
    assert not app.exception


def test_sql_playground_runs_a_select(app):
    app.text_area[0].set_value("SELECT name FROM movies LIMIT 3").run()
    app.button[0].click().run()
    assert not app.exception and not app.error


GUARD_MESSAGE = "Only a single SELECT"


@pytest.mark.parametrize("bad", ["DROP TABLE movies", "DELETE FROM movies",
                                 "SELECT 1; DROP TABLE movies", "UPDATE movies SET rating = 1"])
def test_sql_playground_blocks_changes_with_the_guard(app, bad):
    """The text guard must be what stops these (not just a later database error)."""
    app.text_area[0].set_value(bad).run()
    app.button[0].click().run()
    assert app.error and GUARD_MESSAGE in app.error[0].value
    assert db_count("SELECT COUNT(*) FROM movies") > 0


def test_read_only_connection_stops_a_statement_that_passes_the_text_guard(app):
    """`WITH ... DELETE` is valid SQLite and starts with WITH, so only the read-only connection stops it.
    The DB file is restored afterwards so that a failing test can never damage the committed data."""
    original = DB.read_bytes()
    try:
        before = db_count("SELECT COUNT(*) FROM movies")
        app.text_area[0].set_value("WITH t AS (SELECT 1) DELETE FROM movies").run()
        app.button[0].click().run()
        assert app.error, "the write attempt must show an error"
        assert GUARD_MESSAGE not in app.error[0].value      # it got past the text guard...
        assert db_count("SELECT COUNT(*) FROM movies") == before   # ...but the database was untouched
    finally:
        if DB.read_bytes() != original:
            DB.write_bytes(original)
