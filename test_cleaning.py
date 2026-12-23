import pandas as pd
import pytest

import movie_analyzer as ma


# ---------- parse_runtime ----------
@pytest.mark.parametrize("text, minutes", [
    ("2h 28min", 148), ("95min", 95), ("3h", 180), ("1h 5min", 65), ("0h 30min", 30),
])
def test_parse_runtime_valid(text, minutes):
    assert ma.parse_runtime(text) == minutes


@pytest.mark.parametrize("text", ["", "unknown", "nan"])
def test_parse_runtime_invalid_returns_none(text):
    assert ma.parse_runtime(text) is None


# ---------- parse_release ----------
def test_parse_release_full_date():
    date, country = ma.parse_release("16 July 2010 (USA)")
    assert date == pd.Timestamp("2010-07-16") and country == "USA"


def test_parse_release_month_only_is_not_a_made_up_day():
    date, country = ma.parse_release("September 1954 (USA)")
    assert pd.isna(date), "a month-only date must not become the 1st of the month"
    assert country == "USA"


def test_parse_release_without_country():
    date, country = ma.parse_release("5 May 2005")
    assert date == pd.Timestamp("2005-05-05") and country is None


# ---------- load_and_clean ----------
@pytest.fixture
def clean(sample_csv):
    return ma.load_and_clean(sample_csv)


def test_duplicates_removed_keeping_most_complete_record(clean):
    assert clean["name"].is_unique
    alpha = clean[clean["name"] == "Alpha"].iloc[0]
    assert alpha["genre_list"] == ["Action", "Sci-Fi"]      # not the 1-genre duplicate


def test_invalid_rows_removed(clean):
    assert set(clean["name"]) == {"Alpha", "Beta", "Gamma", "Delta"}
    assert "Bad" not in set(clean["name"]) and "Zero" not in set(clean["name"])


def test_null_rating_becomes_unknown(clean):
    assert clean.loc[clean["name"] == "Beta", "movie_rated"].iloc[0] == "Unknown"
    assert "Null" not in set(clean["movie_rated"])


def test_runtime_decade_and_country_columns(clean):
    delta = clean[clean["name"] == "Delta"].iloc[0]
    assert delta["runtime_min"] == 180
    assert delta["decade"] == 2000
    assert delta["release_country"] == "UK"


def test_month_only_date_is_missing(clean):
    assert pd.isna(clean.loc[clean["name"] == "Beta", "release_dt"].iloc[0])


def test_movie_ids_are_unique_and_ordered_by_popularity(clean):
    assert clean["movie_id"].is_unique
    assert list(clean.sort_values("movie_id")["name"]) == ["Alpha", "Beta", "Delta", "Gamma"]


# ---------- weighted rating ----------
def _movies(rows):
    return pd.DataFrame(rows, columns=["rating", "num_raters"])


def test_weighted_rating_lies_between_own_rating_and_mean():
    df = _movies([(9.0, 500), (8.8, 2_000_000), (6.0, 50_000), (7.0, 100_000), (7.5, 300_000)])
    ma.add_weighted_rating(df)
    mean = df["rating"].mean()
    for _, r in df.iterrows():
        lo, hi = sorted([r["rating"], mean])
        assert lo - 1e-6 <= r["weighted_rating"] <= hi + 1e-6


def test_few_votes_cannot_beat_many_votes():
    # the whole point of the weighted rating: a 9.0 from 500 votes < an 8.8 from 2 million votes
    df = _movies([(9.0, 500), (8.8, 2_000_000)] + [(7.0, 100_000)] * 20)
    ma.add_weighted_rating(df)
    assert df.loc[1, "weighted_rating"] > df.loc[0, "weighted_rating"]


def test_many_votes_keeps_rating_almost_unchanged():
    df = _movies([(8.8, 50_000_000)] + [(7.0, 100_000)] * 20)
    ma.add_weighted_rating(df)
    assert df.loc[0, "weighted_rating"] == pytest.approx(8.8, abs=0.01)
