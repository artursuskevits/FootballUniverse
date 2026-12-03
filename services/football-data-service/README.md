# Football Data Service (fork/extension of felipeall/transfermarkt-api, MIT)

`upstream/` is the unchanged upstream application (git submodule pinned to felipeall/transfermarkt-api commit `bee4c49`; after a
fresh clone: `git submodule update --init`). The existing local image `footballgame-transfermarkt-api` and its stopped container
are kept as the backup; nothing was deleted. `fds/` adds, without rewriting upstream:

| Part | What |
|---|---|
| `fds/adapters.py` | independent adapters: **wikidata** (season participants, live, polite, cached), **openfootball** (local CC0 clones), **packs** (user database packs, checksum + licence verified), **transfermarkt** (local cache only), **sofascore** (no live access; packs only) |
| `fds/http.py` | cache-first HTTP, per-adapter live policy; request slots and cool-downs come from the **shared limiter** in the store (one state per source for every process/job using the same SQLite file, survives restarts); 403/429/503 => cool-down for `Retry-After` (seconds or HTTP date; 1 h when absent), CAPTCHA => 24 h; the job pauses, never bypassed |
| `fds/store.py` | SQLite (WAL, autocommit + explicit transactions): `source_state` (shared rate limit / cool-down), response cache, job queue (item-level resume), competitions, deduplicated clubs (country + core name) with every source id and provenance |
| `fds/jobs.py` | discovery/import jobs, restart-safe |
| `fds/api.py` | `/v2/sources` (incl. live rate-limit state), `/v2/competitions/discover`, `/v2/competitions`, `/v2/imports`, `/v2/jobs/{id}`, `/v2/jobs/{id}/resume`, `/v2/cache/stats`, `/v2/reports/coverage`, `/v2/export/clubs` (checksummed pack for the offline simulation) |
| `fds/main.py` | upstream app + v2 router; legacy routes (`/competitions`, `/clubs`, `/players`) stay but are cache-first and **403 unless the owner enables Transfermarkt live access** (`FDS_LIVE_ALLOWED=transfermarkt`) |

The simulation never needs this service: it reads its own catalog/caches offline. The service produces packs the simulation can import.

Run: `docker compose up -d` (port 8003). Tests: `.venv\Scripts\python.exe -m pytest tests/test_fds.py -q`.
