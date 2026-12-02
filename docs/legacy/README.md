# Legacy references
- Git: branch `legacy/football-manager-sandbox`, annotated tag `legacy-v1` (commit `ceda06e`) in `..\FootballGame`; never pushed.
- Backup with SHA-256 manifest: `..\FootballGame_legacy_backup_2026-12-02` (+ `.sha256.json`).
- Audit summary: see `docs/PHASE0_REPORT.md` and `docs/LEGACY_MIGRATION.md` (53 countries, 58 leagues, 825 clubs, 22,310 players; 51 tests pass; 297 s season; save-loss bug).
- Legacy data (`data/generated`, Transfermarkt-derived, rights unresolved) is read in place by `db/importers.py`, never copied here.
