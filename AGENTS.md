# AGENTS.md — Football Universe

Instructions for coding agents working in this repository.

1. **Design system:** all frontend work must follow `DESIGN.md` (tokens, components, tables, states, accessibility, motion).
   Update `DESIGN.md` in the same commit if a rule must change.
2. Build/test: `.venv\Scripts\python -m pytest` (Python 3.14, NumPy), `cd web; npm run build` (React + TypeScript + Vite).
3. Architecture: simulation core in `src/footballuniverse/` (state tables, systems, competitions/cups engines), data layer in
   `src/footballuniverse/db/` (catalog, providers, real-data import), API in `src/footballuniverse/api/`, browser in `web/`.
4. Determinism: every random draw uses a named RNG stream; reload must equal continuous run (`World.state_hash()`).
5. Data policy: see `CLAUDE.md` (no hidden-attribute leakage, origin labels, no live scraping without approval, no raw data in Git).
6. Make small, logically complete local commits.
