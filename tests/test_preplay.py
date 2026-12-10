"""Seasons already under way on a new world's first day (preplay) and the real results used for them."""
import numpy as np
import pytest

from footballuniverse import preplay, realresults
from footballuniverse.calendar import parse_day
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

JULY = parse_day("2026-07-01")


def _assoc(w, code):
    return list(w.tables["assocs"].str_cols["code"]).index(code)


def _league_matches(w, code):
    at, ct, mt = w.tables["assocs"], w.tables["comps"], w.tables["matches"]
    aid = int(at.id[_assoc(w, code)])
    leagues = ct.ids()[(ct.col("assoc_id") == aid) & (ct.col("kind") == 0) & (ct.col("tier") == 1)]
    return np.isin(mt.col("comp_id"), leagues)


@pytest.fixture(scope="module")
def played():
    return create_world("synthetic", "tiny", 3, start_day=JULY)[0]


def test_a_spring_season_is_under_way_and_an_autumn_one_is_not(played):
    w = played
    assert w.calendar.today == w.calendar.start_day == JULY and w.day_counter == 0
    mt = w.tables["matches"]
    est, eng = _league_matches(w, "EST"), _league_matches(w, "ENG")
    assert (mt.col("status")[est] == 1).any(), "Estonia's 2026 season has been played up to the start"
    assert mt.col("season")[est].min() == 2026
    assert not eng.any(), "England's 2026/27 season has not started on 1 July"
    assert w.meta["preseason"]["simulated"] > 0


def test_nothing_is_dated_on_or_after_the_start_as_played(played):
    mt = played.tables["matches"]
    assert mt.col("day")[mt.col("status") == 1].max() < JULY
    assert (mt.col("day")[mt.col("status") == 0] >= JULY).all(), "no unplayed match is left behind in the past"


def test_no_match_exists_twice(played):
    mt = played.tables["matches"]
    keys = np.stack([mt.col(k).astype(np.int64) for k in ("comp_id", "season", "stage", "round", "home", "away", "leg", "replay")], axis=1)
    assert len(np.unique(keys, axis=0)) == len(keys)


def test_no_money_moves_nobody_transfers_or_ages(played):
    base = create_world("synthetic", "tiny", 3, start_day=JULY, play_elapsed=False)[0]
    preplay._first_day_setup(base)
    a, b = base.tables, played.tables
    n = a["persons"].n
    for col in ("club_id", "birth_day", "ability", "potential", "status", "contract"):
        assert np.array_equal(a["persons"].col(col)[:n], b["persons"].col(col)[:n]), col
    clubs = a["clubs"].n                                    # after them come the national teams, which hold no money
    assert (b["clubs"].col("balance")[clubs:] == 0).all()
    for col in ("balance", "booked", "debt"):
        assert np.array_equal(a["clubs"].col(col), b["clubs"].col(col)[:clubs]), col
    assert a["ledger"].n == b["ledger"].n and a["contracts"].n == b["contracts"].n
    assert b["transfers"].n == a["transfers"].n


def test_the_world_is_sound_and_goes_on(played):
    assert check_invariants(played) == []


def test_same_seed_same_world(played):
    again = create_world("synthetic", "tiny", 3, start_day=JULY)[0]
    assert again.state_hash() == played.state_hash()


def test_save_and_load_then_continue_like_without_the_break(tmp_path):
    w = create_world("synthetic", "tiny", 5, start_day=JULY)[0]
    save_world(w, tmp_path / "s")
    loaded, _ = load_world(tmp_path / "s")
    assert loaded.state_hash() == w.state_hash()
    Simulation(w).run_days(45)
    Simulation(loaded).run_days(45)
    assert loaded.state_hash() == w.state_hash()
    assert check_invariants(w) == []


def test_a_winter_start_has_the_european_season_in_progress():
    w = create_world("synthetic", "tiny", 3, start_day=parse_day("2027-01-15"))[0]
    mt = w.tables["matches"]
    eng = _league_matches(w, "ENG")
    assert (mt.col("status")[eng] == 1).any() and mt.col("season")[eng].min() == 2026
    assert check_invariants(w) == []


@pytest.mark.parametrize("day", ["2026-06-30", "2027-07-01"])
def test_start_date_outside_the_data_is_refused(day):
    with pytest.raises(ValueError, match="start date"):
        create_world("synthetic", "tiny", 1, start_day=parse_day(day))


def test_team_names_match_only_when_unambiguous():
    clubs = {1: "Ajax Amsterdam", 2: "PSV Eindhoven", 3: "Clube Atlético Mineiro", 4: "Club Athletico Paranaense"}
    got = realresults.match_teams(["AFC Ajax", "PSV", "CA Mineiro", "CA Paranaense"], clubs)
    assert got == {"AFC Ajax": 1, "PSV": 2, "CA Mineiro": 3, "CA Paranaense": 4}
    assert realresults.match_teams(["Ajax"], {1: "Ajax Amsterdam", 2: "PSV Eindhoven"}) is None      # sizes differ
    assert realresults.match_teams(["United", "City"], {1: "Alpha United", 2: "Beta United"}) is None  # never guessed


def test_real_results_replace_simulation_and_the_future_is_not_read(tmp_path, monkeypatch):
    w = create_world("synthetic", "tiny", 3, start_day=JULY, play_elapsed=False)[0]
    ct, cl, at = w.tables["comps"], w.tables["clubs"], w.tables["assocs"]
    aid = int(at.id[_assoc(w, "EST")])
    comp = int(ct.ids()[(ct.col("assoc_id") == aid) & (ct.col("kind") == 0) & (ct.col("tier") == 1)][0])
    home, away = [cl.str_cols["name"][i] for i in np.nonzero(cl.col("comp_id") == comp)[0].tolist()]
    folder = tmp_path / "europe" / "estonia"
    folder.mkdir(parents=True)
    (folder / "2026_ee1.txt").write_text(
        "= Estonia Meistriliiga 2026\n\n# Date       Sat Mar 7 2026 - Sat Sep 12 2026\n# Teams      2\n# Matches    2\n\n"
        f"  Sat Mar 7 2026\n    15:00  {home}  v {away}                 7-1 (3-0)\n"
        f"  Sat Sep 12\n    15:00  {away}  v {home}                 0-9 (0-4)\n", encoding="utf-8")
    monkeypatch.setenv("FU_OPENFOOTBALL", str(tmp_path))
    realresults._seasons.cache_clear()
    w.meta["data_origin"] = "real"
    report = preplay.run(w)
    realresults._seasons.cache_clear()
    mt = w.tables["matches"]
    rows = np.nonzero(mt.col("comp_id") == comp)[0]
    first, second = sorted(rows.tolist(), key=lambda r: int(mt.cols["day"][r]))
    assert (int(mt.cols["day"][first]), int(mt.cols["hg"][first]), int(mt.cols["ag"][first])) == (parse_day("2026-03-07"), 7, 1)
    assert int(mt.cols["status"][first]) == 1 and report["real"] == 1
    # the September result lies after the world's start: the date is used (a published fixture), the score is not
    assert int(mt.cols["day"][second]) == parse_day("2026-09-12") and int(mt.cols["status"][second]) == 0
    assert (int(mt.cols["hg"][second]), int(mt.cols["ag"][second])) != (0, 9)
    assert check_invariants(w) == []
