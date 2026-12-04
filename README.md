# Football Universe (working title)

Autonomous global football-industry simulation: 211 associations, 6 confederations, long multi-season history.
Replaces the legacy sandbox in `..\FootballGame` (tag `legacy-v1`, branch `legacy/football-manager-sandbox`; verified backup
`..\FootballGame_legacy_backup_2026-12-02`). No save compatibility with the legacy game.

## Status
Stage 1 (foundation). World, global database, Football Browser, league/cup/continental/national-team competitions and the Universal
Competition Engine A-D (formats as data, pyramids, 10 pilot national regulations, all PARTIAL) are implemented. Current state and
limits: `NEXT_SESSION.md`; engine: `docs/COMPETITION_ENGINE.md`; history of sessions: `docs/DEV_JOURNAL.md`.

## Run locally (PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e .[api,dev]   # numpy; fastapi + uvicorn (Browser); pytest + httpx (tests)
.venv\Scripts\python scripts\test.py smoke          # 5 s; fast = unit tests 1 min; full = 8.5 min (4.5 with -- -n 6 --dist loadfile); docs/TESTING.md
.venv\Scripts\fu-run --root worlds\demo --new --seed 1 --clubs 200 --years 10
.venv\Scripts\fu-run --root worlds\demo --years 5  # resume the saved world
```
Generate a global synthetic world (all 211 associations):
```python
from footballuniverse.db.generator import generate_world
world, catalog = generate_world("large", seed=1)   # 12k clubs, ~348k persons, ~2 s
assert catalog.integrity_check() == []
```

Football Browser (FastAPI + React):
```powershell
cd web; npm install; npm run build; cd ..          # once (needs Node)
.venv\Scripts\fu-serve --saves saves --port 8000   # open http://127.0.0.1:8000
```
Create a world (tiny/small/medium/large + seed) on the first page, advance time, browse, save/load.

## Data sources and attribution
Data: [Transfermarkt](https://www.transfermarkt.com) (club, squad and player data; non-commercial use with the owner-confirmed permission of
2026-12-02, attribution required, no redistribution), Wikidata (CC0), Wikipedia (CC BY-SA, squads, not redistributed), OpenFootball (CC0).
Imported data (Transfermarkt live cache and snapshots, legacy caches, SQLite state) stays local and is never committed; the Browser
footer and every imported record's provenance carry the attribution. Market values are listed values, never transfer fees; abilities
derived from them are ESTIMATED; synthetic data is labelled.

## Layout
- `src/footballuniverse/` core: `ids`, `rng`, `calendar`, `events`, `commands`, `state`, `systems`, `sim`, `persistence`, `invariants`, `runner`
- `src/footballuniverse/db/` Phase 1B: `refdata`, `model`, `catalog`, `generator`, `providers`, `matching`, `attributes`, `importers`, `loader`
- `src/footballuniverse/api/` Phase 1C: `queries` (visibility layer, server-side paging), `app` (FastAPI); `web/` React + TypeScript SPA
- `src/footballuniverse/competitions.py`, `calendars.py`, `schedule.py`, `competition_checks.py` league/cup runtime and calendar
- `src/footballuniverse/formats.py`, `stages.py`, `tables.py`, `pyramid.py`, `orgs.py`, `realformats.py` (+ `data/competition_formats_v1.json`)
  Universal Competition Engine: formats, stages, tie-breaks, pyramids, organisations, real pilot regulations
- `src/footballuniverse/nations.py`, `continental.py`, `cups.py` national teams, continental club tournaments, cups
- `tests/` pytest; `docs/` design and decisions; `experiments/phase05/` benchmark code (not game logic)
