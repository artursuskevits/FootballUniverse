import json

import pytest

from footballuniverse import continental, regulations
from footballuniverse.db import openfootball as of
from footballuniverse.db import realdata
from footballuniverse.db import wikidata as wd
from footballuniverse.db.generator import generate_world
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants

E = "http://www.wikidata.org/entity/"


def srow(club, league, season, start, above=None, below=None, label=None, dissolved=None, slabel=None):
    r = {"club": E + club, "clubLabel": label or club, "league": E + league, "leagueLabel": league, "season": E + season, "seasonLabel": slabel or season, "start": start + "T00:00:00Z"}
    if above:
        r["above"] = E + above
    if below:
        r["below"] = E + below
    if dissolved:
        r["dissolved"] = dissolved + "T00:00:00Z"
    return r


def write_seasons(d, iso, rows):
    (d / f"seasons_{iso}.json").write_text(json.dumps({"schema": 2, "iso": iso, "retrieved": "2026-12-03", "rows": rows}), encoding="utf-8")


def mrow(club, league, above=None, below=None, label=None):
    r = {"club": E + club, "clubLabel": label or club, "league": E + league, "leagueLabel": league}
    if above:
        r["above"] = E + above
    if below:
        r["below"] = E + below
    return r


def test_tier_chain_works_in_both_directions_and_never_guesses():
    rows = [srow("C1", "L1", "S1", "2025-08-01", below="OLD"), srow("C2", "L2", "S2", "2025-08-01", above="L1", below="L3"), srow("C3", "L3", "S3", "2025-08-01", above="L2"),
            srow("W1", "WOMEN", "S4", "2025-08-01")]
    lg = wd.parse({"rows": rows})
    # L1 has no 'above' and is listed as the league above L2 -> tier 1 even though its own 'below' points outside the country data
    assert (lg["L1"].tier, lg["L2"].tier, lg["L3"].tier) == (1, 2, 3) and lg["WOMEN"].tier is None


def test_one_season_is_used_never_a_union_and_future_seasons_are_ignored():
    rows = [srow(f"A{i}", "L1", "S25", "2025-08-01", label=f"Alpha {i}") for i in range(8)]
    rows += [srow("OLDONLY", "L1", "S23", "2023-08-01"), srow("FUT", "L1", "S27", "2026-11-01", label="Future FC")]
    rows += [srow(f"A{i}", "L1", "S23", "2023-08-01") for i in range(3)]
    L = wd.parse({"rows": rows})["L1"]
    S, stale = L.season_as_of("2026-07-01")
    assert S.qid == "S25" and stale is None and len(S.clubs) == 8 and "OLDONLY" not in S.clubs and "FUT" not in S.clubs
    S2, stale2 = L.season_as_of("2029-07-01")
    assert stale2 and "began" in stale2                                              # newest data is old for that world date: reported stale, not silently used


def test_membership_is_only_a_labelled_fallback_for_leagues_without_season_participants():
    seasons = [srow(f"A{i}", "L1", "S25", "2025-08-01", below="L2") for i in range(8)]
    members = [mrow(f"B{i}", "L2", above="L1") for i in range(7)] + [mrow(f"X{i}", "L1") for i in range(30)]       # L1 membership (30!) must NOT replace its season list
    lg = wd.parse({"rows": seasons}, {"retrieved": "2026-12-03", "rows": members})
    assert len(lg["L1"].seasons) == 1 and len(lg["L1"].season_as_of("2026-07-01")[0].clubs) == 8
    S, _ = lg["L2"].season_as_of("2026-07-01")
    assert S.qid == "membership" and "not season-verified" in S.label and lg["L2"].tier == 2


def _world_with_cache(tmp_path, rows, iso="KOR", exclude=("KOR",), membership=None):
    w, cat = generate_world("tiny", seed=3, exclude_assoc_codes=set(exclude))
    write_seasons(tmp_path, iso, rows)
    if membership is not None:
        (tmp_path / f"clubs_{iso}.json").write_text(json.dumps({"retrieved": "2026-12-03", "rows": membership}), encoding="utf-8")
    return w, cat


def test_import_is_offline_deterministic_and_counts_dissolved_reserve_and_duplicates(tmp_path):
    rows = []
    for t, n in ((1, 8), (2, 8)):
        for i in range(n):
            rows.append(srow(f"K{t}{i}", f"LG{t}", f"S{t}", "2025-08-01", above=f"LG{t - 1}" if t > 1 else None, below=f"LG{t + 1}" if t < 2 else "LG3", label=f"Club {t}-{i}"))
    rows += [srow("DEAD", "LG1", "S1", "2025-08-01", below="LG2", dissolved="2024-01-01", label="Dead FC"), srow("RES", "LG1", "S1", "2025-08-01", below="LG2", label="Club 1-0 II"),
             srow("RES2", "LG2", "S2", "2025-08-01", above="LG1", label="Jong Club 1-1")]
    w, cat = _world_with_cache(tmp_path, rows)
    r1 = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["KOR"], as_of="2026-07-01")
    assert r1.divisions == 2 and r1.clubs == 16
    assert r1.dissolved_clubs == 1 and r1.reserve_clubs == 2                          # historical and reserve teams are counted, not imported as clubs
    names = {r[0] for r in cat.conn.execute("SELECT name FROM clubs WHERE origin LIKE 'wikidata:%'")}
    assert "Dead FC" not in names and "Club 1-0 II" not in names and len(names) == 16
    r2 = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["KOR"], as_of="2026-07-01")        # re-import: nothing duplicated
    assert r2.clubs == 0 and r2.divisions == 0


def test_large_dated_table_stays_one_table_when_the_calendar_holds_it(tmp_path):
    """D-047 (requirement change of 2026-12-03, "no artificial splitting of a real league"; replaces the D-043 expectation of
    2 groups): a DATED season of 40 clubs whose double round robin fits the season window is ONE table, with no invented format."""
    rows = [srow(f"A{i}", "BIG", "S1", "2025-08-01", below="X", label=f"Big {i}") for i in range(40)]
    rows += [srow(f"B{i}", "X", "S2", "2025-08-01", above="BIG", label=f"Low {i}") for i in range(10)]
    w, cat = _world_with_cache(tmp_path, rows)
    r = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["KOR"], as_of="2026-07-01")
    assert r.multi_group_divisions == [] and r.large_tables_simulated == [("KOR", "BIG", 1, 40, 1)]
    comp = {n: c for n, c in cat.conn.execute("SELECT name, competition_id FROM clubs WHERE origin LIKE 'wikidata:%'")}
    assert comp["Big 3"] is not None and comp["Big 3"] == comp["Big 39"] and r.divisions == 2
    assert comp["Big 3"] not in r.formats                                            # no synthetic group format invented


def test_dated_table_too_large_for_the_calendar_is_grouped_and_labelled(tmp_path):
    """Groups only when one table cannot fit the season window; the split is then a labelled SYNTHETIC format."""
    n = 80
    rows = [srow(f"A{i}", "BIG", "S1", "2025-08-01", below="X", label=f"Big {i}") for i in range(n)]
    rows += [srow(f"B{i}", "X", "S2", "2025-08-01", above="BIG", label=f"Low {i}") for i in range(10)]
    w, cat = _world_with_cache(tmp_path, rows)
    r = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["KOR"], as_of="2026-07-01")
    ((code, name, tier, size, groups),) = r.large_tables_simulated
    assert size == n and groups > 1
    comp = {nm: c for nm, c in cat.conn.execute("SELECT name, competition_id FROM clubs WHERE origin LIKE 'wikidata:%'")}
    (spec,) = [f for c, f in r.formats.items() if c == comp["Big 3"]]
    assert spec["status"] == "SYNTHETIC" and "format UNKNOWN" in spec["origin"] and spec["stages"][0]["groups"] == groups


def test_oversize_undated_membership_stays_out_as_data_quality(tmp_path):
    rows = [srow(f"A{i}", "L1", "S1", "2025-08-01", below="BIG", label=f"Top {i}") for i in range(10)]
    memb = [mrow(f"M{i}", "BIG", above="L1", label=f"Big {i}") for i in range(40)]
    w, cat = _world_with_cache(tmp_path, rows, membership=memb)
    r = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["KOR"], as_of="2026-07-01")
    assert r.divisions == 1 and r.large_tables_simulated == []
    assert [(x[1], x[2]) for x in r.unplaced_leagues] == [("BIG", 40)] and "undated" in r.unplaced_leagues[0][3]
    comp = {n: c for n, c in cat.conn.execute("SELECT name, competition_id FROM clubs WHERE origin LIKE 'wikidata:%'")}
    assert comp.get("Big 3") is None                                                  # undated P118 list: no table is invented


def test_unchained_leagues_are_reported_with_a_reason_and_not_placed(tmp_path):
    rows = [srow(f"A{i}", "L1", "S1", "2025-08-01", below="L2", label=f"Top {i}") for i in range(8)]
    rows += [srow(f"W{i}", "Women Premier League", "S2", "2025-08-01", label=f"W {i}") for i in range(8)]
    rows += [srow(f"C{i}", "Some Cup", "S3", "2025-08-01", label=f"Cup {i}") for i in range(8)]
    w, cat = _world_with_cache(tmp_path, rows)
    r = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["KOR"], as_of="2026-07-01")
    why = {x[1]: x[3] for x in r.unplaced_leagues}
    assert "women" in why["Women Premier League"] and "cup" in why["Some Cup"] and r.divisions == 1


def test_association_without_national_league_gets_no_wikidata_league(tmp_path):
    rows = [srow(f"S{i}", "SwissSuper", "S1", "2025-08-01", below="X", label=f"Swiss {i}") for i in range(10)]
    w, cat = _world_with_cache(tmp_path, rows, iso="LIE", exclude=("LIE",))
    r = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["LIE"], as_of="2026-07-01")
    assert r.divisions == 0 and r.clubs == 0 and "LIE" in r.skipped_no_national_league


def test_iso_map_covers_the_reference_list_and_is_unambiguous():
    from footballuniverse.db import refdata
    assert len(wd.ISO_TO_FIFA) >= 200 and wd.ISO_TO_FIFA["JPN"] == "JPN" and wd.ISO_TO_FIFA["CHE"] == "SUI" and wd.ISO_TO_FIFA["ZAF"] == "RSA"
    codes = {c for _, c, _ in refdata.associations_full()}
    assert set(wd.ISO_TO_FIFA.values()) <= codes                                      # every mapped code is a real association of the engine


def test_cross_pyramid_qualification_rule_is_data_not_a_hard_coded_requirement():
    reg = regulations.load()
    assert regulations.cross_pyramid_route(reg, "WAL") == "host_pyramid"
    assert regulations.cross_pyramid_route(reg, "LIE") == "own_association"
    assert regulations.cross_pyramid_route(reg, "ZZZ") == "own_association"
    assert ("WAL", "Swansea City", "ENG") in regulations.registered_cross_pyramid(reg)


def test_host_places_go_to_foreign_registered_clubs_only_when_the_rule_says_so():
    w, _ = generate_world("small", seed=11)
    at, cl, ct = w.tables["assocs"], w.tables["clubs"], w.tables["comps"]
    code = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}
    byc = {v: k for k, v in code.items()}
    host = max(code, key=lambda a: sum(1 for i in range(ct.n) if int(ct.cols["assoc_id"][i]) == a and ct.cols["kind"][i] == 0))
    top = [int(ct.id[i]) for i in range(ct.n) if int(ct.cols["assoc_id"][i]) == host and ct.cols["kind"][i] == 0 and ct.cols["tier"][i] == 1][0]
    club = int(cl.ids()[cl.col("comp_id") == top][0])
    cl.cols["assoc_id"][cl.row(club)] = byc["WAL"]
    assert club in continental._ranked_clubs(w, host).tolist()
    cl.cols["assoc_id"][cl.row(club)] = byc["LIE"]
    assert club not in continental._ranked_clubs(w, host).tolist()


def test_real_world_with_wikidata_is_offline_labelled_consistent_and_free_of_reserve_clubs():
    if not (realdata.available() and of.available() and any(wd.default_dir().glob("seasons_*.json"))):
        pytest.skip("local caches not available")
    w, cat, rep = create_world("real", "small", 4)
    x = rep["wikidata"]
    assert x["divisions"] >= 5 and x["clubs"] >= 100 and x["licence"].startswith("CC0") and x["as_of"] == "2026-07-01"
    at, cl = w.tables["assocs"], w.tables["clubs"]
    code = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}
    assert not any(c == "LIE" for c in {code[int(a)] for a in w.tables["comps"].col("assoc_id") if int(a)})
    keys = [(int(a), of.core(n)) for a, n in zip(cl.col("assoc_id"), cl.str_cols["name"])]
    assert len(keys) == len(set(keys))                                                # no duplicate clubs across OpenFootball/Wikidata/legacy
    imported = [r[0] for r in cat.conn.execute("SELECT name FROM clubs WHERE origin LIKE 'openfootball:%' OR origin LIKE 'wikidata:%'")]
    assert imported and not [n for n in imported if of.is_reserve(n)], "reserve teams must not be imported as clubs (legacy Transfermarkt B-teams are separate legacy data)"
    assert check_invariants(w) == []


def test_mojibake_is_repaired_and_lost_characters_take_the_clean_label_of_the_same_entity():
    st = {}
    rows = [dict(srow("C1", "L1", "S1", "2025-08-01"), clubLabel="FC ZÃ¼rich", leagueLabel="Primera DivisiÃ³n"),
            dict(srow("C2", "L1", "S1", "2025-08-01"), clubLabel="F�tbol Club"), dict(srow("C2", "L2", "S2", "2025-08-01"), clubLabel="Fútbol Club"),
            dict(srow("C3", "L1", "S1", "2025-08-01"), clubLabel="S�o Bento")]
    out = wd.clean_rows(rows, st)
    assert out[0]["clubLabel"] == "FC Zürich" and out[0]["leagueLabel"] == "Primera División" and out[1]["clubLabel"] == "Fútbol Club"
    assert wd.repair_text("São Paulo") == "São Paulo" and wd.repair_text("Ñuñoa") == "Ñuñoa"            # correct text is never touched
    assert st["labels_repaired"] == 2 and st["lost_characters_restored_from_other_row"] == 1 and st["labels_with_lost_characters"] == 1


def test_leagues_of_other_sports_never_claim_a_football_tier():
    rows = [mrow(f"F{i}", "Primera Division", below="B") for i in range(8)] + [mrow(f"F{i}", "Liga Nacional de Basquet", below="BB") for i in range(8)]
    rows += [mrow(f"F{i}", "B", above="Primera Division") for i in range(8, 16)] + [mrow(f"F{i}", "BB", above="Liga Nacional de Basquet") for i in range(8)]
    lg = wd.parse({"rows": []}, {"retrieved": "2026-12-03", "rows": rows})
    assert lg["Primera Division"].tier == 1 and lg["B"].tier == 2
    assert lg["Liga Nacional de Basquet"].excluded and "another sport" in lg["Liga Nacional de Basquet"].excluded and lg["Liga Nacional de Basquet"].tier is None


def test_one_national_chain_regional_roots_stay_unplaced_and_parallel_groups_are_not_one_division():
    rows = [srow(f"J{i}", "J1", "SJ1", "2025-02-01", below="J2") for i in range(10)] + [srow(f"K{i}", "J2", "SJ2", "2025-02-01", above="J1") for i in range(10)]
    memb = [mrow(f"R{i}", "KANTO", below="KANTO2") for i in range(10)] + [mrow(f"N{i}", "KANTO2", above="KANTO") for i in range(6)]
    memb += [mrow(f"T{i}", "TOHOKU", above="J2") for i in range(8)] + [mrow(f"S{i}", "SHIKOKU", above="J2") for i in range(6)]
    memb += [mrow("X", "J2", above="J1")]                                                # J2 also has (undated) membership: dated season must win
    lg = wd.parse({"rows": rows}, {"retrieved": "2026-12-03", "rows": memb})
    assert (lg["J1"].tier, lg["J2"].tier, lg["TOHOKU"].tier, lg["SHIKOKU"].tier) == (1, 2, 3, 3)
    assert lg["KANTO"].tier is None and lg["KANTO2"].tier is None and "not linked to the national top division" in lg["KANTO"].chain_note


def test_import_parallel_regional_groups_get_no_division_and_dated_seasons_beat_membership(tmp_path):
    rows = [srow(f"J{i}", "J1", "SJ1", "2025-02-01", below="J2", label=f"Jay {i}") for i in range(10)]
    rows += [srow(f"K{i}", "J2", "SJ2", "2025-02-01", above="J1", label=f"Kay {i}") for i in range(10)]
    memb = [mrow(f"T{i}", "TOHOKU", above="J2", label=f"Toho {i}") for i in range(8)] + [mrow(f"S{i}", "SHIKOKU", above="J2", label=f"Shik {i}") for i in range(6)]
    memb += [mrow(f"Z{i}", "J2B", above="J1", label=f"Zed {i}") for i in range(12)]          # undated rival claim on tier 2
    w, cat = _world_with_cache(tmp_path, rows, membership=memb)
    r = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["KOR"], as_of="2026-07-01")
    comps = {n for (n,) in cat.conn.execute("SELECT name FROM competitions WHERE origin LIKE 'wikidata:%'")}
    # D-043 (requirement change): parallel regional groups of one level are simulated as separate divisions with a region
    assert comps == {"J1", "J2", "TOHOKU", "SHIKOKU"}                                  # J2 (dated 2025 season) kept over the undated 12-club claim
    assert r.regional_groups == [] and sorted(x[1] for x in r.regional_groups_simulated) == ["SHIKOKU", "TOHOKU"] and r.divisions == 4
    assert {x[2] for x in r.regional_groups_simulated} == {3}
    comp = {n: c for n, c in cat.conn.execute("SELECT name, competition_id FROM clubs WHERE origin LIKE 'wikidata:%'")}
    assert comp["Toho 1"] is not None and comp["Shik 1"] is not None and comp["Toho 1"] != comp["Shik 1"] and comp["Kay 1"] is not None
    assert comp.get("Zed 1") is None
    assert len(set(r.club_regions.values())) == 2


def test_covered_codes_refuses_a_chain_whose_root_is_named_as_a_lower_division(tmp_path):
    # El Salvador 2026-12-04: once a seasons file existed, a chain starting at 'Tercera Division' counted as covered, so hybrid mode
    # neither imported the country (the import refuses that root) nor filled it synthetically: the association had no clubs at all
    def chain(top):
        return ([srow(f"T{i}", top, "S1", "2025-08-01", below="NEXT") for i in range(12)]
                + [srow(f"N{i}", "NEXT", "S2", "2025-08-01", above=top) for i in range(12)])
    write_seasons(tmp_path, "SLV", chain("Tercera Division de El Salvador"))
    assert "SLV" not in wd.covered_codes(tmp_path)
    write_seasons(tmp_path, "SLV", chain("Primera Division de El Salvador"))          # same data with a top-division name: covered
    assert "SLV" in wd.covered_codes(tmp_path)
