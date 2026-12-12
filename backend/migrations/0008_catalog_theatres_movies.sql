-- Additive migration 0008 (issues #27, #30): theatres and movies are separate lists.
-- Rows are added by an operator after review. Hide old entries with active = false;
-- never delete them, because existing meetups take their display names from here.
-- A CHECK cannot confirm a timezone name exists; the service refuses names it cannot load.

CREATE TABLE catalog_movies (
    movie_id    text PRIMARY KEY
                CHECK (char_length(movie_id) BETWEEN 1 AND 128 AND btrim(movie_id) = movie_id),
    title       text NOT NULL
                CHECK (char_length(title) BETWEEN 1 AND 200 AND btrim(title) <> ''),
    active      boolean NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE catalog_theatres (
    theatre_id  text PRIMARY KEY
                CHECK (char_length(theatre_id) BETWEEN 1 AND 128 AND btrim(theatre_id) = theatre_id),
    name        text NOT NULL
                CHECK (char_length(name) BETWEEN 1 AND 200 AND btrim(name) <> ''),
    timezone    text NOT NULL DEFAULT 'Asia/Kolkata'
                CHECK (char_length(timezone) BETWEEN 1 AND 64 AND btrim(timezone) = timezone),
    active      boolean NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Carry over reviewed rows. catalog_meetups is left in place, unused.
-- One id with two names would silently rename existing meetups, so stop for a person to fix it.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM catalog_meetups GROUP BY movie_id HAVING count(DISTINCT title) > 1)
       OR EXISTS (SELECT 1 FROM catalog_meetups GROUP BY theatre_id HAVING count(DISTINCT venue) > 1)
    THEN
        RAISE EXCEPTION 'catalog_meetups has one id with two different names; fix it, then retry';
    END IF;
END $$;

INSERT INTO catalog_movies (movie_id, title)
SELECT DISTINCT movie_id, title FROM catalog_meetups;

INSERT INTO catalog_theatres (theatre_id, name)
SELECT DISTINCT theatre_id, venue FROM catalog_meetups;
