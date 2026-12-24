import numpy as np
import pandas as pd
import pytest

import bias_check as bc


def make(decade, ratings, votes):
    return pd.DataFrame({"name": [f"{decade}-{i}" for i in range(len(ratings))], "year": decade,
                         "decade": decade, "rating": ratings, "num_raters": votes})


@pytest.fixture
def df():
    old = make(1950, [8.0, 8.2, 8.4], [900, 800, 700])                       # 3 movies, all good
    new = make(2010, [9.0, 8.5, 7.0, 6.0, 5.0, 4.0], [900, 800, 700, 60, 50, 40])
    return pd.concat([old, new], ignore_index=True)


def test_decade_summary_hides_tiny_decades(df):
    assert list(bc.decade_summary(df, min_movies=4).index) == [2010]
    assert list(bc.decade_summary(df, min_movies=3).index) == [1950, 2010]


def test_decade_summary_values(df):
    s = bc.decade_summary(df, min_movies=1)
    assert s.loc[1950, "movies"] == 3 and s.loc[1950, "min_rating"] == 8.0
    assert s.loc[2010, "mean_rating"] == pytest.approx(np.mean([9.0, 8.5, 7.0, 6.0, 5.0, 4.0]))


def test_top_voted_picks_the_most_voted_movies(df):
    top = bc.top_voted(df, n=3)
    assert sorted(top.loc[top.decade == 2010, "rating"]) == [7.0, 8.5, 9.0]


def test_top_voted_keeps_everything_when_decade_is_small(df):
    assert len(bc.top_voted(df, n=10)) == len(df)


def test_top_voted_means_and_decade_filter(df):
    means = bc.top_voted_means(df, n=3)
    assert means[1950] == pytest.approx(8.2) and means[2010] == pytest.approx(np.mean([9.0, 8.5, 7.0]))
    assert list(bc.top_voted_means(df, n=3, decades=[1950]).index) == [1950]


def test_trend_slopes_detect_a_decline():
    rng = np.random.default_rng(0)
    rows = []
    for k, dec in enumerate(range(1950, 2020, 10)):
        rows.append(make(dec, 9.0 - 0.3 * k + rng.normal(0, 0.1, 30), rng.integers(1_000, 100_000, 30)))
    s = bc.trend_slopes(pd.concat(rows, ignore_index=True), n_boot=50)
    assert s["raw"] == pytest.approx(-0.3, abs=0.05)
    assert s["raw_ci"][0] < s["raw"] < s["raw_ci"][1]


def test_top_gap_is_zero_for_identical_groups():
    same = [8.0, 8.2, 8.4, 8.6]
    d = pd.concat([make(1950, same, [4, 3, 2, 1]), make(2010, same, [4, 3, 2, 1])], ignore_index=True)
    g = bc.top_gap(d, 1950, 2010, n=4, n_boot=500)
    assert g["diff"] == 0 and g["ci"][0] <= 0 <= g["ci"][1]


def test_top_gap_sees_a_real_difference():
    d = pd.concat([make(1950, [6.0, 6.1, 6.2, 6.1], [4, 3, 2, 1]),
                   make(2010, [9.0, 9.1, 9.2, 9.1], [4, 3, 2, 1])], ignore_index=True)
    g = bc.top_gap(d, 1950, 2010, n=4, n_boot=500)
    assert g["diff"] == pytest.approx(3.0) and g["ci"][0] > 0


def test_chart_is_written(df, tmp_path):
    s = bc.decade_summary(df, min_movies=1)
    path = bc.save_chart(s, bc.top_voted_means(df, 3), path=tmp_path / "c.png", n=3)
    assert path.exists() and path.stat().st_size > 1000
