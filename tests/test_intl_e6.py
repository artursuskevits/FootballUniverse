"""National teams, stage E6: the real international calendar from data/intl_nt_v1.json on the national-team engine.

Covered: data (statuses, sources, every edition labelled), the finals tournaments of all six confederations + the World Cup
with their published dates, hosts and automatic qualifiers (World Cup 2030: six automatic qualifiers; Euro 2028 hosts must
qualify; AFC Asian Cup over New Year; Copa America 2028 with Concacaf guests; Gold Cup filled from the Concacaf Nations
League), qualifiers with real calendars, the UEFA and Concacaf Nations Leagues (leagues, groups, promotion/relegation, finals
knockout with reserved days), the World Cup inter-confederation play-offs, the ranking history, citizenship / eligibility /
sporting affiliation kept apart, no duplicate or incompatible call-up, no club match in a window or in its confederation's
tournament block, save/load in the middle of a finals tournament, determinism, the youth-team hook (architecture only).

Synthetic world (small), national teams only (no international club competitions), July 2026 -> April 2030."""
import collections
import datetime as dt
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from footballuniverse import nations, nt_leagues
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation

D = lambda s: dt.date.fromisoformat(s).toordinal()           # noqa: E731
STATUSES = {"VERIFIED", "PARTIAL", "UNKNOWN", "SYNTHETIC", "ESTIMATED"}
DATA = nations.nt_data()
MID_EURO = D("2028-06-20")
END = D("2030-04-05")


@pytest.fixture(scope="module")
def run():
    """One world; on the way: a save/load comparison in the middle of Euro 2028 (and Copa America 2028)."""
    w, _ = generate_world("small", seed=11)
    sim = Simulation(w)
    sim.run_days(MID_EURO - w.calendar.today)
    tmp = Path(tempfile.mkdtemp(prefix="fu_e6_"))
    try:
        save_world(w, tmp / "s")
        w2, _v = load_world(tmp / "s")
        same_at_save = w2.state_hash() == w.state_hash()
        Simulation(w2).run_days(9)
        sim.run_days(9)
        same_after = w2.state_hash() == w.state_hash()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    del w2
    sim.run_days(END - w.calendar.today)
    return {"w": w, "save_load": (same_at_save, same_after)}


def _comp(w, name):
    ct = w.tables["comps"]
    for i in range(ct.n):
        if ct.str_cols["name"][i] == name:
            return int(ct.id[i])
    return 0


def _code(w, team):
    nt, at = w.tables["nteams"], w.tables["assocs"]
    return at.str_cols["code"][at.row(int(nt.cols["assoc_id"][nt.row(int(team))]))]


def _finals_teams(w, comp, season):
    sd = w.tables["standings"]
    m = (sd.col("comp_id") == comp) & (sd.col("season") == season)
    return [int(t) for t in sd.col("club_id")[m]]


def _via(w, comp, season):
    nq = w.tables["nt_qual"]
    m = (nq.col("comp_id") == comp) & (nq.col("season") == season)
    return collections.Counter(int(v) for v in nq.col("via")[m])


# ---------------------------------------------------------------------------------------------------------------- data
def test_data_has_sources_statuses_and_published_facts():
    t = DATA["tournaments"]
    assert set(t) == {"WC", "EURO", "COPA", "AFCON", "ASIAN", "GOLD", "OFC"}
    for key, spec in t.items():
        assert DATA["sources"][key]
        for E, ed in spec.get("editions", {}).items():
            assert ed["status"] in STATUSES and ed["note"], (key, E)
    wc = t["WC"]["editions"]["2030"]
    assert (wc["start"], wc["end"]) == ("2030-06-08", "2030-07-21")
    assert set(wc["auto"]) == {"MAR", "POR", "ESP", "ARG", "PAR", "URU"} and t["WC"]["field"] == 48
    assert t["ASIAN"]["editions"]["2027"]["start"] == "2027-12-23" and t["ASIAN"]["editions"]["2027"]["end"] == "2028-01-21"
    assert t["AFCON"]["editions"]["2027"]["hosts"] == ["KEN", "TAN", "UGA"] and t["AFCON"]["cycle"] == [2, 1]
    assert t["EURO"]["editions"]["2028"]["auto"] == [] and t["COPA"]["editions"]["2028"]["guests"]["count"] == 6
    assert sum(t["WC"]["slots"].values()) + t["WC"]["playoff"]["berths"] == 48
    assert sum(t["WC"]["playoff"]["entrants"].values()) == 6
    nl = DATA["nations_leagues"]
    assert [x[1] for x in nl["UNL"]["leagues"]] == [16, 16, 16, 6] and nl["CNL"]["feeds"] == "GOLD"
    assert DATA["team_levels"]["senior"]["status"] == "modelled"
    assert all(v["status"] == "not_modelled" for k, v in DATA["team_levels"].items() if k not in ("senior", "rule"))


def test_specs_are_labelled_and_projections_never_claim_to_be_real():
    specs = nations.tournament_specs(2026, 2034)
    by = {(s["key"], s["season"]): s for s in specs}
    assert by[("WC", 2030)]["status"] == "PARTIAL" and not by[("WC", 2030)]["projected"]
    assert by[("ASIAN", 2027)]["start"] == D("2027-12-23")
    assert ("ASIAN", 2031) not in by and by[("ASIAN", 2032)]["status"] == "SYNTHETIC"
    assert by[("AFCON", 2029)]["projected"] and by[("GOLD", 2029)]["projected"]
    assert by[("WC", 2030)]["qual_start"]["UEFA"] == D("2029-03-01")
    assert by[("WC", 2030)]["qual_start"]["CONMEBOL"] == D("2027-09-01")
    # the world-less blackout union covers every tournament block (Asian Cup across New Year included)
    assert nations.is_blackout(D("2028-01-10")) and nations.is_blackout(D("2027-06-25"))


# -------------------------------------------------------------------------------------------------- finals tournaments
def test_finals_follow_the_real_calendar_hosts_and_automatic_qualifiers(run):
    w = run["w"]
    ed = w.tables["nt_edition"]
    fin = {(int(c), int(s)): i for i, (c, s, e) in enumerate(zip(ed.col("comp_id"), ed.col("season"), ed.col("etype"))) if e == 0}
    afcon, asian, euro = _comp(w, "CAF Africa Cup of Nations"), _comp(w, "AFC Asian Cup"), _comp(w, "UEFA European Championship")
    wc, gold, copa = _comp(w, "FIFA World Cup"), _comp(w, "Concacaf Gold Cup"), _comp(w, "CONMEBOL Copa America")
    assert ed.cols["start_day"][fin[(afcon, 2027)]] == D("2027-06-19")
    assert ed.cols["start_day"][fin[(asian, 2027)]] == D("2027-12-23")
    assert ed.cols["start_day"][fin[(euro, 2028)]] == D("2028-06-09")
    assert ed.cols["start_day"][fin[(wc, 2030)]] == D("2030-06-08")
    m = nations.edition_meta(w, wc, 2030)
    assert m["status"] == "PARTIAL" and {_code(w, t) for t in m["hosts"]} == {"MAR", "POR", "ESP"}
    assert {_code(w, t) for t in m["auto"]} <= {"MAR", "POR", "ESP", "ARG", "PAR", "URU"}
    # no automatic qualifier plays in its confederation's World Cup qualifiers
    sd = w.tables["standings"]
    wcq = [int(c) for c, s, e, p in zip(ed.col("comp_id"), ed.col("season"), ed.col("etype"), ed.col("parent")) if e == 1 and p == wc and s == 2030]
    in_q = set(sd.col("club_id")[np.isin(sd.col("comp_id"), wcq) & (sd.col("season") == 2030)].tolist())
    assert not (set(m["auto"]) & in_q)
    # Euro 2028: the hosts are not automatic (they had to qualify); every entrant has a recorded basis
    me = nations.edition_meta(w, euro, 2028)
    assert me["auto"] == [] and len(me["hosts"]) == 4
    teams = _finals_teams(w, euro, 2028)
    assert len(teams) == 24 or (len(teams) % 4 == 0 and len(teams) >= 8)
    assert sum(_via(w, euro, 2028).values()) >= len(teams)
    # qualifiers really decide the field (they finish before the finals draw; groups sized to the matchdays available)
    for comp, s in ((euro, 2028), (afcon, 2027)):
        assert _via(w, comp, s)[nations.VIA_QUAL] > 0, (comp, s)
    assert not [e for e in w.events.pending() if e.type == "QualifiersFinishedAfterFinalsDraw"]
    # every finals tournament played in the period is complete (winner), and the Asian Cup ran over New Year
    cu = w.tables["cups"]
    for comp, s in ((afcon, 2027), (asian, 2027), (euro, 2028), (copa, 2028), (gold, 2027)):
        ci = int(np.nonzero((cu.col("comp_id") == comp) & (cu.col("season") == s) & (cu.col("ctype") == 3))[0][0])
        assert cu.cols["state"][ci] == 1 and cu.cols["winner"][ci], (comp, s)
    mt = w.tables["matches"]
    days = mt.col("day")[(mt.col("comp_id") == asian) & (mt.col("season") == 2027)]
    assert days.min() >= D("2027-12-23") and days.max() >= D("2028-01-01")


def test_copa_america_has_concacaf_guests_and_closes_their_club_calendars(run):
    w = run["w"]
    copa = _comp(w, "CONMEBOL Copa America")
    teams = _finals_teams(w, copa, 2028)
    confs = collections.Counter(nations._confed_code(w, nations._team_confed(w, t)) for t in teams)
    assert set(confs) <= {"CONMEBOL", "CONCACAF"} and confs["CONCACAF"] >= 1
    assert confs["CONCACAF"] <= 6
    via = _via(w, copa, 2028)
    assert via[nations.VIA_GUEST] + via[nations.VIA_AUTO] >= confs["CONCACAF"]
    blocks = [b for b in nations.tournament_blocks(w) if b[3] == copa and b[4] == 2028]
    ids = nations._confed_ids(w)
    assert {b[0] for b in blocks} == {ids["CONMEBOL"], ids["CONCACAF"]}


def test_gold_cup_is_filled_from_the_concacaf_nations_league(run):
    w = run["w"]
    gold = _comp(w, "Concacaf Gold Cup")
    via = _via(w, gold, 2027)
    order = nt_leagues.final_order(w, "GOLD", 2027)
    assert order and via[nations.VIA_NATIONS_LEAGUE] > 0
    teams = set(_finals_teams(w, gold, 2027))
    nq = w.tables["nt_qual"]
    nl_t = [int(t) for t, v, c, s in zip(nq.col("team_id"), nq.col("via"), nq.col("comp_id"), nq.col("season"))
            if c == gold and s == 2027 and v == nations.VIA_NATIONS_LEAGUE]
    assert set(nl_t) <= teams and nl_t == [t for t in order if t in set(nl_t)]      # taken in Nations League order


# ------------------------------------------------------------------------------------------------------ Nations Leagues
def test_nations_leagues_groups_promotion_and_finals(run):
    w = run["w"]
    st = w.meta["nt"]["nl"]
    for key in ("UNL", "CNL"):
        rec = st[f"{key}:2026"]
        assert rec["status"] == "PARTIAL" and "rating" in rec["composition_basis"]
        assert rec["phase"] == "done" and rec["winner"]
        teams = [t for v in rec["leagues"].values() for g in v["groups"] for t in g]
        assert len(teams) == len(set(teams))                                   # one league, one group per team
        nxt = [t for v in rec["next"].values() for t in v]
        assert sorted(nxt) == sorted(teams)                                    # promotion/relegation loses nobody
        for t in rec["promoted"]:
            assert t not in rec["relegated"]
        # the second edition uses the simulated promotion and relegation
        rec2 = st[f"{key}:2028"]
        assert rec2["composition_basis"].startswith("promotion")
        A2 = {t for g in rec2["leagues"][next(iter(rec2["leagues"]))]["groups"] for t in g}
        assert set(rec["next"][next(iter(rec["next"]))]) & A2
    # UEFA: quarter-finals in March 2027 (two legs), finals four in the June 2027 window, single matches at neutral venues
    ko = st["UNL:2026"]["ko"]
    names = [r["name"] for r in ko["rounds"]]
    assert names[-2:] == ["Third place", "Final"] and "Semi-finals" in names
    mt = w.tables["matches"]
    rows = np.nonzero((mt.col("comp_id") == ko["comp"]) & (mt.col("season") == 2026) & (mt.col("tie") != 0))[0]
    months = {dt.date.fromordinal(int(d)).strftime("%Y-%m") for d in mt.col("day")[rows]}
    if names[0] == "Quarter-finals":
        assert "2027-03" in months
    assert "2027-06" in months
    assert all(nations.in_window(int(d)) for d in mt.col("day")[rows])
    cu = w.tables["cups"]
    ci = ko["ci"]
    assert cu.cols["state"][ci] == 1 and cu.cols["winner"][ci] == st["UNL:2026"]["winner"]
    assert not w.meta["nt"].get("reserve")                                    # every reservation was used or released


def test_every_national_team_match_is_in_a_window_or_its_tournament(run):
    w = run["w"]
    mt, nt = w.tables["matches"], w.tables["nteams"]
    nt_rows = np.nonzero(np.isin(mt.col("home"), nt.ids()))[0]
    blocks = nations.tournament_blocks(w)
    for r in nt_rows.tolist():
        d = int(mt.cols["day"][r])
        if nations.in_window(d):
            continue
        assert any(a <= d <= b and c == int(mt.cols["comp_id"][r]) for _cf, a, b, c, _s in blocks), (r, d)


# --------------------------------------------------------------------------------------------- World Cup play-offs
def test_world_cup_inter_confederation_play_offs(run):
    w = run["w"]
    wc = _comp(w, "FIFA World Cup")
    rec = w.meta["nt"]["playoffs"][f"{wc}:2030"]
    assert rec["status"].startswith("ESTIMATED")
    ents = rec["entrants"]
    confs = collections.Counter(nations._confed_code(w, nations._team_confed(w, t)) for t in ents)
    quota = DATA["tournaments"]["WC"]["playoff"]["entrants"]
    assert all(confs[c] <= quota.get(c, 0) for c in confs) and "UEFA" not in confs
    if len(ents) >= 2:
        assert rec["phase"] == "done" and 1 <= len(rec["winners"]) <= 2
        nq = w.tables["nt_qual"]
        won = {int(t) for t, v, c, s in zip(nq.col("team_id"), nq.col("via"), nq.col("comp_id"), nq.col("season"))
               if c == wc and s == 2030 and v == nations.VIA_PLAYOFF_WIN}
        assert won == set(rec["winners"])
        mt = w.tables["matches"]
        rows = np.nonzero((mt.col("comp_id") == rec["comp"]) & (mt.col("season") == 2030))[0]
        assert len(rows) and all(dt.date.fromordinal(int(d)).month == 3 for d in mt.col("day")[rows])
        assert (mt.col("neutral")[rows] == 1).all() and (mt.col("legs")[rows] == 1).all()


# ------------------------------------------------------------------------------------------- squads and eligibility
def test_no_player_in_two_squads_or_tied_to_two_teams(run):
    w = run["w"]
    sq = w.tables["nt_squad"]
    assert len(set(sq.col("person_id").tolist())) == sq.n
    ps, nt = w.tables["pstats"], w.tables["nteams"]
    fr = nations.friendly_comp(w)
    m = np.isin(ps.col("club_id"), nt.ids()) & (ps.col("comp_id") != fr) & (ps.col("apps") > 0)
    teams_of = collections.defaultdict(set)
    for p, t in zip(ps.col("person_id")[m].tolist(), ps.col("club_id")[m].tolist()):
        teams_of[p].add(t)
    assert teams_of and all(len(v) == 1 for v in teams_of.values())
    # no player appears for a national team and a club on the same day
    mt = w.tables["matches"]
    assert check_competition_consistency(w) == [] and check_invariants(w) == []


def test_citizenship_eligibility_and_affiliation_are_distinct(run):
    w = run["w"]
    cz = w.tables["citizen"]
    tied = nations._tied(w)
    dual = [int(p) for p in set(cz.col("person_id").tolist()) if w.tables["persons"].has(int(p))]
    seen_tied = seen_free = False
    for pid in dual[:400]:
        a = nations.affiliation(w, pid)
        assert len(a["citizenships"]) >= 2 and a["citizenships"][0]["basis"] == "birth"
        if a["tied_to"]:
            seen_tied = True
            assert a["eligible"] == [a["tied_assoc"]] and tied[pid] == a["tied_to"]
        else:
            seen_free = True
            assert len(a["eligible"]) == len(a["citizenships"])
    assert seen_tied and seen_free


def test_ranking_history_and_rules(run):
    w = run["w"]
    hist = w.meta["nt"]["ranking"]
    assert len(hist) >= 14                                                     # one snapshot per window
    days = [h[0] for h in hist]
    assert days == sorted(days) and all(nations.window_of(d) for d in days)
    rk = nations.ranking(w)
    assert [p for p, _, _ in rk] == list(range(1, len(rk) + 1))
    assert all(rk[i][2] >= rk[i + 1][2] for i in range(len(rk) - 1))


def test_save_load_in_the_middle_of_a_finals_tournament(run):
    assert run["save_load"] == (True, True)


def test_national_calendar_is_deterministic():
    a, _ = generate_world("tiny", seed=8)
    b, _ = generate_world("tiny", seed=8)
    Simulation(a).run_days(D("2027-07-01") - a.calendar.today)
    Simulation(b).run_days(D("2027-07-01") - b.calendar.today)
    assert a.state_hash() == b.state_hash()
    assert a.meta["nt"]["nl"].keys() == b.meta["nt"]["nl"].keys()
