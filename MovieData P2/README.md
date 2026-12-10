# Movie dataset, 1970–2025

The collection contains **13,467 films**. `field_coverage.csv` records current
Rotten Tomatoes coverage after enrichment through OMDb and MDBList. Financial
collection completed with zero failed records. The schema, unique IDs, inclusion threshold,
provenance alignment, coverage counts, and calculated fields passed validation.
See `field_coverage.csv` for missing values in every column and
`year_coverage.csv` for the uneven historical coverage (only 15 films in 1970).

`movies_1970_2025.csv` has the 17 requested columns, excluding AudienceScore.
The inclusion rule is **domestic theatrical box office of at least US$100,000**,
with a domestic release/index year from 1970 through 2025 inclusive. Domestic
means the source's U.S./Canada market. International productions with a domestic
release can qualify. This is an observational dataset of available records,
not a guaranteed census of every qualifying film. Historical coverage is much
thinner in the 1970s. Do not interpret missing records as zero-gross films.

## Sources and field definitions

- **TMDB** supplies the preferred title, first listed genre, positive runtime,
  production budget, director, original music composer, and all returned cast
  names in billing order. TMDB's first genre is a deterministic choice rather
  than an assertion that TMDB designates an official primary genre. Full cast
  means all names returned by its credits endpoint, not every person in the
  film's end credits. Multiple directors/composers are separated by semicolons.
- **Box Office History** supplies the qualifying inventory, domestic release
  year, domestic distributor (`LeadStudio`), domestic/international/worldwide
  grosses, and opening weekend figures. It aggregates archived Box Office Mojo
  records and other sources; its per-film source links are retained. Financial
  totals use its `current` snapshot where a positive domestic figure exists,
  otherwise its archived summary. Components from different snapshots are not
  silently mixed. Reported contradictions are flagged in the source CSV.
- When TMDB has no positive budget/runtime or no matching credits, the financial
  source can supply a fallback, explicitly labeled in `movie_sources.csv`.
- **RottenTomatoes** is a 0–100 critic percentage. Initially available scores
  come from the existing class dataset, matched by normalized title and year.
  They are historical, with an unknown collection date. Missing scores remain
  empty; no TMDB or IMDb user rating is substituted.
  `enrich_ratings.py` fills additional gaps through OMDb's `Ratings` entries
  labeled `Rotten Tomatoes`. These responses and their retrieval timestamps
  share the single SQLite cache. Historical class scores are preserved rather
  than overwritten. Free OMDb keys allow 1,000 daily requests; quota exhaustion
  leaves the remaining scores blank, and rerunning later resumes from cache.
  `enrich_mdblist.py` supplies another fallback: only MDBList's
  `ratings[].source = "tomatoes"` native 0–100 value is used. Audience ratings
  and MDBList aggregate scores are excluded. Existing scores are preserved.
  MDBList results are joined by IMDb ID, or TMDB ID when IMDb is unavailable,
  and their source and fetch timestamp are recorded in `movie_sources.csv`.
- **All monetary fields are nominal USD in whole-dollar units**, unlike the
  old class CSV's million-dollar units. They are not adjusted for inflation.
  Grosses are lifetime/source-snapshot figures and may include rereleases after
  2025; 2025 is the release-cohort cutoff, not a cutoff on earnings.
- **Profitability** = `100 * WorldwideBO / Budget`, a percentage consistent
  with the old class dataset. A value of 400 means gross was four times the
  production budget. It is not an estimate of actual net profit.
- **BOAvgOpenWeekend** = `OpeningWeekend / TheatersOpenWeek`, in USD/theater.
  The opening is the source's initial opening, including limited releases;
  it is not changed to a later wide opening. Theater counts are paired with
  that same gross, never substituted from widest release. A week-one 3-day
  record verifies the summary where available; otherwise the source notes
  explicitly say the 3-day duration was not independently verified.
- Zero or unavailable budgets, runtimes and financials are treated as unknown.
  Missing values are empty CSV cells, never fabricated or imputed.

## Folder layout

- `movies_1970_2025.csv`: main dataset used by the notebooks.
- `MovieModeling.ipynb` and `movies2.ipynb`: modeling and analysis notebooks.
- `figures/`: analysis figures and exported results.
- `dataset_build/`: collection and enrichment scripts, validation and tests,
  provenance, coverage reports, and lookup audits. Supporting filenames below
  refer to this folder.
- `.env` and `movie_cache.sqlite`, when present, stay in the project root.

## Files

- `movies_1970_2025.csv`: analysis dataset, one row per resolved film.
- `movie_sources.csv`: IDs, field sources, financial snapshot date, missing
  fields, warnings, and archived source URLs. Some cells contain structured
  JSON text to preserve multiple sources **inside this single CSV**.
- `field_coverage.csv` / `year_coverage.csv`: nonmissing counts and cohort counts.
- `collection_errors.csv`: failed requests; header only means none failed.
- `merged_aliases.csv`: source records merged using shared IMDb/TMDB IDs.
- `collection_report.json`: one small dataset-wide report.
- `movie_cache.sqlite`: **one cache database for the entire collection**.
  No per-movie JSON files are written. The cache contains raw API responses
  and their fetch timestamps, enabling inspection and resumable reruns.

## Rebuild

All build scripts are in `dataset_build/`. Requires Python 3.10+ and no third-party Python packages. Put this locally in
`.env` (ignored by Git; never commit or share it):

```dotenv
TMDB_READ_ACCESS_TOKEN=your_read_access_token
OMDB_API_KEY=your_omdb_key
MDBLIST_API_KEY=your_mdblist_key
```

Run from the parent `Data Science` folder:

```powershell
.\.venv\Scripts\python.exe 'MovieData P2\dataset_build\build_dataset.py'
.\.venv\Scripts\python.exe 'MovieData P2\dataset_build\enrich_ratings.py'
.\.venv\Scripts\python.exe 'MovieData P2\dataset_build\enrich_mdblist.py'
.\.venv\Scripts\python.exe 'MovieData P2\dataset_build\validate_dataset.py'
```

For routine ratings updates, run only the two enrichment commands and the
validator. `build_dataset.py` regenerates the base CSV; it does not preserve
enriched scores by itself. Enrichment reruns restore available scores from
the SQLite cache. Retain that cache.

MDBList uses its documented batch endpoint with up to 200 movies per request.
The default `--max-requests 1000` caps HTTP attempts, including retries, rather
than the number of movies. A trial can use `--max-movies 5`. Use
`--max-requests 0` to restore cached ratings without network requests. Daily
and short-term API limits are enforced by MDBList; the collector records rate
headers and stops on HTTP 429 rather than repeatedly retrying. Rerun after
the reported reset. Completed batches persist in the same SQLite database;
no per-movie files are created. Successful lookups without a score are also
cached, so repeatedly running the script does not requery those films.
Get a personal key at https://mdblist.com/preferences/#api.

To explicitly recheck previous missing results against the live API, use:

```powershell
.\.venv\Scripts\python.exe 'MovieData P2\dataset_build\enrich_mdblist.py' --refresh-missing
```

Films without canonical IDs can be searched using
`python dataset_build/resolve_rating_ids.py`, then `python dataset_build/resolve_rating_ids.py --provider mdblist` (from this project folder).
Only a unique exact title-and-year match supplies an additional rating lookup
ID. Canonical IDs and the dataset's other columns stay intact. The dataset-wide
`rating_lookup_audit*.csv` files record attempted searches, including unmatched
titles. `remaining_critic_scores.csv` distinguishes films checked by ID without
a critic score from titles whose identity still needs manual verification.

The collector reuses cached responses. It joins on source-supplied TMDB IDs,
then IMDb ID lookups, rather than fuzzy movie-title searches. Shared IMDb IDs
or TMDB IDs merge duplicate source aliases; explicitly marked rerelease aliases
are excluded from the initial cohort. Unresolved records can use documented
financial-source metadata. Inspect source notes before statistical analysis,
especially when comparing budgets or historical opening weekends.

## Attribution

This product uses the TMDB API but is not endorsed or certified by TMDB.

- TMDB: https://www.themoviedb.org/
- TMDB API: https://developer.themoviedb.org/
- Box Office History API: https://www.boxofficehistory.com/api
- Box Office History source methods: https://www.boxofficehistory.com/about
- Historical critic scores: `../MovieData/HollywoodMovies.csv`
- OMDb: https://www.omdbapi.com/ (CC BY-NC 4.0)
- MDBList: https://api.mdblist.com/docs/ and https://docs.mdblist.com/docs/api

The raw source data retain their respective source terms; this project does
not assert a new redistribution license over them.
