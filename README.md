# Football Universe (working title)

Autonomous global football-industry simulation: 211 associations, 6 confederations, long multi-season history.
Replaces the legacy sandbox in `..\FootballGame` (tag `legacy-v1`, branch `legacy/football-manager-sandbox`; verified backup
`..\FootballGame_legacy_backup_2026-12-02`). No save compatibility with the legacy game.

## Status
Phase 1A (world foundation), 1B (global database), 1C (Football Browser v0) and the first part of 1D (league competitions) implemented. See `docs/PHASE1C_1D_REPORT.md`.

## Run locally (PowerShell)
```powershell
python -m venv .venv --system-site-packages
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m pytest                     # 80 tests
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
.venv\Scriptsu-serve --saves saves --port 8000   # open http://127.0.0.1:8000
```
Create a world (tiny/small/medium/large + seed) on the first page, advance time, browse, save/load.

## Layout
- `src/footballuniverse/` core: `ids`, `rng`, `calendar`, `events`, `commands`, `state`, `systems`, `sim`, `persistence`, `invariants`, `runner`
- `src/footballuniverse/db/` Phase 1B: `refdata`, `model`, `catalog`, `generator`, `providers`, `matching`, `attributes`, `importers`, `loader`
- `src/footballuniverse/api/` Phase 1C: `queries` (visibility layer, server-side paging), `app` (FastAPI); `web/` React + TypeScript SPA
- `src/footballuniverse/competitions.py`, `calendars.py`, `competition_checks.py` Phase 1D league engine
- `tests/` pytest; `docs/` design and decisions; `experiments/phase05/` benchmark code (not game logic)
