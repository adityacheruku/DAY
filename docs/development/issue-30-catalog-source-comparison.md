# Issue #30: movie and theatre source for the India pilot

**Status: DECIDED on 12 Dec 2026, except the catalog owner. Nothing is activated, scraped or paid for.**
Research date: 12 Dec 2026. Terms can change; re-check before each go-live. This is not legal advice.

## What the app actually needs

For a meetup the organizer picks a movie and a theatre, and types the time. So the catalog needs only:

- movie title (and an ID)
- theatre name and area (and an ID)
- theatre timezone (decided in #27: a column, default `Asia/Kolkata`)

It does **not** need showtimes, seats, prices or tickets. The organizer enters the time. The app must say so ("time entered by the organizer, not confirmed with the theatre").

## Options compared

| Option | Coverage | Cost | Terms (checked) | Showtime data | Verdict |
| --- | --- | --- | --- | --- | --- |
| **A. Small manual catalog** (operator adds rows with SQL; two tables in migration 0008) | Exactly what the pilot cities need | Free | Our own data. We only type facts (names). | None, and none needed | **Recommended as the base** |
| **B. TMDB** (movie titles and IDs) | Good for movie titles, including Indian films. No theatres. | Free key | Free **only for non-commercial** use. Needs a visible credit and the notice "This product uses the TMDB API but is not endorsed or certified by TMDB." Revenue use needs a written agreement and may cost money. | No | Optional helper for movie titles during the invited pilot only |
| **C. OpenStreetMap** (theatre names and locations, tag `amenity=cinema`) | Uneven in India; many theatres missing or outdated | Free | ODbL: credit "OpenStreetMap contributors"; copied database extracts stay under ODbL. Public servers have usage limits. | No | Optional helper to find theatre names. Always human-reviewed. |
| **D. BookMyShow or other ticket sites** | Best coverage | Scrapers cost money | No official public showtimes API found. Third-party scrapers exist; some need a logged-in session. Scraping likely breaks their terms (I could not read their terms page, so this is unconfirmed). | Yes | **Do not use.** Against your "no scraping, no unchecked terms" rule. |
| **E. Paid showtime feeds / partner agreements** | Good | Paid | Per contract | Yes | **Out of scope** (no paid services) |

## Decision

| # | Decided |
| --- | --- |
| C1 | Manual catalog, in two lists: theatres and movies (no movie-theatre pairs) |
| C2 | TMDB, OpenStreetMap and chain websites only for a person to check names. Plain text only: no posters, live calls or bulk copies |
| C3 | Hyderabad main theatres, timezone `Asia/Kolkata`. No "type your own theatre" option: users ask and the owner adds it |
| C4 | Movies every Thursday evening (IST); theatres monthly or when one opens |
| C5 | Non-revenue, ad-free pilot |
| Open | **Who owns the catalog** |

Why two lists: the organizer types the time and the app never claims a theatre is showing a film, so pairs add weekly work (about 47 theatres x 6 films) and no value.

## Tables (migration 0008)

- `catalog_theatres`: id, name (include the area), timezone, active
- `catalog_movies`: id, title, active

Hide old entries with `active = false`; **never delete**, because existing meetups take their names from these rows. Rows in the older `catalog_meetups` table are copied over and that table is left unused. The migration stops if one id there has two different names.

## Rollout order

1. Check old `catalog_meetups` rows: one id with two names stops migration 0008, and an id with tabs or
   other whitespace at the ends would be refused by the create route.
2. Apply migration 0008.
3. Deploy the new code. Deploying it first shows "Unavailable" for movie and theatre names.
4. Load the catalog.

## Showtime honesty

Every meetup screen says the organizer entered the time. No "confirmed showtime", no ticket language (B01-5).

## Loading the lists

Built as `backend/import_catalog.py`; it writes a `.sql` file and never connects to a database:

```sh
uv run --locked python import_catalog.py --movies movies.csv --theatres theatres.csv --checked-on 2026-12-12 --out catalog.sql
psql -X -v ON_ERROR_STOP=1 -f catalog.sql
```

Headers: `movie_id,title,active` and `theatre_id,name,timezone,active`. For an existing id only `active` changes; a different title, name or timezone stops the load unless `--allow-changes` is given, because past meetups show the current names. Rows left out of the file stay as they are.

Two small CSV files (`theatres.csv`, `movies.csv`) and a local script that writes one SQL transaction. One bad row means **nothing** is applied: blank name, unknown timezone, or a repeated id. Acceptance test: a file with one bad row leaves the tables unchanged.

Before loading, the owner checks each theatre and records the check date in the SQL comment. The starting Hyderabad list proposed in chat is **not verified** and may hold repeated or outdated entries.

## Limits

- The catalog only covers what the owner adds.
- TMDB's free terms are for non-commercial use. Re-check all source terms before any revenue or ads.

## Sources

- [TMDB API terms of use](https://themoviedb.org:443/api-terms-of-use) and [TMDB API FAQ](https://developer.themoviedb.org/docs/faq): free for non-commercial use with attribution; commercial use needs a written agreement.
- [OpenStreetMap copyright and licence](https://www.openstreetmap.org/copyright), [attribution guide](https://www.openstreetmap.org/copyright/attribution-guide/) and [`amenity=cinema` wiki](https://wiki.openstreetmap.org/wiki/Tag:amenity=cinema): ODbL with attribution.
- BookMyShow: no official public showtimes API found in search; third-party scrapers advertised (for example [Apify listings](https://apify.com/thirdwatch/bookmyshow-scraper)). BookMyShow's own terms were not read, so their position is unconfirmed.
- Not checked: PVR INOX and other chain websites' terms; Overpass API usage limits. Check only if you want these added.
