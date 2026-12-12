-- Additive migration 0008 (issue #27): each catalog theatre carries its IANA timezone.
-- A CHECK cannot confirm the name exists; the service refuses names it cannot load.
ALTER TABLE catalog_meetups
    ADD COLUMN theatre_timezone text NOT NULL DEFAULT 'Asia/Kolkata'
        CHECK (char_length(theatre_timezone) BETWEEN 1 AND 64
               AND btrim(theatre_timezone) = theatre_timezone);
