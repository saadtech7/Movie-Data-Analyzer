-- Each query starts with a "-- name:" line; movie_analyzer.py runs them in order.
-- You can also run them manually:  sqlite3 movies.db < queries.sql

-- name: 1. Top 10 genres by number of movies (with average rating)
SELECT g.genre,
       COUNT(*)                    AS movies,
       ROUND(AVG(m.rating), 2)     AS avg_rating
FROM movie_genres mg
JOIN genres g ON g.genre_id = mg.genre_id
JOIN movies m ON m.movie_id = mg.movie_id
GROUP BY g.genre
ORDER BY movies DESC
LIMIT 10;

-- name: 2. Best genres by average rating (at least 15 movies)
SELECT g.genre,
       COUNT(*)                AS movies,
       ROUND(AVG(m.rating), 2) AS avg_rating
FROM movie_genres mg
JOIN genres g ON g.genre_id = mg.genre_id
JOIN movies m ON m.movie_id = mg.movie_id
GROUP BY g.genre
HAVING COUNT(*) >= 15
ORDER BY avg_rating DESC
LIMIT 10;

-- name: 3. Top 10 highest-rated movies (min 100,000 raters)
SELECT name, year, rating, num_raters
FROM movies
WHERE num_raters >= 100000
ORDER BY rating DESC, num_raters DESC
LIMIT 10;

-- name: 4. Movies per decade with average rating and runtime
SELECT decade,
       COUNT(*)                   AS movies,
       ROUND(AVG(rating), 2)      AS avg_rating,
       ROUND(AVG(runtime_min), 0) AS avg_runtime_min
FROM movies
GROUP BY decade
ORDER BY decade;

-- name: 5. Best-rated movie in each genre (window function)
SELECT genre, name, year, rating
FROM (
    SELECT g.genre, m.name, m.year, m.rating,
           ROW_NUMBER() OVER (PARTITION BY g.genre
                              ORDER BY m.rating DESC, m.num_raters DESC) AS rn
    FROM movie_genres mg
    JOIN genres g ON g.genre_id = mg.genre_id
    JOIN movies m ON m.movie_id = mg.movie_id
    WHERE m.num_raters >= 50000
)
WHERE rn = 1
ORDER BY rating DESC
LIMIT 10;

-- name: 6. Average rating by MPAA classification
SELECT mpaa_rating,
       COUNT(*)                AS movies,
       ROUND(AVG(rating), 2)   AS avg_rating
FROM movies
GROUP BY mpaa_rating
HAVING COUNT(*) >= 10
ORDER BY movies DESC;

-- name: 7. Movies rated above their genre's average (Sci-Fi, top 8)
SELECT m.name, m.year, m.rating,
       ROUND(ga.avg_rating, 2) AS genre_avg
FROM movies m
JOIN movie_genres mg ON mg.movie_id = m.movie_id
JOIN genres g        ON g.genre_id  = mg.genre_id
JOIN (SELECT mg2.genre_id, AVG(m2.rating) AS avg_rating
      FROM movie_genres mg2
      JOIN movies m2 ON m2.movie_id = mg2.movie_id
      GROUP BY mg2.genre_id) ga ON ga.genre_id = g.genre_id
WHERE g.genre = 'Sci-Fi' AND m.rating > ga.avg_rating
ORDER BY m.rating DESC, m.num_raters DESC
LIMIT 8;

-- name: 8. Longest movies and their ratings
SELECT name, year, runtime_min, rating
FROM movies
ORDER BY runtime_min DESC
LIMIT 8;
