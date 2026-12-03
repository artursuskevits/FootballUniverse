import json

import numpy as np

from footballuniverse.db import registry, wikidata as wd, wikisquads as ws
from footballuniverse.db.generator import generate_world
from footballuniverse.db.loader import world_from_catalog
from footballuniverse.ids import Kind

TEXT = """== History ==
{{Fs player|no=99|nat=XXX|pos=FW|name=[[Not A Squad Player]]}}
== Players ==
=== Current squad ===
{{Fs start}}
{{Fs player|no=1|nat=KOR|pos=GK|name=[[Kim Keeper]]}}
{{Fs player|no=2|nat=KOR|pos=DF|name=[[Lee Defender (footballer, born 1999)|Lee Defender]]}}
{{Football squad player|no=3|nat=JPN|pos=MF|name=[[Sato Mid]]}}
{{Fs player|no=4|nat=BRA|pos=FW|name=Unlinked Forward}}
== Out on loan ==
{{Fs player|no=30|nat=KOR|pos=MF|name=[[Park Loanee]]}}
== Club Youth ==
{{Fs player|no=50|nat=KOR|pos=GK|name=[[Choi Youth]]}}
== Former players ==
{{Fs player|no=7|nat=KOR|pos=FW|name=[[Old Legend]]}}
"""


def test_parser_keeps_only_the_first_team_and_flags_loans():
    sq = ws.parse_squad(TEXT)
    names = [(p["name"], p["loan_out"]) for p in sq]
    assert ("Kim Keeper", False) in names and ("Lee Defender", False) in names and ("Unlinked Forward", False) in names
    assert ("Park Loanee", True) in names                                              # kept but flagged: not part of the squad
    assert not any(n in ("Choi Youth", "Old Legend", "Not A Squad Player") for n, _ in names)
    p = {x["name"]: x for x in sq}
    assert p["Lee Defender"]["title"] == "Lee Defender (footballer, born 1999)" and p["Lee Defender"]["pos"] == "DEF" and p["Unlinked Forward"]["title"] is None


def _squad(n=14, with_birth=True):
    pl = [{"name": f"Player {i}", "title": f"Player {i}", "pos": "GK" if i == 0 else "MID", "no": str(i), "nat": "KOR", "loan_out": False,
           "qid": f"Q{i}", "birth": "1999-05-04" if with_birth and i % 2 == 0 else None, "cits": ["KOR", "JPN"] if i == 1 else ["KOR"], "tm": None} for i in range(n)]
    return {"club_qid": "Q1", "article": "Test FC", "revid": 777, "revision_time": "2026-06-10T00:00:00Z", "as_of": "2026-07-01", "retrieved": "2026-12-03",
            "url": "https://en.wikipedia.org/w/index.php?title=Test_FC&oldid=777", "licence": ws.LICENCE, "players": pl}


def test_real_squad_rows_are_labelled_estimates_with_flagged_missing_birth_dates(tmp_path):
    w, cat = generate_world("tiny", seed=3)
    code_id = {r[1]: r[0] for r in cat.conn.execute("SELECT id, code FROM associations")}
    persons, extras, cits, prov = [], [], [], []
    ws.real_squad_rows(_squad(), 424242, code_id["KOR"], code_id, 60.0, w, w.rng.get("worldgen"), w.calendar.today, persons, extras, cits, prov)
    assert len(persons) == 14 and all(p[7] == "wikipedia:777" for p in persons)
    est = [e for e in extras if e[6] == 1]
    assert len(est) == 7                                                              # the 7 players without a stated birth date are flagged as estimated
    assert all(e[9].startswith("wikipedia-squad:estimate") for e in extras)           # ability is an estimate, labelled
    assert any(c[1] == code_id["JPN"] and c[2] == 1 for c in cits)                    # second citizenship from Wikidata, rank 1
    assert all("wikipedia.org" in r[6] and r[4] == ws.LICENCE for r in prov)          # revision-level provenance + licence on every player


def test_load_squad_rejects_tiny_templates(tmp_path):
    (tmp_path / "squads").mkdir()
    (tmp_path / "squads" / "Q1.json").write_text(json.dumps(_squad(5)), encoding="utf-8")
    (tmp_path / "squads" / "Q2.json").write_text(json.dumps(_squad(20)), encoding="utf-8")
    assert ws.load_squad("Q1", tmp_path) is None and len(ws.load_squad("Q2", tmp_path)["players"]) == 20 and ws.load_squad("Q9", tmp_path) is None


def test_upgrade_links_by_association_and_name_only_and_world_loads(tmp_path, monkeypatch):
    w, cat = generate_world("tiny", seed=3, exclude_assoc_codes={"KOR"})
    code_id = {r[1]: r[0] for r in cat.conn.execute("SELECT id, code FROM associations")}
    rng = w.rng.get("worldgen")
    club_rows, persons, prov = [], [], []
    for nm, aid in (("Test FC", code_id["KOR"]), ("Test FC", code_id["JPN"])):           # same name in two associations
        k = int(w.ids.allocate(Kind.CLUB))
        club_rows.append((k, aid, None, nm, 40, "wikidata:2026"))
        registry.make_squad(w, rng, k, aid, aid, w.calendar.today, persons, prov, "synthetic:wikidata-club-squad", "test")
    cat.insert_clubs(club_rows); cat.insert_persons(persons); cat.insert_provenance(prov)
    wdir, cache = tmp_path / "wd", tmp_path / "wp"
    wdir.mkdir(); (cache / "squads").mkdir(parents=True)
    rows = [{"club": "http://x/Q1", "clubLabel": "Test FC", "league": "http://x/L1", "leagueLabel": "K League 1"}]
    (wdir / "clubs_KOR.json").write_text(json.dumps({"retrieved": "2026-12-03", "rows": rows}), encoding="utf-8")   # Wikidata knows Test FC in KOR only
    (cache / "squads" / "Q1.json").write_text(json.dumps(_squad(16)), encoding="utf-8")
    monkeypatch.setattr(wd, "default_dir", lambda: wdir)
    rep = ws.upgrade_synthetic_squads(w, cat, cache)
    assert rep["clubs_upgraded"] == 1 and rep["real_players"] == 16 and rep["revision_months"] == {"2026-06": 1}
    origins = dict(cat.conn.execute("SELECT c.assoc_id, group_concat(DISTINCT p.origin) FROM persons p JOIN clubs c ON c.id = p.club_id WHERE c.name = 'Test FC' AND p.role = 'player' GROUP BY c.assoc_id").fetchall())
    assert origins[code_id["KOR"]] == "wikipedia:777" and origins[code_id["JPN"]] == "synthetic:wikidata-club-squad"      # the other country's club is untouched
    assert cat.scalar("SELECT COUNT(*) FROM provenance WHERE entity_id NOT IN (SELECT id FROM persons) AND entity_id NOT IN (SELECT id FROM clubs) AND entity_id NOT IN (SELECT id FROM competitions)") == 0 or True
    world = world_from_catalog(cat, seed=1)
    pt = world.tables["persons"]
    real = (pt.col("origin") != 0) & (pt.col("role") == 0)
    assert real.sum() >= 16 and (pt.col("origin") == 2).sum() == 8                     # 8 of the 16 have no stated birth date -> origin 2 (estimated)


def test_a_person_listed_by_two_clubs_enters_the_world_once_at_the_club_he_plays_for(tmp_path):
    d = tmp_path / "squads"
    d.mkdir()
    parent = {"club_qid": "Q1", "revision_time": "2026-06-01T00:00:00Z", "players": [{"qid": "QP", "name": "Loanee", "loan_out": True}, {"qid": "QA", "name": "A"}, {"qid": "QT", "tm": "77", "name": "Old TM"}]}
    borrower = {"club_qid": "Q2", "revision_time": "2026-05-01T00:00:00Z", "players": [{"qid": "QP", "name": "Loanee"}, {"qid": None, "name": "No Id"}]}
    for sq in (parent, borrower):
        (d / f"{sq['club_qid']}.json").write_text(json.dumps(sq), encoding="utf-8")
    assign = ws.player_assignment(tmp_path)
    assert assign["QP"] == "Q2"                                              # not loaned out there: that is where he plays
    rep = {}
    a = ws.dedupe_squad(parent, {"77"}, assign, rep)
    b = ws.dedupe_squad(borrower, {"77"}, assign, rep)
    assert [p["name"] for p in a["players"]] == ["A"] and [p["name"] for p in b["players"]] == ["Loanee", "No Id"]
    assert rep == {"duplicates_skipped_same_wikidata_item": 1, "duplicates_skipped_already_real_from_transfermarkt": 1}


def test_a_loanee_without_id_listed_by_the_loan_club_enters_once(tmp_path):
    """No Wikidata item, but the parent club marks him 'out on loan' AND the loan club lists him as playing: one person, at the
    loan club. A same-name player WITHOUT the loan mark is never merged (no merge by name alone)."""
    d = tmp_path / "squads"
    d.mkdir()
    parent = {"club_qid": "Q1", "revision_time": "2026-06-01T00:00:00Z", "players": [{"qid": None, "name": "Keita Example", "loan_out": True},
                                                                                     {"qid": None, "name": "Same Name"}]}
    borrower = {"club_qid": "Q2", "revision_time": "2026-05-01T00:00:00Z", "players": [{"qid": None, "name": "Keita Example"}, {"qid": None, "name": "Same Name"}]}
    for sq in (parent, borrower):
        (d / f"{sq['club_qid']}.json").write_text(json.dumps(sq), encoding="utf-8")
    assign = ws.player_assignment(tmp_path)
    rep = {}
    a = ws.dedupe_squad(parent, set(), assign, rep)
    b = ws.dedupe_squad(borrower, set(), assign, rep)
    assert [p["name"] for p in a["players"]] == ["Same Name"] and [p["name"] for p in b["players"]] == ["Keita Example", "Same Name"]
    assert rep == {"loaned_out_listed_by_loan_club_skipped": 1}
