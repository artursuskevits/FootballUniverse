# Global Football Data Service v3 — subphase A: audit of Docker, FDS and sources (2026-12-03)

Everything below was checked on this machine or in the source code; nothing is assumed from memory.

## 1. Installed Docker (Docker Engine 28.5.1)

| Container | Image | State | Port | Role |
|---|---|---|---|---|
| `footballgame-transfermarkt-api` | `footballgame-transfermarkt-api:latest` (2ce0d5633c5b, 7 months old) | exited, **kept unchanged** | 127.0.0.1:8002 | legacy upstream felipeall/transfermarkt-api used by the old FootballGame scripts |
| `fds-test` | `footballuniverse-data-service:0.1` (f77508329362) | running | 127.0.0.1:8003 | Football Data Service test container; data volume is a temporary folder (`%TEMP%\fds_data`) |

`/v2/sources` of the running FDS: wikidata live-capable but **not live-enabled** in this container (`FDS_LIVE_ALLOWED=` empty),
transfermarkt and sofascore not live-capable. Shared limiter state: wikidata had 1 refusal (HTTP 429, recorded by earlier jobs);
its cool-down has **expired** (`cooldown_seconds_left: 0`). Cache statistics: empty.

## 2. Football Data Service (`services/football-data-service`)

`fds/` = 827 lines on top of the unchanged upstream submodule (felipeall/transfermarkt-api `bee4c49`): adapters (wikidata live,
openfootball local, packs, transfermarkt cache-only, sofascore packs-only), cache-first HTTP with per-adapter live policy, shared
SQLite rate limiter (`source_state`, BEGIN IMMEDIATE, Retry-After, 24 h on CAPTCHA, never retries around a refusal), job queue with
item-level resume, deduplicated club store with every source id, `/v2/*` API, checksummed export packs.

**Gap found:** the core importers (`db/wikidata.py::fetch_country`, `db/wikisquads.py`) do NOT use this limiter. They call `curl -s`,
which hides the HTTP status, so a 429 looks like an empty answer and is retried after a back-off. Fixed in this stage (core network
calls go through the FDS store/limiter; a refusal is never retried).

Note: a Docker container and host processes cannot safely share one SQLite file across the Docker Desktop VM boundary (WAL needs
shared memory); host jobs share `data/fds/host_state.sqlite`, the container has its own volume. Both obey the same rules.

## 3. Upstream felipeall/transfermarkt-api `bee4c49` — capabilities checked in the source (`upstream/app/api/endpoints`)

| Need | Upstream endpoint (verified in code) | Status |
|---|---|---|
| countries / confederations discovery | none | **missing** (needs a new parser of TM country pages) |
| competitions of a country | none (only `GET /competitions/search/{name}`) | **missing** |
| participants of a season | `GET /competitions/{id}/clubs?season_id=` | available |
| club profile | `GET /clubs/{id}/profile` | available |
| club squad of a season | `GET /clubs/{id}/players?season_id=` (id, name, position, date of birth, nationality list, height, foot, joined, signed from, **contract end**, market value, status) | available |
| player profile | `GET /players/{id}/profile` | available |
| history | `GET /players/{id}/transfers`, `/achievements`, `/jersey_numbers`, `/injuries` | available |
| market values | `GET /players/{id}/market_value` | available |
| statistics | `GET /players/{id}/stats` | available |
| search | clubs / players / competitions by name | available |

So the chain confederation → association → competitions cannot be built from upstream as it is; the season → participants →
squads → players part can. A discovery parser would be a fork extension, written only once live access is permitted, because a
parser cannot be checked without real pages (no invented HTML fixtures).

## 4. Local data already on disk

| Cache | Content | Used by the import |
|---|---|---|
| `FootballGame/data/raw/transfermarkt` | 512 club files (390 clubs), 27 competition files (top divisions, season 2025) | yes: all except 10 club-search hits whose country/division is unknown (documented) |
| `FootballGame/data/raw/tmapi_alpha` | 445 clubs + squads, 11,564 player profiles, 36 competitions (small UEFA top divisions) | yes: all 445 clubs are in the dataset |
| `FootballGame/data/generated` | merged legacy dataset, 825 clubs | yes (real values only, D provenance fix) |
| `FootballUniverse/data/wikidata` | 192 membership files (`clubs_*`), **22 season files** (`seasons_*`) | yes |
| `data/openfootball`, `data/wikipedia`, `data/international_results`, `data/history` | CC0 / CC BY-SA local clones and caches | yes |

Conclusion: the local Transfermarkt caches are exhausted; growth must come from sources whose automated use is permitted.

## 5. Access matrix (what is permitted, per source)

Owner permission (2026-12-03: modify Docker, develop global Transfermarkt and Sofascore adapters) is recorded, but it is **not** the
data owner's permission. Checked 2026-12-03:

| Source | Local use | Automated retrieval | Distribution with the game | Evidence | Decision now |
|---|---|---|---|---|---|
| Wikidata | yes | yes, polite (SPARQL endpoint) | yes (CC0) | licence page; earlier HTTP 429 shows a rate limit | live through the shared limiter; stop on any refusal |
| Wikipedia (squads) | yes | yes, polite API use | text CC BY-SA: not shipped; facts used | Wikimedia API etiquette | live through the shared limiter |
| OpenFootball, martj42 | yes | git clone | yes (CC0) | licences | used |
| Transfermarkt | private research cache only | **not confirmed**: terms and robots.txt could not be read (the fetch tool refuses the host); secondhand reports: copyright, "no licence whatsoever", bots blocked | no | `docs/SOURCES_AUDIT_2026-12.md` §8; attempt of 2026-12-03 | **no live collection**; adapters built and run on local data; live only after the owner decides with this evidence |
| Sofascore | packs from permitted exports only | **not confirmed**: robots.txt (read 2026-12-03) does not block `*` except standings and year paths, but the terms pages return 404 (`/terms-of-use`, `corporate.sofascore.com/terms-of-use`, `/legal/terms-of-use`); data is served by a private API with no public licence | no | robots.txt; 404s | **no live collection**; adapter design and pack import only |

robots.txt is not a licence: an allowed path does not grant reuse rights over the data.

## 6. What subphase B can do with this

* Universal discovery as a source-independent pipeline (confederation → association → competitions → seasons → participants → teams →
  players) with Wikidata as the working discovery source and Transfermarkt/Sofascore as gated adapters.
* Season files (`seasons_*`, participants of one dated season) exist for 22 countries only: extend them to all associations through
  the shared limiter (CC0, permitted), stopping at the first refusal.

## 7. What happened in subphases B-F (same day)

* Network run (Wikidata, CC0, through the shared limiter, resumable FDS job `core:wikidata` / `cache-seasons`): 35 of 185 associations
  fetched, then **HTTP 429 (Retry-After 120 s)** twice; the job paused itself, nothing was retried around the refusal. Of the 35, only
  ARE returned dated season participants (34 have no P3450/P1923 season items). Log: `experiments/results/discovery_seasons_2026-12-03.log`.
* The real growth came from data already on disk: 192 cached membership files were ignored for countries without a season file
  (D-048). With chain-root checks (D-047) the real world went from 114 to 161 divisions and from 1,771 to 2,520 clubs.
* Transfermarkt and Sofascore: no live request was made. No adapter is presented as a source of imported data: the clubs and
  players of this stage come from OpenFootball, Wikidata, Wikipedia caches and the existing private Transfermarkt snapshot.
