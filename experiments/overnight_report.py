"""Morning report of the overnight expansion: docs/OVERNIGHT_DATA_IMPORT_REPORT.md from measured files only.

Inputs: experiments/results/coverage_metrics_overnight_before.json and _overnight_after.json (coverage_metrics.py), the newest
experiments/results/overnight_cycle_*.json (overnight_cycle.py), data/fds/tm_checkpoint.json (importer), the discovery file and the
importer queue. Usage: .venv/Scripts/python.exe experiments/overnight_report.py [tests_line] [build_line]
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "experiments" / "results"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else None


def fmt(v):
    return f"{v:,}" if isinstance(v, int) else ("—" if v is None else str(v))


def main(tests_line="(see NEXT_SESSION.md)", build_line="(see NEXT_SESSION.md)"):
    b = load(RES / "coverage_metrics_overnight_before.json")
    a = load(RES / "coverage_metrics_overnight_after.json")
    cycles = sorted(RES.glob("overnight_cycle_*.json"), key=lambda f: f.stat().st_mtime)
    cyc = load(cycles[-1]) if cycles else None
    cp = load(ROOT / "data" / "fds" / "tm_checkpoint.json") or {}
    q = {}
    qf = ROOT / "data" / "fds" / "tm_import_queue.sqlite"
    if qf.exists():
        con = sqlite3.connect(str(qf))
        q = {"by_status": dict(con.execute("SELECT status, COUNT(*) FROM tasks GROUP BY status").fetchall()),
             "done_by_kind": dict(con.execute("SELECT CASE WHEN path LIKE '/competitions/%' THEN 'competition lists' WHEN path LIKE '%/profile' "
                                              "THEN 'club profiles' ELSE 'squads' END, COUNT(*) FROM tasks WHERE status='done' GROUP BY 1").fetchall())}
    live = ROOT / "data" / "tm_live" / "raw"
    files = list(live.glob("*.json")) if live.exists() else []
    players = set()
    squads = comps = profiles = 0
    for f in files:
        if "__players" in f.name:
            squads += 1
            try:
                players.update(str(p.get("id")) for p in json.loads(f.read_text(encoding="utf-8")).get("players", []))
            except ValueError:
                pass
        elif "__profile" in f.name:
            profiles += 1
        elif f.name.startswith("competitions__"):
            comps += 1
    L = ["# Overnight Global Football Database Expansion — report", "",
         f"Measured files only (`experiments/results/`, `data/fds/`). Tests: {tests_line}. Frontend build: {build_line}.", "",
         "Vocabulary: **discovered** = known to exist (ids, profiles, participant lists); **downloaded** = answer stored in the live cache;",
         "**verified** = passed the integration rules (complete participant list, tier, identity by id) and the integrity/invariant checks;",
         "**integrated** = present in the simulated world (a discovered club is NOT a simulated club).", "",
         "## Importer (Transfermarkt, live, 1 request / 3 s, owner-confirmed permission)", ""]
    L += [f"- started {cp.get('started')}, last checkpoint {cp.get('time')}, last OK request {cp.get('last_ok')}",
          f"- requests this run: processed {fmt(cp.get('processed'))}, OK {fmt(cp.get('ok'))}, failed {fmt(cp.get('failed'))} "
          f"(parser/network errors {fmt(cp.get('parser_or_network_errors'))}), source refusals {fmt(cp.get('refusals'))}, stopped: {cp.get('stopped')}",
          f"- queue: {q.get('by_status')}; done by kind: {q.get('done_by_kind')}",
          f"- downloaded (live cache): {len(files):,} answers = {comps:,} competition lists, {profiles:,} club profiles, {squads:,} squads with "
          f"{len(players):,} distinct players; {round(sum(f.stat().st_size for f in files) / 2 ** 20, 1)} MB",
          f"- discovered (last re-discovery): {cp.get('discovery')}", ""]
    if cyc:
        t = cyc.get("transfermarkt_live", {})
        L += ["## Integration of the newest pinned snapshot", "",
              f"- snapshot {cyc['snapshot']['created']} ({cyc['snapshot']['files']:,} files, list sha256 `{cyc['snapshot']['sha256_of_list'][:16]}…`), "
              f"world build {cyc['build_s']} s, integrity issues {len(cyc['integrity'])}, invariant issues {len(cyc['invariants'])}",
              f"- verified + integrated: divisions created {t.get('divisions_created')} (regional groups {t.get('regional_groups')}), clubs created "
              f"{t.get('clubs_created')} ({t.get('clubs_created_without_division')} without a division, real squad only), real players added "
              f"{fmt(t.get('real_players'))}, synthetic squads replaced by real ones {t.get('synthetic_squads_upgraded')}, real squads of new clubs "
              f"{t.get('squads_real')}, new clubs still with a labelled synthetic squad {t.get('squads_synthetic')}",
              f"- not integrated (reasons): {cyc.get('unplaced_reasons')}",
              f"- equivalent to an existing division (no second table): {len(cyc.get('equivalent_divisions') or [])}; "
              f"clubs matched by association + name (review list in the cycle file): {len(cyc.get('name_matches') or [])}; "
              f"persons skipped as same name + birth date as an existing real player: {len(cyc.get('same_name_birth') or [])}", ""]
    # hand-written sections ("## Notes ..." and "## Closing audit ...") of the previous report are kept across regenerations
    out = ROOT / "docs" / "OVERNIGHT_DATA_IMPORT_REPORT.md"
    if out.exists():
        old = out.read_text(encoding="utf-8").split("\n## ")
        L += ["## " + sec.rstrip("\n") + "\n" for sec in old[1:] if sec.startswith(("Notes", "Closing audit"))]
    if b and a:
        keys = ["associations_with_real_league", "associations_with_real_players_in_their_clubs", "associations_with_real_players_by_nationality",
                "competitions_total", "league_divisions", "parallel_divisions_regional_groups", "max_pyramid_depth", "clubs_alive",
                "teams_non_first", "players_total", "real_players_unique", "duplicate_real_players_same_name_and_birth", "catalog_integrity_issues",
                "world_creation_s", "save_size_bytes", "seconds_per_1000_matches", "rss_mb_after_sim", "tm_live_cache_bytes"]
        L += ["## Before / after (real world)", "", "| metric | before | after |", "|---|---:|---:|"]
        L += [f"| {k} | {fmt(b.get(k))} | {fmt(a.get(k))} |" for k in keys]
        L += [f"| squads (real / partly / synthetic) | {b['squads'].get('real')} / {b['squads'].get('partly real')} / {b['squads'].get('synthetic')} | "
              f"{a['squads'].get('real')} / {a['squads'].get('partly real')} / {a['squads'].get('synthetic')} |", ""]
        L += ["## Per confederation", "", "| confed | assocs | with league (b→a) | with real players in clubs (b→a) | divisions (b→a) | clubs (b→a) | real players (b→a) | synthetic (b→a) |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for c in sorted(a["per_confederation"]):
            x, y = b["per_confederation"].get(c, {}), a["per_confederation"][c]
            L.append(f"| {c} | {y['associations']} | {x.get('with_simulated_league', 0)}→{y['with_simulated_league']} | {x.get('with_real_players_in_clubs', 0)}→{y['with_real_players_in_clubs']} | "
                     f"{x.get('divisions', 0)}→{y['divisions']} | {x.get('clubs', 0):,}→{y['clubs']:,} | {x.get('players_real', 0):,}→{y['players_real']:,} | {x.get('players_synthetic', 0):,}→{y['players_synthetic']:,} |")
        L += ["", "## Per association (changed ones first)", "", "| assoc | status after | divisions (b→a) | depth (b→a) | clubs (b→a) | real players (b→a) | completeness after |",
              "|---|---|---:|---:|---:|---:|---:|"]
        rows = []
        for code, y in a["per_association"].items():
            x = b["per_association"].get(code, {})
            changed = any(x.get(k) != y.get(k) for k in ("competitions_simulated", "clubs", "players_real"))
            rows.append((not changed, code, x, y))
        for _, code, x, y in sorted(rows):
            L.append(f"| {code} | {y['status']} | {x.get('competitions_simulated', 0)}→{y['competitions_simulated']} | {x.get('pyramid_depth', 0)}→{y['pyramid_depth']} | "
                     f"{x.get('clubs', 0)}→{y['clubs']} | {x.get('players_real', 0):,}→{y['players_real']:,} | {y['squad_completeness']} |")
    L += ["", "Data: Transfermarkt (transfermarkt.com), Wikidata (CC0), Wikipedia (CC BY-SA), OpenFootball (CC0). Raw data stays out of Git.", ""]
    out.write_text("\n".join(L), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main(*sys.argv[1:3])
