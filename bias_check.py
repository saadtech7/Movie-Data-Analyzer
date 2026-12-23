"""
Bias check: are older movies really rated higher?

The raw averages say yes: about 8.1 for the 1950s and 7.2 for the 2010s. But the dataset has
13 movies from the 1950s and 381 from the 2010s, so the two groups are not comparable. This
script tests three explanations and prints what the data can and cannot support.

    1. Popularity: do old movies just have more votes?               (tested with a regression)
    2. Sample composition: does the dataset keep only old classics?  (tested with spread + min rating)
    3. A fairer comparison: the same number of most-voted movies per decade

Run:  python bias_check.py        (needs output/movies.db from: python movie_analyzer.py)
"""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "output" / "movies.db"
CHART_PATH = HERE / "output" / "charts" / "selection_bias.png"

MIN_DECADE_MOVIES = 10   # ignore decades with fewer movies (1910s and 2020s have 1-2)
TOP_N = 13               # size of the smallest decade we keep (1950s), so groups are equal-sized


def load_movies(db_path: Path = DB_PATH) -> pd.DataFrame:
    con = sqlite3.connect(db_path)
    try:
        return pd.read_sql_query("SELECT name, year, decade, rating, num_raters FROM movies", con)
    finally:
        con.close()


def decade_summary(df: pd.DataFrame, min_movies: int = MIN_DECADE_MOVIES) -> pd.DataFrame:
    """Per decade: how many movies, and how the ratings are spread."""
    g = df.groupby("decade")["rating"]
    out = pd.DataFrame({
        "movies": g.count(),
        "mean_rating": g.mean(),
        "min_rating": g.min(),
        "p10": g.quantile(0.10),
        "median": g.median(),
        "p90": g.quantile(0.90),
        "median_raters": df.groupby("decade")["num_raters"].median(),
    })
    return out[out["movies"] >= min_movies]


def top_voted(df: pd.DataFrame, n: int = TOP_N) -> pd.DataFrame:
    """The n most-voted movies of each decade (all of them if a decade has fewer than n)."""
    return df.sort_values("num_raters", ascending=False).groupby("decade").head(n)


def top_voted_means(df: pd.DataFrame, n: int = TOP_N, decades=None) -> pd.Series:
    means = top_voted(df, n).groupby("decade")["rating"].mean()
    return means if decades is None else means[means.index.isin(decades)]


def _slope(columns: list, y: np.ndarray) -> np.ndarray:
    X = np.column_stack([np.ones(len(y))] + columns)
    return np.linalg.lstsq(X, y, rcond=None)[0]


def trend_slopes(df: pd.DataFrame, n_boot: int = 1000, seed: int = 0) -> dict:
    """Change in rating per decade, before and after controlling for popularity (log10 votes),
    each with a bootstrap 95% confidence interval."""
    d = ((df["decade"] - df["decade"].min()) / 10).to_numpy(dtype=float)
    votes = np.log10(df["num_raters"].to_numpy(dtype=float))
    y = df["rating"].to_numpy(dtype=float)
    raw = _slope([d], y)[1]
    adj = _slope([d, votes], y)[1]
    rng = np.random.default_rng(seed)
    raw_b, adj_b = [], []
    for _ in range(n_boot):
        i = rng.integers(0, len(y), len(y))
        raw_b.append(_slope([d[i]], y[i])[1])
        adj_b.append(_slope([d[i], votes[i]], y[i])[1])
    return {"raw": raw, "raw_ci": tuple(np.percentile(raw_b, [2.5, 97.5])),
            "adjusted": adj, "adjusted_ci": tuple(np.percentile(adj_b, [2.5, 97.5]))}


def top_gap(df: pd.DataFrame, first_decade: int, last_decade: int, n: int = TOP_N,
            n_boot: int = 5000, seed: int = 1) -> dict:
    """Mean rating of the n most-voted movies in last_decade minus first_decade, with a bootstrap CI."""
    t = top_voted(df, n)
    a = t.loc[t["decade"] == first_decade, "rating"].to_numpy(dtype=float)
    b = t.loc[t["decade"] == last_decade, "rating"].to_numpy(dtype=float)
    rng = np.random.default_rng(seed)
    diffs = [rng.choice(b, len(b)).mean() - rng.choice(a, len(a)).mean() for _ in range(n_boot)]
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return {"first_mean": a.mean(), "last_mean": b.mean(), "diff": b.mean() - a.mean(), "ci": (lo, hi)}


def save_chart(summary: pd.DataFrame, top_means: pd.Series, path: Path = CHART_PATH, n: int = TOP_N) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4.8))
    ax.plot(summary.index, summary["mean_rating"], marker="o", color="#8172B2", label="All movies in the dataset")
    ax.plot(top_means.index, top_means.values, marker="s", color="#DD8452", label=f"{n} most-voted movies per decade")
    for x, row in summary.iterrows():
        ax.annotate(f"n={int(row['movies'])}", (x, row["mean_rating"]), textcoords="offset points",
                    xytext=(0, -14), ha="center", fontsize=7, color="#555555")
    ax.set(title=f"Average rating by decade: all movies vs the {n} most-voted per decade",
           xlabel="Decade", ylabel="Average rating")
    ax.title.set_fontsize(11)
    ax.margins(y=0.12)
    ax.legend(loc="lower left", fontsize=8)
    fig.tight_layout()
    try:
        fig.savefig(path, dpi=150)
    except PermissionError:                              # file open in a viewer on Windows
        path = path.with_name(f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}{path.suffix}")
        fig.savefig(path, dpi=150)
        print(f"WARNING: chart was locked, saved to {path.name} instead.")
    finally:
        plt.close(fig)
    return path


def main() -> None:
    if not DB_PATH.exists():
        sys.exit("ERROR: output/movies.db not found. Run `python movie_analyzer.py` first.")
    df = load_movies()
    summary = decade_summary(df)
    keep = df[df["decade"].isin(summary.index)]
    first, last = int(summary.index.min()), int(summary.index.max())
    pd.set_option("display.width", 160)

    print("=== 1. THE RAW TREND ===")
    print(summary[["movies", "mean_rating"]].round(2).to_string(), "\n")

    print("=== 2. IS IT BECAUSE OLD MOVIES HAVE MORE OR FEWER VOTES? ===")
    s = trend_slopes(keep)
    print(f"change per decade, raw                      : {s['raw']:+.3f}  (95% CI {s['raw_ci'][0]:+.3f} to {s['raw_ci'][1]:+.3f})")
    print(f"change per decade, controlling for votes    : {s['adjusted']:+.3f}  (95% CI {s['adjusted_ci'][0]:+.3f} to {s['adjusted_ci'][1]:+.3f})")
    explained = "does not explain" if abs(s["adjusted"]) >= abs(s["raw"]) * 0.8 else "partly explains"
    print(f"-> popularity {explained} the decline.\n")

    print("=== 3. WHO IS IN THE SAMPLE? (rating spread per decade) ===")
    print(summary[["movies", "min_rating", "p10", "median", "p90"]].round(2).to_string())
    print(f"-> the worst {first}s movie is rated {summary.loc[first, 'min_rating']:.1f}, "
          f"the worst {last}s movie {summary.loc[last, 'min_rating']:.1f}: "
          f"consistent with older decades keeping mostly the movies that are still remembered.\n")

    print(f"=== 4. A FAIRER COMPARISON: the {TOP_N} most-voted movies of each decade ===")
    tm = top_voted_means(keep, TOP_N, summary.index)
    print(pd.DataFrame({"all_movies": summary["mean_rating"], f"top_{TOP_N}_voted": tm}).round(2).to_string())
    gap = top_gap(keep, first, last)
    verdict = ("cannot be told apart" if gap["ci"][0] <= 0 <= gap["ci"][1] else "differ")
    print(f"{first}s vs {last}s ({TOP_N} most-voted each): {gap['first_mean']:.2f} vs {gap['last_mean']:.2f}, "
          f"difference {gap['diff']:+.2f} (95% CI {gap['ci'][0]:+.2f} to {gap['ci'][1]:+.2f}) -> they {verdict}.\n")

    print("=== CONCLUSION ===")
    print(f"The average rating falls from {summary.loc[first, 'mean_rating']:.2f} to {summary.loc[last, 'mean_rating']:.2f}, "
          f"but the data cannot show that movies got worse.")
    print("The earlier decades hold few, well-known movies; the later decades also hold many ordinary ones.")
    print(f"Caveat: the {TOP_N} most-voted movies of a big decade are a stricter selection than all {summary.loc[first, 'movies']:.0f} "
          f"of the {first}s, so this comparison is suggestive, not proof.")

    path = save_chart(summary, tm)
    print(f"\nChart saved to {path}")


if __name__ == "__main__":
    main()
