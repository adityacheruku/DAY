-- Additive migration 0006: reviewed catalog of meetup display text (issue #26).
-- Rows are added by an operator with SQL after review; the app only reads this table.
-- A plan whose (movie_id, theatre_id) has no row is shown as "Unavailable"; nothing is invented.

CREATE TABLE catalog_meetups (
    movie_id    text NOT NULL
                CHECK (char_length(movie_id) BETWEEN 1 AND 128 AND btrim(movie_id) = movie_id),
    theatre_id  text NOT NULL
                CHECK (char_length(theatre_id) BETWEEN 1 AND 128 AND btrim(theatre_id) = theatre_id),
    title       text NOT NULL
                CHECK (char_length(title) BETWEEN 1 AND 200 AND btrim(title) <> ''),
    venue       text NOT NULL
                CHECK (char_length(venue) BETWEEN 1 AND 200 AND btrim(venue) <> ''),
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (movie_id, theatre_id)
);
