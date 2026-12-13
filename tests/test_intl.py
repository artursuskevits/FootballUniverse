"""International club competitions (stage E1/E2): regulation data, access-list allocation, draws, flows between
competitions, calendar priority, coefficients, save/load mid-qualification and mid-league-phase, determinism.

The engine is generic; these tests attach the UEFA regulation to a SYNTHETIC world (fast, every association present).
Real and hybrid worlds: tests/test_intl_real.py."""
import collections
import datetime as dt
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from footballuniverse import coefficients, intl, nations, qualification, schedule, swiss
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.competitions import runtime
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from worldcache import world_after

REG = intl.load("intl_uefa_v1.json")
STATUSES = {"VERIFIED", "PARTIAL", "UNKNOWN", "SYNTHETIC"}


def _world(seed=3):
    w, _ = generate_world("small", seed=seed)
    intl.setup(w)
    return w


@pytest.fixture(scope="module")
def season():
    return world_after(365, seed=3)


def _ed(w, s=2026):
    return w.meta["intl"]["editions"][f"UEFA:{s}"]


def _rows(w, comp, season=2026, si=None):
    mt = w.tables["matches"]
    m = (mt.col("comp_id") == comp) & (mt.col("season") == season)
    if si is not None:
        m &= mt.col("stage") == si
    return np.nonzero(m)[0]


# ------------------------------------------------------------------------------------------------------------ data
def test_regulation_data_is_consistent_and_labelled():
    ids = [r["id"] for r in REG["rounds"]]
    assert len(ids) == len(set(ids))
    for r in REG["rounds"]:
        for k in ("winners", "losers", "top", "middle"):
            if r.get(k):
                assert r[k] in ids, (r["id"], k)
        assert r["comp"] in REG["competitions"]
        assert (r.get("winners") or r.get("top")) or r.get("final"), f"{r['id']}: no onward flow"
        spec = r["legs"] if r["type"] == "ties" else r["matchdays"]
        assert spec and all(spec)
    for k, v in REG["status"].items():
        if not k.endswith("_note"):
            assert v in STATUSES, (k, v)
    for k in REG["vacancy_chains"].values():
        assert all(x in ids for x in k)


def test_default_access_list_fills_every_league_phase_with_36():
    """With every association present and every berth filled, the flows give exactly 36 clubs per league phase."""
    ranking = [(c, v) for c, v in REG["initial"]["ranking"]]
    berths = qualification.berths(REG, ranking, REG["rounds"])
    direct = {r["id"]: [] for r in REG["rounds"]}
    n = 0
    for code, lst in berths.items():
        if code in REG["suspended_associations"]:
            continue
        for b in lst:
            if code == "LIE" and "order" in b["basis"]:
                continue                                   # no national league
            n += 1
            direct[b["round"]].append(n)
    for r in REG["rounds"]:
        for e in r.get("entry", []):
            for _ in range(int(e.get("eps", 0)) + (1 if e.get("title_holder") else 0)):
                n += 1
                direct[r["id"]].append(n)
    size = intl.projected_sizes(REG, direct)
    for lp in ("UCL-LP", "UEL-LP", "UECL-LP"):
        assert size[lp] == 36, (lp, size[lp])
    assert size["UCL-KPO"] == 16 and size["UCL-R16"] == 16 and size["UCL-F"] == 2


def test_projected_dates_keep_weekdays_and_avoid_international_windows():
    for r in REG["rounds"]:
        base = intl.round_days(REG, r["id"], 2026)
        for s in range(2027, 2033):
            days = intl.round_days(REG, r["id"], s)
            for a, b in zip(base, days):
                assert [dt.date.fromordinal(x).weekday() for x in a] == [dt.date.fromordinal(x).weekday() for x in b]
                assert not any(nations.in_window(x) for x in b), (r["id"], s)


# ------------------------------------------------------------------------------------------------------- allocation
def test_allocation_records_reasons_and_never_gives_a_club_two_places(season):
    ed = _ed(season)
    clubs = [e["club"] for e in ed["entries"] if e["club"]]
    assert len(clubs) == len(set(clubs)) > 150
    for e in ed["entries"]:
        assert e["route"] and e["reason"] and "basis" in e
    rus = [e for e in ed["entries"] if e["assoc"] == "RUS"]
    assert rus and all(e["club"] == 0 and "suspended" in e["reason"] for e in rus)
    # synthetic world: the real title holders are unknown here -> berths vacant, filled from the chains (never invented)
    th = [e for e in ed["entries"] if e["route"].startswith("title_holder")]
    assert th and all(e["club"] == 0 and "UNKNOWN" in e["basis"] for e in th)
    assert ed["moves"] and all("vacancy" in m["reason"] for m in ed["moves"])
    direct = sorted(c for rd in ed["rounds"].values() for c in rd["direct"])
    assert direct == sorted(clubs)
    assert ed["ranking"][0][0] == "ENG" and ed["ranking_status"] == "VERIFIED"
    assert all("estimated_initial" in e["basis"] or e["route"] in ("eps", "replacement") or e["route"].startswith("title_holder")
               for e in ed["entries"] if e["club"]), "initial edition must label its estimated league order"


def test_sanctioned_club_is_excluded_and_the_next_club_takes_the_berth():
    w = _world(4)
    at, ct, cl = w.tables["assocs"], w.tables["comps"], w.tables["clubs"]
    eng = int(at.id[list(at.str_cols["code"]).index("ENG")])
    order, _ = qualification.league_order(w, eng, 2025, True)
    top = order[0]
    w.meta["intl_sanctions"] = {str(top): "test: excluded by a disciplinary body"}
    Simulation(w).run_days(1)
    ed = _ed(w)
    assert top not in [e["club"] for e in ed["entries"]]
    assert any(x["club"] == top and "sanctioned" in x["reason"] for x in ed["excluded"])
    champ = [e for e in ed["entries"] if e["assoc"] == "ENG" and e["route"] == "league:1"][0]
    assert champ["club"] == order[1] and "passed down" in champ["reason"]
    # a club registered with another association never takes this association's berth (no cross-pyramid rule given)
    fra = int(at.id[list(at.str_cols["code"]).index("FRA")])
    other = int(cl.ids()[cl.col("assoc_id") == fra][0])
    ok, why = qualification.eligibility(w, other, eng)
    assert not ok and "registered with FRA" in why


# ------------------------------------------------------------------------------------------------------------- play
def test_full_edition_is_played_and_every_competition_has_a_winner(season):
    ed = _ed(season)
    assert ed["finished"]
    assert all(rd["state"] == intl.DONE for rd in ed["rounds"].values())
    h = season.meta["intl"]["history"]
    for code in ("UCL", "UEL", "UECL"):
        assert len(h[f"UEFA:{code}"]) == 1 and h[f"UEFA:{code}"][0][0] == 2026
    assert check_competition_consistency(season) == [] and check_invariants(season) == []


@pytest.mark.parametrize("comp,games,home", [("UCL", 8, 4), ("UEL", 8, 4), ("UECL", 6, 3)])
def test_league_phase_format(season, comp, games, home):
    w, ed = season, _ed(season)
    rid = f"{comp}-LP"
    cid = w.meta["intl"]["confeds"]["UEFA"]["comps"][comp]
    si = intl.stage_index(REG, rid)
    rows = _rows(w, cid, si=si)
    mt = w.tables["matches"]
    ent = ed["rounds"][rid]["entrants"]
    assert len(ent) == 36 and len(rows) == 36 * games // 2
    g, hm = collections.Counter(), collections.Counter()
    pairs = set()
    for r in rows.tolist():
        h, a = int(mt.cols["home"][r]), int(mt.cols["away"][r])
        g[h] += 1; g[a] += 1; hm[h] += 1
        assert frozenset((h, a)) not in pairs
        pairs.add(frozenset((h, a)))
    assert set(g.values()) == {games} and set(hm.values()) == {home}
    relaxed = [e for e in w.events.pending() if e.type == "IntlDrawConstraintRelaxed" and e.payload["round"] == rid]
    if not relaxed:                                    # country protection: no opponent of the own association
        assoc = intl._assoc_of(w, ent)
        assert all(assoc[a] != assoc[b] for a, b in (tuple(p) for p in pairs))
    order = ed["rounds"][rid]["order"]
    sd = w.tables["standings"]
    srows = np.nonzero((sd.col("comp_id") == cid) & (sd.col("season") == 2026) & (sd.col("stage") == si))[0]
    pts = {int(sd.cols["club_id"][r]): int(sd.cols["pts"][r]) for r in srows.tolist()}
    assert [pts[c] for c in order] == sorted(pts.values(), reverse=True)


def test_qualifying_draws_respect_country_protection(season):
    drawn = [e for e in season.events.pending() if e.type == "IntlRoundDrawn"]
    assert drawn and all(e.payload["country_protection_violations"] == 0 for e in drawn)


def test_flows_between_rounds_and_competitions(season):
    ed = _ed(season)
    R = ed["rounds"]

    def ent(rid):
        return set(R[rid]["entrants"])
    assert set(R["UCL-Q1C"]["losers"]) <= ent("UECL-Q2C")
    assert set(R["UCL-Q2C"]["losers"]) <= ent("UEL-Q3C")
    assert set(R["UCL-Q2L"]["losers"]) <= ent("UEL-Q3M")
    assert set(R["UCL-Q3C"]["losers"]) <= ent("UEL-PO")
    assert set(R["UCL-POC"]["losers"]) | set(R["UCL-Q3L"]["losers"]) | set(R["UCL-POL"]["losers"]) <= ent("UEL-LP")
    assert set(R["UEL-Q1"]["losers"]) <= ent("UECL-Q2M")
    assert set(R["UEL-PO"]["losers"]) <= ent("UECL-LP")
    for comp in ("UCL", "UEL", "UECL"):
        order = R[f"{comp}-LP"]["order"]
        assert R[f"{comp}-R16"]["seeds"] == order[:8]
        assert R[f"{comp}-KPO"]["in"] == order[8:24]
        assert set(order[24:]) <= set(ed["out"])
        assert set(R[f"{comp}-KPO"]["winners"]) | set(order[:8]) == ent(f"{comp}-R16")
    # a club is in at most one league phase, and never twice in one round
    lps = [c for comp in ("UCL", "UEL", "UECL") for c in R[f"{comp}-LP"]["entrants"]]
    assert len(lps) == len(set(lps))
    for rd in R.values():
        assert len(rd["entrants"]) == len(set(rd["entrants"]))


def test_knockout_rules(season):
    w, mt = season, season.tables["matches"]
    for comp in ("UCL", "UEL", "UECL"):
        cid = w.meta["intl"]["confeds"]["UEFA"]["comps"][comp]
        f = _rows(w, cid, si=intl.stage_index(REG, f"{comp}-F"))
        assert len(f) == 1 and mt.cols["neutral"][f[0]] == 1 and mt.cols["legs"][f[0]] == 1
        ko = _rows(w, cid)
        ko = ko[mt.col("tie")[ko] != 0]
        pen = (mt.col("hpen")[ko] != 0) | (mt.col("apen")[ko] != 0)
        assert not np.any(pen & (mt.col("et")[ko] == 0))
    rd = _ed(w)["rounds"]["UCL-R16"]
    seeds = set(rd["seeds"])
    for t in rd["ties"]:
        assert t["b"] in seeds and t["a"] not in seeds          # the league-phase seed hosts the second leg


def test_international_dates_have_priority_and_windows_stay_closed(season):
    w, mt, ct = season, season.tables["matches"], season.tables["comps"]
    rt = runtime(w)
    comps = {int(c) for c in w.meta["intl"]["comp_index"]}
    on_reg, total = 0, 0
    cand = {}                                       # every confederation's regulation dates of every edition in the world
    for ed in w.meta["intl"]["editions"].values():
        reg = intl.regulation(w, ed["confed"])
        for r in reg["rounds"]:
            cid = w.meta["intl"]["confeds"][ed["confed"]]["comps"][r["comp"]]
            cand[(cid, intl.stage_index(reg, r["id"]), ed["season"])] = {d for leg in intl.round_days(reg, r["id"], ed["season"]) for d in leg}
    for r in range(mt.n):
        d = int(mt.cols["day"][r])
        comp = int(mt.cols["comp_id"][r])
        kind = int(ct.cols["kind"][ct.row(comp)])
        if comp in comps:
            assert not nations.in_window(d)
            total += 1
            on_reg += d in cand[(comp, int(mt.cols["stage"][r]), int(mt.cols["season"][r]))]
        elif kind in (0, 1):
            assert not nations.in_window(d)
            for c in (int(mt.cols["home"][r]), int(mt.cols["away"][r])):
                assert d not in rt.confed_blocks(rt.confed_of(c))
    assert total and on_reg / total > 0.97, f"only {on_reg}/{total} international matches on regulation dates"


def test_coefficients_follow_the_simulated_seasons(season):
    w = season
    vals, status = coefficients.association_values(w, "UEFA", 2026)
    assert status == "simulated" and len(vals) > 40
    assert all(round(v, 3) == v for v in vals.values())
    r27, s27 = coefficients.access_ranking(w, "UEFA", 2027)
    r28, s28 = coefficients.access_ranking(w, "UEFA", 2028)
    assert s27.startswith("ESTIMATED") and s28.startswith("mixed")
    assert [c for c, _ in r27] != [c for c, _ in r28] or r27 != r28
    ac = coefficients.association_coefficient(w, "UEFA", 2026)
    ed = _ed(w)
    clubs = [e["club"] for e in ed["entries"] if e["club"]][:40]
    cc = coefficients.club_coefficients(w, "UEFA", 2026, clubs)
    code = intl._assoc_of(w, clubs)
    for c in clubs:
        assert cc[c] >= coefficients._trunc(0.2 * ac[code[c]], 3)
    win = w.meta["intl"]["history"]["UEFA:UCL"][0][1]
    assert coefficients.season_points(w, "UEFA", 2026)["club"][win] > 20


def test_second_edition_uses_simulated_title_holders(season):
    ed = _ed(season, 2027)
    th = {e["route"]: e for e in ed["entries"] if e["route"].startswith("title_holder")}
    ucl = season.meta["intl"]["history"]["UEFA:UCL"][0][1]
    e = th["title_holder:UCL"]
    assert e["club"] == ucl or "qualified through its league" in e["reason"]


# ------------------------------------------------------------------------------------------------------ persistence
@pytest.mark.parametrize("days", [22, 110])
def test_save_load_mid_qualification_and_mid_league_phase_resumes_identically(days):
    w = _world(5)
    Simulation(w).run_days(days)
    tmp = Path(tempfile.mkdtemp(prefix="fu_intl_"))
    try:
        save_world(w, tmp / "s")
        w2, _ = load_world(tmp / "s")
        assert w2.state_hash() == w.state_hash()
        Simulation(w).run_days(45)
        Simulation(w2).run_days(45)
        assert w2.state_hash() == w.state_hash()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_draws_are_deterministic():
    a, b = _world(7), _world(7)
    Simulation(a).run_days(70)
    Simulation(b).run_days(70)
    for rid in ("UCL-Q1C", "UCL-LP", "UECL-Q2M"):
        assert _ed(a)["rounds"][rid] == _ed(b)["rounds"][rid]
    assert a.state_hash() == b.state_hash()


# ------------------------------------------------------------------------------------------------------------- units
@pytest.mark.parametrize("per_pot,pots", [(2, 4), (1, 6)])
def test_swiss_draw_and_matchdays(per_pot, pots):
    base = ["ENG"] * 5 + ["ESP"] * 4 + ["ITA"] * 4 + ["GER"] * 4 + ["FRA"] * 3 + ["POR"] * 2 + ["NED"] * 2 + ["BEL"] * 2 + list("ABCDEFGHIJ")
    for seed in range(4):
        codes = [base[i] for i in np.random.default_rng(100 + seed).permutation(36)]
        clubs = list(range(1, 37))
        assoc = {c: codes[c - 1] for c in clubs}
        rng = np.random.default_rng(seed)
        m, ms = swiss.draw(rng, clubs, assoc, pots, per_pot, 2, [["ENG", "ESP"]])
        assert ms == 2
        md = swiss.matchdays(rng, m, pots * per_pot)
        deg, home, opp = collections.Counter(), collections.Counter(), collections.defaultdict(collections.Counter)
        size = 36 // pots
        pot = {c: (c - 1) // size for c in clubs}
        per = collections.defaultdict(collections.Counter)
        for h, a in m:
            deg[h] += 1; deg[a] += 1; home[h] += 1
            assert assoc[h] != assoc[a] and {assoc[h], assoc[a]} != {"ENG", "ESP"}
            opp[h][assoc[a]] += 1; opp[a][assoc[h]] += 1
            per[h][pot[a]] += 1; per[a][pot[h]] += 1
        assert set(deg.values()) == {pots * per_pot} and set(home.values()) == {pots * per_pot // 2}
        assert all(max(v.values()) <= 2 for v in opp.values())
        assert all(set(v.values()) == {per_pot} and len(v) == pots for v in per.values())
        assert len({frozenset(x) for x in m}) == len(m)
        for r in md:
            cs = [c for e in r for c in m[e]]
            assert len(cs) == len(set(cs)) == 36


def test_called_up_players_are_away_from_their_clubs():
    w, _ = generate_world("small", seed=2)
    sim = Simulation(w)
    sim.run_days(2)
    rt = runtime(w)
    nt = w.tables["nteams"]
    teams = [int(t) for t in nt.ids()[:6]]
    nations.callup(w, teams, w.calendar.today + 7, reset=False, force=True)
    w.version += 1
    rt.refresh()
    pt = w.tables["persons"]
    called = set(int(p) for p in w.tables["nt_squad"].col("person_id"))
    moved = 0
    for c, g in rt.grp.items():
        if nt.has(c):
            continue
        ids = {int(pt.id[r]) for r in g.tolist()}
        if ids & called:
            assert len(g) < nations.MIN_CLUB_SQUAD + len(ids & called)   # only clubs that would drop below the minimum keep them
        moved += 1
    assert moved


def test_autumn_seasons_end_by_the_end_of_may_unless_the_regulation_says_otherwise():
    s = schedule.season_start_day(2026, 8, 0)
    _, last = schedule.season_window(2026, 8, 0, s)
    assert dt.date.fromordinal(last) <= dt.date(2027, 5, 31)
    _, last = schedule.season_window(2026, 8, 0, s, season_end="06-06")
    assert dt.date.fromordinal(last) == dt.date(2027, 6, 6)
    s = schedule.season_start_day(2026, 3, 0)                # calendar-year season: no cap
    _, last = schedule.season_window(2026, 3, 0, s)
    assert dt.date.fromordinal(last).year == 2027


def test_a_match_booked_after_todays_matches_keeps_the_minimum_rest_also_after_reload():
    """Stress finding 2026-12-04 (full real world, 2028): a round drawn after the day's matches booked a club for the next day,
    because the played day was dropped from the conflict map. Played matches of today/yesterday must still block tomorrow."""
    w = _world(6)
    sim = Simulation(w)
    mt = w.tables["matches"]
    for _ in range(60):
        sim.run_days(1)
        played = np.nonzero((mt.col("status") == 1) & (mt.col("day") == w.calendar.today - 1))[0]
        played = played if len(played) else np.nonzero((mt.col("status") == 1) & (mt.col("day") == w.calendar.today))[0]
        if len(played):
            break
    assert len(played)
    last = int(mt.cols["day"][played[0]])
    club = int(mt.cols["home"][played[0]])
    rt = runtime(w)
    assert rt.free_day([club], last + 1) >= last + 2
    tmp = Path(tempfile.mkdtemp(prefix="fu_intl_rest_"))
    try:
        save_world(w, tmp / "s")
        w2, _ = load_world(tmp / "s")
        assert runtime(w2).free_day([club], last + 1) >= last + 2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
