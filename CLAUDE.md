# CLAUDE.md — Football Universe

- **Frontend rule:** every change under `web/` must conform to `DESIGN.md` (tokens in `web/src/tokens.css`, shared components in
  `web/src/ui.tsx`). No raw hex colours or one-off paddings in components; dense, calm, dark-first; no decorative gradients or
  marketing blocks. Verify UI changes in a real browser (dark and light, 1440x900 and 1024x768) and keep before/after screenshots
  in `docs/screenshots/`.
- Hidden attributes (true ability, potential) must never reach the API, filters, sorting or UI.
- Never present synthetic or estimated data as real; label origin. Do not fake data for unimplemented mechanics.
- Imported real data stays outside Git (`data/`, caches, saves). No live requests to Transfermarkt/Sofascore without explicit
  owner approval (terms restrict automated collection); the importer is offline/cache-first.
- Tests: `.venv\Scripts\python -m pytest`; frontend build: `cd web; npm run build`.
