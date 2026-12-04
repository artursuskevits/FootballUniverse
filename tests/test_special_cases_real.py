"""Special cases checked on the REAL local data (OpenFootball clones + cached Wikidata/Wikipedia + optional private TM cache).
Registration, pyramid and organiser are separate facts: a club is registered with ONE association and may play in another pyramid.
Skipped when no real data is present."""
from collections import Counter

import pytest

from footballuniverse.calendar import day_to_date
from footballuniverse.db import realdata
from footballuniverse.db.modes import create_world, open_data_available
from footballuniverse.db.openfootball import core, is_reserve


@pytest.fixture(scope="module")
def real():
    if not (open_data_available() or realdata.available()):
        pytest.skip("no real data available")
    w, cat, rep = create_world("real", "small", 1)
    cl, at, ct = w.tables["clubs"], w.tables["assocs"], w.tables["comps"]
    code = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}

    def where(name):
        out = []
        for i in range(cl.n):
            if cl.str_cols["name"][i] == name:
                comp = int(cl.cols["comp_id"][i])
                out.append((code[int(cl.cols["assoc_id"][i])], code[int(ct.cols["assoc_id"][ct.row(comp)])] if comp else None,
                            ct.str_cols["name"][ct.row(comp)] if comp else None))
        return out
    return w, cat, rep, code, where


def test_world_starts_on_the_first_of_july_2026(real):
    w = real[0]
    assert day_to_date(int(w.calendar.today)).isoformat() == "2026-07-01"


def test_no_club_is_registered_twice(real):
    w, _, _, code, _ = real
    cl = w.tables["clubs"]
    keys = Counter((int(cl.cols["assoc_id"][i]), core(cl.str_cols["name"][i])) for i in range(cl.n))
    dup = [k for k, n in keys.items() if n > 1]
    assert dup == [], dup[:10]


@pytest.mark.parametrize("club,registered,pyramid", [("Toronto FC", "CAN", "USA"), ("Vancouver Whitecaps", "CAN", "USA"),
                                                     ("Wellington Phoenix", "NZL", "AUS"), ("Auckland FC", "NZL", "AUS")])
def test_clubs_registered_in_one_country_play_in_another_pyramid(real, club, registered, pyramid):
    rows = real[4](club)
    if not rows:
        pytest.skip(f"{club} not in the local data")
    assert len(rows) == 1 and rows[0][0] == registered and rows[0][1] == pyramid


def test_welsh_clubs_in_the_english_pyramid_stay_welsh(real):
    rows = real[4]("Swansea City") + real[4]("Newport County")
    if not rows:
        pytest.skip("Welsh clubs of the English pyramid not in the local data")
    assert all(r[0] == "WAL" and r[1] == "ENG" for r in rows)
    tns = real[4]("The New Saints")
    assert not tns or tns[0][:2] == ("WAL", "WAL")                       # the Welsh pyramid itself is separate


def test_liechtenstein_has_its_seven_clubs_and_no_league(real):
    w, _, _, code, _ = real
    cl, ct = w.tables["clubs"], w.tables["comps"]
    lie = [i for i in range(cl.n) if code[int(cl.cols["assoc_id"][i])] == "LIE"]
    assert len(lie) == 7
    assert not any(code.get(int(ct.cols["assoc_id"][i])) == "LIE" and int(ct.cols["kind"][i]) == 0 for i in range(ct.n))


def test_reserve_teams_from_open_sources_are_not_clubs(real):
    _, cat, _, _, _ = real
    names = [n for (n,) in cat.conn.execute("SELECT name FROM clubs WHERE origin LIKE 'openfootball:%' OR origin LIKE 'wikidata:%'")]
    assert [n for n in names if is_reserve(n)] == []


def test_group_seasons_and_regional_groups_are_not_simulated_as_one_league(real):
    _, cat, rep, _, _ = real
    of = rep["openfootball"] or {}
    for g in of.get("group_divisions_not_simulated", []):                   # e.g. Nigeria National League 2025/26 (Groups A-D)
        assert not cat.conn.execute("SELECT 1 FROM competitions c JOIN associations a ON a.id = c.assoc_id WHERE a.code = ? AND c.tier = ? AND c.kind = 'league'",
                                    (g[0], g[1])).fetchone()
    for code, name, tier, n in rep["wikidata"]["regional_groups_not_simulated"]:      # e.g. Japan's regional leagues below the JFL
        assert not cat.conn.execute("SELECT 1 FROM competitions WHERE name = ?", (name,)).fetchone()


def test_wikidata_divisions_never_exceed_the_unstructured_table_max(real):
    # format-less Wikidata lists above UNSTRUCTURED_TABLE_MAX are a data-quality rule (likely zones/groups listed as one item),
    # not an engine limit (the engine schedules any size that fits the calendar: test_competition_engine.py)
    _, cat, rep, _, _ = real
    for (cid,) in cat.conn.execute("SELECT id FROM competitions WHERE origin LIKE 'wikidata:%'"):
        n = cat.scalar("SELECT COUNT(*) FROM clubs WHERE competition_id = ?", (cid,))
        assert 6 <= n <= 24
