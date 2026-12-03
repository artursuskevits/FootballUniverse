import sqlite3
from pathlib import Path

import numpy as np
import pytest

from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db import openfootball as of
from footballuniverse.db import realdata
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

FIXTURE_ALPHA = """= Alphaland | Premier League 2024/25

# Date       Sat Aug 10 2024 - Sun May 18 2025 (281d)
# Teams      4
# Matches    12

▪ Matchday 1
  Sat Aug 10 2024
    18:00  Alpha FC              v Beta United            2-1 (1-0)
           Gamma Town            v Delta SC               0-0
▪ Matchday 2
  Sat Aug 17
    18:00  Alpha FC              v Gamma Town             1-0
           Beta United           v Delta SC               3-3
  Sat Jan 11
    18:00  Alpha FC              v Delta SC               4-0
           Beta United           v Gamma Town             1-2
  Sat Jan 18
    18:00  Alpha FC              v Delta SC               4-0
           Beta United           v Gamma Town             1-2
           Alpha FC II           v Beta United II         1-1
"""

FIXTURE_CLUBS = """========================================
=  Alphaland

Alpha FC,    Alphaville › North
  | Alpha Football Club | AFC Alpha [de]

Beta United, Betatown
"""


@pytest.fixture()
def root(tmp_path: Path):
    d = tmp_path / "europe" / "alphaland"
    d.mkdir(parents=True)
    (d / "2024-25_al1.txt").write_text(FIXTURE_ALPHA, encoding="utf-8")
    c = tmp_path / "clubs" / "europe" / "alphaland"
    c.mkdir(parents=True)
    (c / "al.clubs.txt").write_text(FIXTURE_CLUBS, encoding="utf-8")
    return tmp_path


def test_parser_reads_dates_scores_teams_and_reserve_teams(root):
    s = of.parse_file(root, "europe", root / "europe" / "alphaland" / "2024-25_al1.txt")
    assert s.country == "Alphaland" and s.kind == "league" and s.tier == 1 and s.label == "2024/25"
    assert s.declared == 4 and len(s.matches) == 9
    assert s.matches[0] == ("2024-08-10", "Alpha FC", "Beta United", 2, 1)
    assert [m[0] for m in s.matches][-1] == "2025-01-18"            # year rolls over at the month wrap
    assert of.is_reserve("Alpha FC II") and not of.is_reserve("Alpha FC")
    assert of.organisation("Alpha FC II") == "Alpha FC"
    assert of.final_table(s)[0] == "Alpha FC"                         # points, then goal difference


def test_a_season_played_in_separate_groups_is_not_one_league(root):
    nl = chr(10)
    lines = ["= Nigeria | National League 2024/25", "", "# Teams      8", "# Stages     Group A (6)  Group B (6)", ""]
    for g, teams in (("A", ["Ant FC", "Bee FC", "Cat FC", "Dog FC"]), ("B", ["Eel FC", "Fox FC", "Gnu FC", "Hen FC"])):
        lines += [f"▪ Group {g}", "  Sat Aug 10 2024"]
        lines += [f"    18:00  {h:<20}  v {a:<20}  1-0" for i, h in enumerate(teams) for a in teams[i + 1:]]
    grouped = nl.join(lines) + nl
    (root / "europe" / "alphaland" / "2024-25_al1.txt").write_text(grouped, encoding="utf-8")
    s = of.parse_file(root, "europe", root / "europe" / "alphaland" / "2024-25_al1.txt")
    assert s.group_stages == ["Group A", "Group B"]
    from footballuniverse.db.generator import generate_world
    w, cat = generate_world("tiny", seed=3, exclude_assoc_codes={"NGA"})
    rep = of.import_into_catalog(w, cat, root=root)
    assert rep.divisions == 0 and rep.group_divisions and rep.group_divisions[0][3] == ["Group A", "Group B"]
    rows = cat.conn.execute("SELECT name, competition_id FROM clubs WHERE origin LIKE 'openfootball:%'").fetchall()
    assert rows and all(c is None for _, c in rows)                      # real clubs kept, placed without a division (no union table)


def test_reserve_and_youth_teams_are_teams_of_their_organisation_not_clubs():
    for team, org in (("Jong Ajax", "Ajax"), ("Jong PSV", "PSV"), ("FC BATE-2 Borisov", "FC BATE Borisov"), ("FC Minsk-2", "FC Minsk"), ("Real Madrid B", "Real Madrid"), ("Alpha FC II", "Alpha FC")):
        assert of.is_reserve(team) and of.organisation(team) == org
    for club in ("Ajax", "Young Boys", "Ligue 1-2", "Boavista", "FC Zurich"):
        assert not of.is_reserve(club)


def test_history_build_is_resumable_and_keeps_name_variants(root, tmp_path):
    db = tmp_path / "hist.sqlite"
    a = of.build_history(db, root)
    b = of.build_history(db, root)
    assert a["results"] == b["results"] == 9 and a["files_new_or_changed"] == 1 and b["files_new_or_changed"] == 0
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM results WHERE home_reserve = 1").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM club_names WHERE name = 'Alpha FC'").fetchone()[0] == 3     # name + 2 variants
    assert "licence" in [r[1] for r in con.execute("PRAGMA table_info(files)")]
    con.close()


# ------------------------------------------------------------------------------------------ against the real local clones
@pytest.fixture(scope="module")
def real_world():
    if not (realdata.available() and of.available()):
        pytest.skip("real dataset or OpenFootball clones not available")
    return create_world("real", "small", 5)


def test_import_extends_the_real_base_beyond_europe_without_duplicates(real_world):
    w, cat, rep = real_world
    o = rep["import"] and rep["openfootball"]
    assert o["divisions"] >= 30 and o["clubs"] >= 500 and o["licence"].startswith("CC0")
    at, cl = w.tables["assocs"], w.tables["clubs"]
    conf = dict(zip(w.tables["confeds"].ids().tolist(), w.tables["confeds"].str_cols["code"]))
    covered = {conf[int(at.cols["confed_id"][at.row(int(a))])] for a in np.unique(cl.col("assoc_id")[cl.col("origin") == 1])}
    assert {"CONMEBOL", "CONCACAF", "CAF", "AFC", "OFC"} & covered >= {"CONMEBOL", "CONCACAF", "CAF", "AFC"}   # real clubs outside UEFA now exist
    keys = [(int(a), of.norm(n)) for a, n in zip(cl.col("assoc_id"), cl.str_cols["name"])]
    assert len(keys) == len(set(keys)), "duplicate club inside an association"
    assert len(set(cl.ids().tolist())) == cl.n
    cs = rep["club_registry_coverage"]
    assert any(c["club"] == "FC Vaduz" and c["status"] == "placed" for c in cs)          # Swiss Challenge League now known


def test_reimport_is_deterministic_and_clubs_have_labelled_squads(real_world):
    w, cat, rep = real_world
    w2, _, rep2 = create_world("real", "small", 5)
    assert w2.state_hash() == w.state_hash()
    cl, pt = w.tables["clubs"], w.tables["persons"]
    # clubs imported from league data have fully synthetic, labelled squads (no invented real players)
    of_clubs = [c for c in rep["openfootball"]["associations"]]
    assert of_clubs
    syn = (pt.col("origin") == 0) & (pt.col("role") == 0)
    assert syn.sum() >= rep["openfootball"]["synthetic_squad_players"]
    assert check_invariants(w) == []


def test_vaduz_plays_in_the_swiss_pyramid_and_world_runs_saves_and_loads(real_world, tmp_path):
    w, cat, rep = real_world
    cl = w.tables["clubs"]
    at = w.tables["assocs"]
    code = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}
    vz = [i for i in range(cl.n) if cl.str_cols["name"][i] == "FC Vaduz"][0]
    ct = w.tables["comps"]
    comp = int(cl.cols["comp_id"][vz])
    assert code[int(cl.cols["assoc_id"][vz])] == "LIE" and comp and code[int(ct.cols["assoc_id"][ct.row(comp)])] == "SUI"
    assert int(ct.cols["tier"][ct.row(comp)]) == 2                      # registration (LIE) != pyramid (SUI tier 2)
    Simulation(w).run_days(400)
    assert check_invariants(w) == [] and check_competition_consistency(w) == []
    save_world(w, tmp_path / "saves")
    w2, _ = load_world(tmp_path / "saves")
    assert w2.state_hash() == w.state_hash()
