# NEXT_SESSION — start here

Football Universe = simulation FOUNDATION, not a finished game. Repo: `C:\Users\DESKTOP 4\source\repos\FootballUniverse`, branch `master`, remote `origin` (GitHub artursuskevits/FootballUniverse). **Push only when the user permits** (they allowed it explicitly on 2026-12-02 for 389bb13, 5bab565 and the final commit of that day).
Run tests: `.venv\Scripts\python.exe -m pytest tests -q` (several minutes: run in the background, log to a file). Frontend: `cd web && npm run build`. Plain `python` lacks numpy/pytest: always use `.venv`.
Tool quirk: bash heredocs containing apostrophes fail; write files with the Write tool.
Read first: `CLAUDE.md`, `docs/DECISIONS.md` (D-028..D-032), `docs/PHASE2_PROGRESS.md`, `docs/WORLD_FOOTBALL_AUDIT.md`, `docs/ROADMAP.md`.

## Standing rules (from the user)
Free/offline only, local AI; no live scraping of Transfermarkt/Sofascore without explicit approval (cache-first); hidden attributes (true ability/potential) never exposed via API/UI; no fake data for unimplemented mechanics; synthetic approximations are labelled; do not delete saves/data; no full transfer system yet; never tune formulas for one seed; "unknown is not absent" (missing data != missing competition/club); keep registration / pyramid / international-qualification right separate.

## State (implemented and tested)
Core SoA world, event log, snapshots (SCHEMA 4), knockout/cup engine with per-competition format snapshot, calendar conflict resolution (international windows = blackout), continental club tournaments (synthetic formats), national teams (`nations.py`: Elo, call-ups, qualifiers, World Cup 48, continental championships), regulations as versioned data (`regulations_v2.json`, snapshot in `w.meta`), real/hybrid/synthetic modes, individual player profile import (exact birth dates, 2nd citizenships, foot, height), API + Football Browser pages (national teams, groups, brackets, club coverage box).

**Liechtenstein fix:** LIE has NO league but SEVEN clubs (FC Vaduz, Balzers, Triesen, Schaan, Ruggell, Triesenberg, USV Eschen/Mauren; source UEFA page, footer dated 2023-07-26). `db/registry.py` creates them in hybrid/real. Swiss divisions are missing from the dataset, so they have `comp_id=0`, are reported as `incomplete_coverage` in `w.meta["club_registry_coverage"]` and in the club profile API/UI, and play the LIE cup (cup entry = registration, not league membership). League-based European places go only to clubs registered with the organising association.

**Real import:** the 4 formerly skipped clubs (FC Pas de la Casa, Zaria Balti, CSF Speranta Nisporeni, Academia Chisinau; only 8-9 scraped players) are now kept and topped up with labelled `synthetic:squad-topup` players. 194 raw-only players belong to 9 TM clubs absent from the club list (names unknown offline) and stay out; 44 filler rows are not real. Raw merge takes the newest `updatedAt` when several files list a player (2463 such players).

## Known issues / temporary solutions
- Regression found and fixed: `api/queries.py::bracket` header was lost in commit b3703f6 (was on GitHub for a while).
- Real-mode ability/potential are ESTIMATED from market value (labelled); provenance of market values/contracts (scraped vs computed by the old engine) NOT yet verified.
- Synthetic formats for continental/NT competitions; real UEFA/CAF/AFC/CONMEBOL/CONCACAF/OFC regulations not implemented; Apertura/Clausura and Russia's exclusion not supported.
- National teams: no fatigue/injuries/suspensions (needs match-sim upgrade); simplified binding rule (not FIFA's full rules).
- Liechtenstein: cup-winner European qualification is an engine assumption NOT confirmed by the source; Swiss lower divisions absent -> clubs unplaced; reputation 30 and squads are approximations.
- Synthetic mode still gives LIE a league (documented fiction).
- Audit of the 211 associations is a scaffold (`docs/WORLD_FOOTBALL_AUDIT.md`); other special cases (FC Andorra, Welsh clubs, Derry City, NZ clubs in A-League, Canadian clubs in MLS) are only listed in regulations data, not exercised with real data. The audit for other "similar wrong assumptions" was partial (cup entrants and continental ranking fixed; not exhaustively searched).
- Matches table grows ~200k rows/year at 348k players; no history archive yet.
- No automated API test yet for the club `coverage` field.

## Simulation results (`experiments/longrun.py`, `experiments/results/`)
Only `small_100y_seed1.json` exists: 100 seasons, seed 1, 485 s, invariants and competition consistency clean; code ~ commit 389bb13 (no version stamp at that time, see `.version.json`; the stamp was added later). Observed: league goals/match 2.78 -> 2.71, home win 0.456, draw 0.25, mean age ~25.3, active players stable ~42k. **Top-club title share falls 0.57 (y5) -> 0.28 (y100) and distinct champions per season 0.55 -> 0.06; Elo spread 133 -> 73**: needs analysis (too much parity or metric artefact?); do not tune on one seed. NOT run: other seeds, medium 30y, large 10y. Earlier: large world, 3 years, 43-52 s/year, 36 continental tournaments finished.

## Next steps (priority order)
1. Multi-seed long runs in background: `.venv\Scripts\python.exe experiments\longrun.py <scale> <years> <seed> experiments\results\<name>.json` (small seeds 2,3 x100y; medium 30y; large 10y); analyse the title-concentration trend.
2. Finish the "similar assumptions" audit (code treating comp_id==0 or league membership as existence); add the API test for `coverage`.
3. Provenance of market values/contracts; coverage report for all 211 associations (real vs synthetic).
4. Real competition formats per confederation as per-edition configs; FIFA Club World Cup.
5. FM-style attributes 1-20, positions, foot; match-sim upgrade (rotation, subs, fatigue, injuries, cards); youth/reserve teams; history archive.
6. Browser pages: coefficients, match reports, coach profiles, comparison, configurable columns, saved filters, charts, youth pages (check 1440x900, save screenshots in `docs/screenshots`).
