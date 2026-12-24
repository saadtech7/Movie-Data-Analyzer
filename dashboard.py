"""
Movie Data Analyzer - interactive dashboard (Streamlit)

Run the pipeline first so output/movies.db exists:   python movie_analyzer.py
Then start the dashboard:                             streamlit run dashboard.py
"""
import re
import sqlite3
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "output" / "movies.db"
SQL_PATH = HERE / "queries.sql"

st.set_page_config(page_title="Movie Data Analyzer", page_icon="🎬", layout="wide")


# --------------------------------------------------------------------------
# Data access (read-only connection: the dashboard can never modify the DB)
# --------------------------------------------------------------------------
def connect() -> sqlite3.Connection:
    return sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True)


@st.cache_data(show_spinner=False)
def load_data():
    con = connect()
    try:
        movies = pd.read_sql_query("SELECT * FROM movies", con)
        links = pd.read_sql_query(
            "SELECT mg.movie_id, g.genre FROM movie_genres mg "
            "JOIN genres g ON g.genre_id = mg.genre_id", con)
    finally:
        con.close()
    return movies, links


@st.cache_data(show_spinner=False)
def load_named_queries() -> dict:
    """Parse the '-- name:' blocks from queries.sql so they can be run from the dashboard."""
    if not SQL_PATH.exists():
        return {}
    blocks = re.split(r"^-- name:\s*(.+)$", SQL_PATH.read_text(), flags=re.M)[1:]
    return {t.strip(): q.strip() for t, q in zip(blocks[0::2], blocks[1::2])}


if not DB_PATH.exists():
    st.error("Database not found. Run `python movie_analyzer.py` first to create `output/movies.db`.")
    st.stop()

movies, links = load_data()

# --------------------------------------------------------------------------
# Sidebar filters
# --------------------------------------------------------------------------
st.sidebar.header("Filters")
all_genres = sorted(links["genre"].unique())
sel_genres = st.sidebar.multiselect("Genres (any of)", all_genres, placeholder="All genres")

decades = sorted(movies["decade"].unique())
dec_lo, dec_hi = st.sidebar.select_slider("Decades", options=decades, value=(decades[0], decades[-1]))

r_lo, r_hi = st.sidebar.slider("Rating", 1.0, 10.0, (float(movies.rating.min()), 10.0), step=0.1)
min_raters = st.sidebar.slider("Minimum raters", 0, 1_000_000, 0, step=10_000,
                               help="Hide movies with few votes (their ratings are less reliable).")
mpaa = sorted(movies["mpaa_rating"].dropna().unique())
sel_mpaa = st.sidebar.multiselect("MPAA rating", mpaa, placeholder="All")
title_q = st.sidebar.text_input("Title contains")

f = movies[movies.decade.between(dec_lo, dec_hi) & movies.rating.between(r_lo, r_hi)
           & (movies.num_raters >= min_raters)]
if sel_genres:
    ids = links.loc[links.genre.isin(sel_genres), "movie_id"].unique()
    f = f[f.movie_id.isin(ids)]
if sel_mpaa:
    f = f[f.mpaa_rating.isin(sel_mpaa)]
if title_q.strip():
    f = f[f.name.str.contains(title_q.strip(), case=False, regex=False)]

# --------------------------------------------------------------------------
# Header + KPIs
# --------------------------------------------------------------------------
st.title("🎬 Movie Data Analyzer")
st.caption("Python (pandas) cleaned the data, SQLite stores it, and this dashboard queries it. "
           f"Showing **{len(f):,}** of {len(movies):,} movies.")

if f.empty:
    st.warning("No movies match these filters. Loosen a filter in the sidebar.")
    st.stop()

k1, k2, k3, k4 = st.columns(4)
k1.metric("Movies", f"{len(f):,}")
k2.metric("Average rating", f"{f.rating.mean():.2f}")
k3.metric("Average runtime", f"{f.runtime_min.mean():.0f} min")
k4.metric("Total raters", f"{f.num_raters.sum() / 1e6:,.1f} M")

tab_over, tab_genre, tab_decade, tab_scatter, tab_table, tab_sql = st.tabs(
    ["Overview", "Genres", "Decades", "Votes vs rating", "Movies", "SQL playground"])

# --------------------------------------------------------------------------
# Overview
# --------------------------------------------------------------------------
with tab_over:
    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("Rating distribution")
        hist = alt.Chart(f).mark_bar(color="#C44E52").encode(
            alt.X("rating:Q", bin=alt.Bin(step=0.25), title="Rating"),
            alt.Y("count():Q", title="Movies"),
            tooltip=[alt.Tooltip("count():Q", title="Movies")])
        st.altair_chart(hist, width="stretch")
    with c2:
        st.subheader("Top 10 by weighted rating")
        st.caption("Weighted rating is fair to vote counts: few votes pull a score toward the average.")
        st.dataframe(
            f.nlargest(10, "weighted_rating")[["name", "year", "rating", "weighted_rating"]],
            hide_index=True, width="stretch")

# --------------------------------------------------------------------------
# Genres
# --------------------------------------------------------------------------
with tab_genre:
    g = links[links.movie_id.isin(f.movie_id)].merge(
        f[["movie_id", "rating", "num_raters"]], on="movie_id")
    gs = g.groupby("genre").agg(movies=("movie_id", "count"),
                                avg_rating=("rating", "mean")).reset_index()
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Movies per genre")
        top_n = st.slider("Show top N genres", 3, max(3, len(gs)), min(10, len(gs)), key="topn")
        chart = alt.Chart(gs.nlargest(top_n, "movies")).mark_bar(color="#4C72B0").encode(
            x=alt.X("movies:Q", title="Movies"),
            y=alt.Y("genre:N", sort="-x", title=None),
            tooltip=["genre", "movies", alt.Tooltip("avg_rating:Q", format=".2f")])
        st.altair_chart(chart, width="stretch")
    with c2:
        st.subheader("Average rating per genre")
        min_n = st.slider("Only genres with at least N movies", 1, 50, 10, key="minn")
        gr = gs[gs.movies >= min_n]
        if gr.empty:
            st.info("No genre has that many movies under the current filters.")
        else:
            lo = float(gr.avg_rating.min()) - 0.3
            chart = alt.Chart(gr).mark_bar(color="#55A868").encode(
                x=alt.X("avg_rating:Q", title="Average rating",
                        scale=alt.Scale(domain=[round(lo, 1), 10], clamp=True)),
                y=alt.Y("genre:N", sort="-x", title=None),
                tooltip=["genre", "movies", alt.Tooltip("avg_rating:Q", format=".2f")])
            st.altair_chart(chart, width="stretch")
            st.caption("The axis starts above zero to make small differences visible.")

# --------------------------------------------------------------------------
# Decades
# --------------------------------------------------------------------------
with tab_decade:
    st.subheader("Average rating by decade")
    c1, c2 = st.columns(2)
    min_dec = c1.number_input("Minimum movies per decade", 1, 100, 10,
                              help="Decades with only a few movies give unreliable averages.")
    show_top = c2.checkbox("Also show only the most-voted movies of each decade", value=True,
                           help="A fairer comparison: the same number of movies from every decade.")
    top_n = c2.slider("How many most-voted movies per decade", 5, 30, 13, disabled=not show_top)
    ds = f.groupby("decade").agg(movies=("movie_id", "count"),
                                 avg_rating=("rating", "mean"),
                                 avg_runtime=("runtime_min", "mean")).reset_index()
    ds = ds[ds.movies >= min_dec]
    if ds.empty:
        st.info("No decade has enough movies under the current filters.")
    else:
        series = ds[["decade", "avg_rating"]].assign(series="All movies in the selection")
        if show_top:
            tops = f.sort_values("num_raters", ascending=False).groupby("decade").head(top_n)
            tm = tops.groupby("decade")["rating"].mean().rename("avg_rating").reset_index()
            tm = tm[tm.decade.isin(ds.decade)].assign(series=f"{top_n} most-voted per decade")
            series = pd.concat([series, tm], ignore_index=True)
        line = alt.Chart(series).mark_line(point=True).encode(
            x=alt.X("decade:O", title="Decade"),
            y=alt.Y("avg_rating:Q", title="Average rating", scale=alt.Scale(zero=False)),
            color=alt.Color("series:N", title=None, legend=alt.Legend(orient="bottom")),
            tooltip=["series", "decade", alt.Tooltip("avg_rating:Q", format=".2f")])
        labels = alt.Chart(ds).mark_text(dy=14, fontSize=10, color="gray").encode(
            x="decade:O", y="avg_rating:Q", text=alt.Text("movies:Q", format="d"))
        st.altair_chart(line + labels, width="stretch")
        st.caption("Gray numbers under the purple line are how many movies are in that decade. "
                   "Early decades hold few, well-known movies, while recent decades also hold many ordinary ones, "
                   "so the drop in the overall average may reflect who is in the dataset rather than movies getting worse.")

# --------------------------------------------------------------------------
# Votes vs rating
# --------------------------------------------------------------------------
with tab_scatter:
    st.subheader("Do more votes mean a higher rating?")
    sc = alt.Chart(f).mark_circle(opacity=0.6, size=45).encode(
        x=alt.X("num_raters:Q", scale=alt.Scale(type="log"), title="Number of raters (log scale)"),
        y=alt.Y("rating:Q", scale=alt.Scale(zero=False), title="Rating"),
        color=alt.Color("decade:O", title="Decade"),
        tooltip=["name", "year", "rating", "num_raters"]).interactive()
    st.altair_chart(sc, width="stretch")
    corr = f["rating"].corr(f["num_raters"])
    st.caption(f"Correlation between rating and number of raters in this selection: **{corr:.2f}**. "
               "Popular movies tend to be rated higher, and movies far to the left with very high "
               "ratings deserve suspicion because few people voted.")

# --------------------------------------------------------------------------
# Movies table
# --------------------------------------------------------------------------
with tab_table:
    st.subheader("Movies")
    sort_by = st.selectbox("Sort by", ["weighted_rating", "rating", "num_raters", "year", "runtime_min"])
    asc = st.checkbox("Ascending", value=False)
    show = f.sort_values(sort_by, ascending=asc)[
        ["name", "year", "mpaa_rating", "runtime_min", "rating", "weighted_rating", "num_raters"]]
    st.dataframe(show, hide_index=True, width="stretch", height=480)
    st.download_button("Download this selection as CSV", show.to_csv(index=False).encode("utf-8"),
                       file_name="movies_selection.csv", mime="text/csv")

# --------------------------------------------------------------------------
# SQL playground
# --------------------------------------------------------------------------
with tab_sql:
    st.subheader("Run SQL on the database")
    st.caption("Tables: `movies`, `genres`, `movie_genres`. The connection is read-only, "
               "so only SELECT queries can run.")
    named = load_named_queries()
    choice = st.selectbox("Start from a saved query", ["(write your own)"] + list(named))
    default_sql = named.get(choice, "SELECT name, year, rating\nFROM movies\nORDER BY rating DESC\nLIMIT 10")
    sql = st.text_area("SQL", default_sql, height=220, key=f"sql_{choice}")
    if st.button("Run query", type="primary"):
        stripped = sql.strip().rstrip(";")
        if not re.match(r"^(select|with)\b", stripped, flags=re.I) or ";" in stripped:
            st.error("Only a single SELECT (or WITH ... SELECT) statement is allowed here.")
        else:
            con = connect()
            try:
                st.dataframe(pd.read_sql_query(stripped, con), hide_index=True, width="stretch")
            except Exception as exc:  # show SQL mistakes to the user instead of crashing
                st.error(f"SQL error: {exc}")
            finally:
                con.close()
