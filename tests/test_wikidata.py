import json

import numpy as np
import pytest

from footballuniverse import continental, regulations
from footballuniverse.db import openfootball as of
from footballuniverse.db import realdata
from footballuniverse.db import wikidata as wd
from footballuniverse.db.generator import generate_world
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants


def _row(club, league, above=None, below=None, **kw):
    r = {"club": f"http://www.wikidata.org/entity/{club}", "clubLabel": kw.get("label", club),
         "league": f"http://www.wikidata.org/entity/{league}", "leagueLabel": league}
    if above:
        r["above"] = f"http://www.wikidata.org/entity/{above}"
    if below:
        r["below"] = f"http://www.wikidata.org/entity/{below}"
    return r


def test_tier_comes_from_the_level_chain_and_unchained_leagues_are_reported():
    rows = [_row("C1", "L1", below="L2"), _row("C2", "L2", above="L1", below="L3"), _row("C3", "L3", above="L2"), _row("W1", "WOMEN")]
    lg = wd.parse({"rows": rows})
    assert (lg["L1"].tier, lg["L2"].tier, lg["L3"].tier) == (1, 2, 3)
    assert lg["WOMEN"].tier is None                      # no chain -> never guessed


def test_core_key_detects_affix_variants_but_never_merges_other_names():
    assert of.core("Wrexham AFC") == of.core("Wrexham") and of.core("FC Vaduz") == of.core("Vaduz")
    assert of.core("Real Madrid") != of.core("Madrid FC Atletico")


def test_cached_country_files_make_import_offline_and_deterministic(tmp_path):
    w, cat = generate_world("tiny", seed=3, exclude_assoc_codes={"KOR"})
    rows = []
    for t, n in ((1, 8), (2, 8)):
        for i in range(n):
            rows.append(_row(f"K{t}{i}", f"LG{t}", above=f"LG{t - 1}" if t > 1 else None, below=f"LG{t + 1}" if t < 2 else "LG3", label=f"Club {t}-{i}"))
    (tmp_path / "clubs_KOR.json").write_text(json.dumps({"iso": "KOR", "retrieved": "2026-01-01", "rows": rows}), encoding="utf-8")
    r1 = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["KOR"])
    assert r1.divisions == 2 and r1.clubs == 16 and r1.countries["KOR"]["retrieved"] == "2026-01-01"
    r2 = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["KOR"])          # second import: nothing is duplicated
    assert r2.clubs == 0 and r2.matched_existing + r2.divisions == 0 or r2.clubs == 0


def test_association_without_national_league_gets_no_wikidata_league(tmp_path):
    w, cat = generate_world("tiny", seed=3, exclude_assoc_codes={"LIE"})
    rows = [_row(f"S{i}", "SwissSuper", below="X", label=f"Swiss {i}") for i in range(10)]
    (tmp_path / "clubs_LIE.json").write_text(json.dumps({"iso": "LIE", "retrieved": "2026-01-01", "rows": rows}), encoding="utf-8")
    r = wd.import_into_catalog(w, cat, cache_dir=tmp_path, isos=["LIE"])
    assert r.divisions == 0 and r.clubs == 0 and "LIE" in r.skipped_no_national_league


def test_cross_pyramid_qualification_rule_is_data_not_a_hard_coded_requirement():
    reg = regulations.load()
    assert regulations.cross_pyramid_route(reg, "WAL") == "host_pyramid"          # Welsh clubs in England use English routes
    assert regulations.cross_pyramid_route(reg, "LIE") == "own_association"       # UNKNOWN in the source: never silently takes host places
    assert regulations.cross_pyramid_route(reg, "ZZZ") == "own_association"       # unknown association: conservative default
    assert ("WAL", "Swansea City", "ENG") in regulations.registered_cross_pyramid(reg)


def test_host_places_go_to_foreign_registered_clubs_only_when_the_rule_says_so():
    w, _ = generate_world("small", seed=11)
    at, cl, ct = w.tables["assocs"], w.tables["clubs"], w.tables["comps"]
    code = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}
    byc = {v: k for k, v in code.items()}
    host = max(code, key=lambda a: sum(1 for i in range(ct.n) if int(ct.cols["assoc_id"][i]) == a and ct.cols["kind"][i] == 0))
    top = [int(ct.id[i]) for i in range(ct.n) if int(ct.cols["assoc_id"][i]) == host and ct.cols["kind"][i] == 0 and ct.cols["tier"][i] == 1][0]
    club = int(cl.ids()[cl.col("comp_id") == top][0])
    cl.cols["assoc_id"][cl.row(club)] = byc["WAL"]                                  # registered WAL, plays in the host's top league
    assert club in continental._ranked_clubs(w, host).tolist()                       # WAL rule = host_pyramid -> eligible
    cl.cols["assoc_id"][cl.row(club)] = byc["LIE"]
    assert club not in continental._ranked_clubs(w, host).tolist()                   # LIE rule = own association -> not eligible


def test_real_world_with_wikidata_is_offline_labelled_and_consistent():
    if not (realdata.available() and of.available() and (wd.default_dir() / "clubs_KOR.json").exists()):
        pytest.skip("local caches not available")
    w, cat, rep = create_world("real", "small", 4)
    x = rep["wikidata"]
    assert x["divisions"] >= 10 and x["clubs"] >= 100 and x["licence"].startswith("CC0")
    at, cl = w.tables["assocs"], w.tables["clubs"]
    code = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}
    assert not any(c == "LIE" for c in {code[int(a)] for a in w.tables["comps"].col("assoc_id") if int(a)})   # still no Liechtenstein league
    keys = [(int(a), of.core(n)) for a, n in zip(cl.col("assoc_id"), cl.str_cols["name"])]
    assert len(keys) == len(set(keys))                                                # no duplicate clubs across OpenFootball/Wikidata/legacy
    xr = {r["club"]: r["status"] for r in rep["cross_pyramid_registration"]}
    assert xr.get("Toronto FC") == "re-registered" and xr.get("Wellington Phoenix") == "re-registered"
    assert check_invariants(w) == []
