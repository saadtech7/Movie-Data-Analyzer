"""Shared fixtures: a tiny CSV with every kind of dirty row the real data has."""
import pytest

HEADER = "name,year,movie_rated,run_length,genres,release_date,rating,num_raters,num_reviews\n"

# 7 raw rows -> 4 clean movies:
#   Alpha  appears twice (the copy with fewer genres must be dropped)
#   Beta   has rating "Null" and a month-only release date
#   Bad    has an impossible rating (11.5)      -> removed
#   Zero   has zero raters                      -> removed
ROWS = '''Alpha,2010,PG-13,2h 28min,"Action; Sci-Fi; ",16 July 2010 (USA),8.8,2000000,5000
Alpha,2010,PG-13,2h 28min,"Action; ",16 July 2010 (USA),8.8,1990000,4900
Beta,1954,Null,1h 52min,"Mystery; Thriller; ",September 1954 (USA),8.5,500000,1200
Gamma,1999,R,95min,"Comedy; ",1 January 1999 (USA),6.0,30000,300
Delta,2005,PG,3h,"Drama; Comedy; ",5 May 2005 (UK),7.0,100000,800
Bad,2001,PG,100min,"Drama; ",1 June 2001 (USA),11.5,5000,10
Zero,2002,PG,100min,"Drama; ",1 June 2002 (USA),7.0,0,0
'''


@pytest.fixture
def sample_csv(tmp_path):
    path = tmp_path / "sample.csv"
    path.write_text(HEADER + ROWS)
    return path
