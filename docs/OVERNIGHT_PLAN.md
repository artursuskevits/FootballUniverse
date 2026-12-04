# Overnight Global Football Database Expansion — plan and checkpoint (started 2026-12-03 17:25)

**FINISHED 2026-12-04 07:07: the importer ended by itself (queue exhausted). Nothing is running. Final snapshot 09:26 (all 16,285 answers) integrated; closing audit in the report. To resume later: `tm_runner start --live --tos-acknowledged` (rediscovery re-queues anything new).**

A new Claude session reads THIS file first, then `NEXT_SESSION.md`. Never start a second importer: check `status` first.

## Independent processes (run without any Claude session)
| What | Command (PowerShell, repo root) | State / logs |
|---|---|---|
| Transfermarkt importer (`db/tm_runner.py`, live, 1 req / 3 s) | `.venv\Scripts\python.exe -m footballuniverse.db.tm_runner status` | `data/fds/tm_checkpoint.json` (machine readable), `tm_runner.log` (journal), `tm_import.log` (every request), `tm_runner.out` |
| start (refuses if one runs; lock `data/fds/tm_runner.lock`) | `.venv\Scripts\python.exe -m footballuniverse.db.tm_runner start --live --tos-acknowledged` | live answers: `data/tm_live/raw/` (separate from the fixed legacy cache) |
| stop after the current request | `.venv\Scripts\python.exe -m footballuniverse.db.tm_runner stop` | |
| after a local parser fix: failed 500s back to pending | `.venv\Scripts\python.exe -m footballuniverse.db.tm_runner retry-failed` | never for refusals |
| Docker | `docker ps` → `footballgame-transfermarkt-api` on 127.0.0.1:8002 | patched (D-051); original image `:bee4c49-original-backup`, `:latest` untouched; rebuild patch: `docker build -t footballgame-transfermarkt-api:bee4c49-patched services/transfermarkt-api-patch` |

Queue priorities: 0 competition participant lists → 1 club profiles (league, tier, country) → 2 squads. Re-discovery every 300 tasks
(new leagues found in profiles and lists are queued automatically). Refusal 403/429/503 → wait Retry-After (≤ 3 h), stop after 4.

## Integration into the world (pinned snapshots, never the files being written)
1. `.venv\Scripts\python.exe -m footballuniverse.db.tm_world snapshot` — freezes the live cache (sha256 per file) → `data/tm_live/snapshots/latest.json`.
2. Every real world build (`create_world("real")`) imports the pinned snapshot (`db/tm_world.py`): new divisions from complete participant
   lists, new clubs, real squads, synthetic squads upgraded. Report in `w.meta["transfermarkt_live"]`.
3. Tests never see the live layer (`tests/conftest.py` sets `FU_TM_SNAPSHOT=off`).

## Task status (update as you go)
- [x] Importer v2 (priorities, lock, checkpoints, disk check, cool-down wait, separate live cache) — running.
- [x] Parser fixes reproducible (Dockerfile in `services/transfermarkt-api-patch`): stadium/squad fields optional; competition seasonId fallback.
- [x] tm_world integration + tests.
- [x] (cycles c1..c22 + final 06:50; `experiments/overnight_cycle.py <label>`) Every ~1-2 h: `tm_world snapshot`, build the real world, check integrity/invariants, record metrics (experiments/overnight_metrics.py).
- [x] Full test suite 17:33 run: 318 passed, exit 0; frontend build OK; 1-year sim of the expanded world: 0 violations, 0 invariants (`overnight_sim_1y_c2.json`); hybrid world OK.
- [x] Browser footer attribution "Data: Transfermarkt"; coverage sources list the live snapshot. Panserraikos / AE Larisa merged by TM id.
- [x] (2026-12-04 07:4x: 323 passed, build OK, `docs/screenshots/overnight-*`) Final full test suite + frontend build + Browser screenshots (dark/light, 1440/1024); Browser attribution "Data: Transfermarkt"; coverage page/doc.
- [x] Morning report `docs/OVERNIGHT_DATA_IMPORT_REPORT.md` (before/after, per confederation and association; discovered / downloaded /
      verified / integrated kept apart).
- Not started on purpose: Sofascore live (API key promised after onboarding; no key yet), economy, transfers, international regulations.

Wikidata seasons discovery resumes at most every 30 min (`experiments/wd_resume_loop.sh`, tracked; `data/fds/wd_resume_loop.sh` now only calls it; log `data/fds/wd_resume.log`; stops on status `completed`, fixed 2026-12-04); it pauses itself on 429.

## Baseline before the night (real world, 2026-12-03)
211 associations; 161 simulated real divisions; 2,520 clubs; 25,631 unique real players; 31,970 synthetic players; tests 298 (+ new).
