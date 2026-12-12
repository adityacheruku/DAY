# Issue #30: movie and theatre source for the India pilot

**Status: DRAFT for your decision. Nothing is activated, scraped or paid for.**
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
| **A. Small manual catalog** (operator adds rows with SQL; already built in migration 0006) | Exactly what the pilot cities need | Free | Our own data. We only type facts (names). | None, and none needed | **Recommended as the base** |
| **B. TMDB** (movie titles and IDs) | Good for movie titles, including Indian films. No theatres. | Free key | Free **only for non-commercial** use. Needs a visible credit and the notice "This product uses the TMDB API but is not endorsed or certified by TMDB." Revenue use needs a written agreement and may cost money. | No | Optional helper for movie titles during the invited pilot only |
| **C. OpenStreetMap** (theatre names and locations, tag `amenity=cinema`) | Uneven in India; many theatres missing or outdated | Free | ODbL: credit "OpenStreetMap contributors"; copied database extracts stay under ODbL. Public servers have usage limits. | No | Optional helper to find theatre names. Always human-reviewed. |
| **D. BookMyShow or other ticket sites** | Best coverage | Scrapers cost money | No official public showtimes API found. Third-party scrapers exist; some need a logged-in session. Scraping likely breaks their terms (I could not read their terms page, so this is unconfirmed). | Yes | **Do not use.** Against your "no scraping, no unchecked terms" rule. |
| **E. Paid showtime feeds / partner agreements** | Good | Paid | Per contract | Yes | **Out of scope** (no paid services) |

## Recommendation

1. **Base: option A, a manual catalog.** The operator (you, or one person you name) adds 10 to 30 rows for the pilot city: popular movies now showing and the few theatres your invited group really uses.
2. **Helpers, not sources:** use TMDB to copy exact movie titles and OSM or the theatre's own public page to check a theatre name. A person types the result into the catalog. We store plain names, not a bulk copy of their data. This keeps the TMDB and ODbL duties small. If we later show their data live, we add the credits above.
3. **Showtime honesty:** every meetup screen says the time was entered by the organizer. No "confirmed showtime", no ticket language (matches B01-5).
4. **Freshness:** movies change weekly. Rule: the operator removes or ignores catalog rows for films that are no longer showing; meetups already created keep working.

## Limits (be aware)

- Manual means it only covers what the operator adds. Wrong or missing entries are a human-effort problem, not a code problem.
- The operator needs to run SQL today. If that is too hard, a tiny private admin step (CSV import script) is a good follow-up; it is not part of #27 or #30.
- Catalog rows are keyed by movie + theatre pair (current table). Adding the 20th movie at 3 theatres means 3 rows. Fine for a pilot. A split into separate movie and theatre tables is a later cleanup, not needed now.
- TMDB: if the pilot ever earns money or shows ads, ask TMDB for an agreement first.

## Owner and process (proposed)

| Item | Proposal |
| --- | --- |
| Catalog owner | You, or one named operator |
| Update rhythm | Weekly, every Thursday (new releases) |
| Source of each row | Written in the SQL file comment: where the name was checked and the date |
| Review | Second pair of eyes checks spelling and the theatre timezone before applying |
| Where rows live | A small reviewed SQL file in the repo, applied by the operator (no secrets in it) |

## Check rows before applying

One bad row means **nothing** is applied (one transaction). The check refuses:

- a blank movie title or theatre name
- a missing or unknown timezone (once migration 0008 adds the column)
- the same movie and theatre pair twice

The database already rejects blank values and repeated pairs (migration 0006). The timezone name needs a check in the script or the migration. Acceptance test: a file with one bad row leaves the table unchanged.

## Decisions needed from you

| # | Question | Recommendation |
| --- | --- | --- |
| C1 | Base source | Option A, manual catalog |
| C2 | Use TMDB and OSM as lookup helpers (a person copies names; no bulk import, no live feed) | Yes, during the invited pilot only |
| C3 | Who is the catalog owner, and which pilot city (and theatres) first? | You name them |
| C4 | Weekly Thursday update rhythm | Yes |
| C5 | Is the pilot strictly non-revenue and ad-free? (TMDB's free terms depend on it) | Please confirm |

## Sources

- [TMDB API terms of use](https://themoviedb.org:443/api-terms-of-use) and [TMDB API FAQ](https://developer.themoviedb.org/docs/faq): free for non-commercial use with attribution; commercial use needs a written agreement.
- [OpenStreetMap copyright and licence](https://www.openstreetmap.org/copyright), [attribution guide](https://www.openstreetmap.org/copyright/attribution-guide/) and [`amenity=cinema` wiki](https://wiki.openstreetmap.org/wiki/Tag:amenity=cinema): ODbL with attribution.
- BookMyShow: no official public showtimes API found in search; third-party scrapers advertised (for example [Apify listings](https://apify.com/thirdwatch/bookmyshow-scraper)). BookMyShow's own terms were not read, so their position is unconfirmed.
- Not checked: PVR INOX and other chain websites' terms; Overpass API usage limits. Check only if you want these added.
