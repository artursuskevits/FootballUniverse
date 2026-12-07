import numpy as np

from footballuniverse.competitions import runtime
import pytest

from footballuniverse import cups as C
from footballuniverse import nations as N
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ROLE_STAFF, STAFF_NT_COACH


@pytest.fixture(scope="module")
def world():
    w, _ = generate_world("small", seed=5)
    Simulation(w).run_days(5 * 365)
    return w


def test_every_association_has_a_team_and_a_head_coach(world):
    nt, at, pt = world.tables["nteams"], world.tables["assocs"], world.tables["persons"]
    assert nt.n == at.n == 211
    assert set(nt.col("assoc_id").tolist()) == set(at.ids().tolist())
    for i in range(nt.n):
        r = pt.row(int(nt.cols["coach"][i]))
        assert pt.cols["role"][r] == ROLE_STAFF and pt.cols["staff_role"][r] == STAFF_NT_COACH
        assert pt.cols["nation_assoc"][r] == nt.cols["assoc_id"][i]
    assert np.isin(nt.col("active"), (0, 1)).all()


def test_squads_use_existing_club_players_without_duplicates(world):
    ps, nt, pt = world.tables["pstats"], world.tables["nteams"], world.tables["persons"]
    m = np.isin(ps.col("club_id"), nt.ids()) & (ps.col("apps") > 0)
    assert m.sum() > 1000
    pers = ps.col("person_id")[m]
    assert all(pt.has(int(p)) for p in np.unique(pers))
    assert not (pt.cols["staff_role"][[pt.row(int(p)) for p in np.unique(pers)]] == STAFF_NT_COACH).any()   # capped = real players


def test_players_are_eligible_and_competitively_tied_to_one_team(world):
    ps, nt, pt, cz = world.tables["pstats"], world.tables["nteams"], world.tables["persons"], world.tables["citizen"]
    team_assoc = dict(zip(nt.ids().tolist(), nt.col("assoc_id").tolist()))
    cit = {}
    for p, a in zip(cz.col("person_id").tolist(), cz.col("assoc_id").tolist()):
        cit.setdefault(p, set()).add(a)
    fr = N.friendly_comp(world)
    tied = {}
    m = np.nonzero(np.isin(ps.col("club_id"), nt.ids()) & (ps.col("apps") > 0))[0]
    for i in m.tolist():
        p, t = int(ps.cols["person_id"][i]), int(ps.cols["club_id"][i])
        a = team_assoc[t]
        assert a == int(pt.cols["nation_assoc"][pt.row(p)]) or a in cit.get(p, set()), "ineligible player capped"
        if int(ps.cols["comp_id"][i]) != fr:
            assert tied.setdefault(p, t) == t, "player played competitively for two national teams"


def test_no_club_match_inside_international_windows_and_no_double_booking(world):
    mt, ct = world.tables["matches"], world.tables["comps"]
    kind = np.array([int(ct.cols["kind"][ct.row(int(c))]) for c in np.unique(mt.col("comp_id"))])
    k3 = set(np.unique(mt.col("comp_id"))[kind == 3].tolist())
    club_rows = np.nonzero(~np.isin(mt.col("comp_id"), list(k3)))[0]
    # windows close every club calendar; a finals tournament closes its own confederation's clubs (the World Cup: all)
    rt = runtime(world)
    assert not any(N.in_window(int(d)) for d in np.unique(mt.col("day")[club_rows]))
    for r in club_rows.tolist():
        d = int(mt.cols["day"][r])
        for c in (int(mt.cols["home"][r]), int(mt.cols["away"][r])):
            assert d not in rt.confed_blocks(rt.confed_of(c)), "club match inside its own confederation's tournament block"
    blocks = N.tournament_blocks(world)
    assert blocks and all(a < b for _, a, b, _, _ in blocks)
    assert check_competition_consistency(world) == [] and check_invariants(world) == []


def test_world_championship_edition_is_complete(world):
    cu, ct, mt, sd = world.tables["cups"], world.tables["comps"], world.tables["matches"], world.tables["standings"]
    wc = [i for i in range(cu.n) if cu.cols["ctype"][i] == C.CUP_NT_FINAL and ct.str_cols["name"][ct.row(int(cu.cols["comp_id"][i]))] == "FIFA World Cup"]
    assert wc, "no World Cup started within 5 years"                # E6: real name and calendar (2030: 8 Jun - 21 Jul)
    i = wc[0]
    assert cu.cols["entrants"][i] == 48 and cu.cols["ngroups"][i] == 12 and cu.cols["state"][i] == 1
    comp, season = int(cu.cols["comp_id"][i]), int(cu.cols["season"][i])
    assert season % 4 == 2
    n = int(((mt.col("comp_id") == comp) & (mt.col("season") == season)).sum())
    assert n == 12 * 6 + 31                                        # 12 groups x 6 + 32-team knockout
    assert cu.cols["winner"][i] != cu.cols["runner"][i]
    assert (mt.col("neutral")[(mt.col("comp_id") == comp) & (mt.col("season") == season)] == 1).all()


def test_qualifiers_feed_the_finals_and_seeding_is_marked(world):
    nq, ed = world.tables["nt_qual"], world.tables["nt_edition"]
    # E6 adds play-off entrants/winners, invited guests and Nations League places (nations.VIA_NAMES)
    assert nq.n > 0 and set(nq.col("via").tolist()) <= set(N.VIA_NAMES)
    assert (ed.col("phase") >= 0).all()


def test_elo_is_zero_sum_and_responds_to_results(world):
    nt = world.tables["nteams"]
    assert nt.col("games").sum() > 1000
    played = nt.col("games") > 0
    assert nt.col("elo")[played].std() > 20
    w0, _ = generate_world("small", seed=5)
    Simulation(w0).run_days(2)
    assert abs(float(nt.col("elo").sum()) - float(w0.tables["nteams"].col("elo").sum())) < 0.5


def test_friendlies_do_not_touch_standings(world):
    sd, ct = world.tables["standings"], world.tables["comps"]
    fr = N.friendly_comp(world)
    assert not (sd.col("comp_id") == fr).any()


def test_reload_during_qualifiers_equals_continuous(tmp_path):
    cont, _ = generate_world("small", seed=21)
    Simulation(cont).run_days(1000)
    w, _ = generate_world("small", seed=21)
    Simulation(w).run_days(600)
    assert (w.tables["cups"].col("ctype") == C.CUP_NT_QUAL).any()
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    Simulation(w2).run_days(400)
    assert w2.state_hash() == cont.state_hash()


def test_national_teams_reproducible():
    a, _ = generate_world("tiny", seed=3)
    b, _ = generate_world("tiny", seed=3)
    Simulation(a).run_days(900)
    Simulation(b).run_days(900)
    assert a.state_hash() == b.state_hash()


def _team(w, code):
    N.init(w)
    at, nt = w.tables["assocs"], w.tables["nteams"]
    a = int(at.id[list(at.str_cols["code"]).index(code)])
    return a, int(nt.ids()[nt.col("assoc_id") == a][0])


def _retire_nationals(w, a):
    """Make association ``a`` have no eligible real players (birth nation or citizenship)."""
    pt, cz = w.tables["persons"], w.tables["citizen"]
    for r in np.nonzero((pt.col("nation_assoc") == a) & (pt.col("staff_role") == 0))[0].tolist():
        pt.cols["nation_assoc"][r] = 0
    if cz.n:
        cz.cols["assoc_id"][np.nonzero(cz.col("assoc_id") == a)[0]] = 0
    w.version += 1


def test_short_team_gets_back_dual_nationals_a_stronger_team_can_replace():
    """D-039 repair: a stronger team called up dual nationals first; the short team gets them back while the stronger
    team replaces each of them from its own pool. Nobody is in two squads; no synthetic player is needed."""
    from footballuniverse.ids import Kind
    w, _ = generate_world("tiny", seed=4)
    pt, cz, nt, sq = w.tables["persons"], w.tables["citizen"], w.tables["nteams"], w.tables["nt_squad"]
    a, ta = _team(w, "LIE")
    b, tb = _team(w, "GER")
    _retire_nationals(w, a)
    rows, assoc = N.eligible_pairs(w)
    gb = rows[assoc == b]
    best = gb[np.argsort(-pt.cols["ability"][gb])][:16]
    cz.append(w.ids.allocate_many(Kind.RECORD, len(best)), person_id=pt.ids()[best], assoc_id=a, basis=1, since=w.calendar.today)
    nt.cols["active"][nt.row(ta)] = 1
    nt.cols["elo"][nt.row(tb)] = 2000.0
    nt.cols["elo"][nt.row(ta)] = 1000.0
    got = N.callup(w, [tb, ta], w.calendar.today + 7)
    assert set(got) == {ta, tb}
    sa = set(sq.col("person_id")[sq.col("team_id") == ta].tolist())
    sb = set(sq.col("person_id")[sq.col("team_id") == tb].tolist())
    assert not (sa & sb) and len(sb) == 23
    duals = set(pt.ids()[best].tolist())
    singles = set(pt.ids()[gb].tolist()) - duals
    assert singles <= sb                                        # the stronger team used all its own players first
    back = duals - sb
    assert len(back) == 16 - (23 - len(singles)) and back <= sa  # every dual national it could spare went to the short team
    assert [e for e in w.events.pending() if e.type == "NationalPoolRepaired"]
    fill = [e.payload["players"] for e in w.events.pending() if e.type == "SyntheticNationalPoolPlayers"]
    assert sum(map(len, fill)) == max(0, N.MIN_POOL - len(back))   # synthetic players only for the real shortfall


def test_team_without_real_coverage_gets_labelled_synthetic_players_once():
    w, _ = generate_world("tiny", seed=4)
    pt, nt, sq = w.tables["persons"], w.tables["nteams"], w.tables["nt_squad"]
    a, ta = _team(w, "SMR")
    _retire_nationals(w, a)
    nt.cols["active"][nt.row(ta)] = 1
    n0 = pt.n
    assert N.callup(w, [ta], w.calendar.today + 7) == [ta]
    fill = {int(p) for p, x in w.meta["nt_pool_fill"].items() if x == a}
    assert len(fill) == N.MIN_POOL and pt.n == n0 + N.MIN_POOL
    for p in fill:
        r = pt.row(p)
        assert pt.cols["origin"][r] == 0 and pt.cols["club_id"][r] == 0 and pt.cols["nation_assoc"][r] == a
    assert set(sq.col("person_id")[sq.col("team_id") == ta].tolist()) == fill
    ev = [e for e in w.events.pending() if e.type == "SyntheticNationalPoolPlayers"]
    assert len(ev) == 1 and "synthetic" in ev[0].payload["label"]
    N.callup(w, [ta], w.calendar.today + 7)                     # the next window reuses them: no new persons
    assert pt.n == n0 + N.MIN_POOL


def test_match_without_a_squad_triggers_emergency_callup_not_a_forfeit():
    """Replaces the D-036 0-3 forfeit: a national team that reaches a match without a squad is called up on the spot."""
    from footballuniverse import competitions as K
    w, _ = generate_world("tiny", seed=4)
    sim = Simulation(w)
    nt, mt, sq = w.tables["nteams"], w.tables["matches"], w.tables["nt_squad"]
    victim = None
    for _ in range(800):                                         # the next national-team match that is still to be played
        sim.run_days(1)
        pend = np.nonzero((mt.col("status") == 0) & np.isin(mt.col("home"), nt.ids()) & (mt.col("tie") == 0))[0]
        if len(pend):
            r = pend[np.argmin(mt.col("day")[pend])]
            victim, mid, r, day = int(mt.cols["home"][r]), int(mt.ids()[r]), int(r), int(mt.cols["day"][r])
            break
    assert victim is not None
    sim.run_days(day - w.calendar.today)                         # stop just before the match day
    keep = sq.col("team_id") != victim                           # the squad disappears (e.g. withdrawn call-ups)
    ids, t, p, u = sq.ids()[keep].copy(), sq.col("team_id")[keep].copy(), sq.col("person_id")[keep].copy(), sq.col("until")[keep].copy()
    sq.n = 0
    sq.append(ids, team_id=t, person_id=p, until=u)
    w.version += 1
    K.runtime(w).lu.pop(victim, None)
    while int(mt.ids()[r]) == mid and mt.cols["status"][r] == 0:
        sim.run_days(1)
    assert not [e for e in w.events.pending() if e.type == "Forfeits"]
    assert (sq.col("team_id") == victim).any()
    ps = w.tables["pstats"]
    assert ((ps.col("club_id") == victim) & (ps.col("apps") > 0)).sum() >= 11
    assert check_invariants(w) == [] and check_competition_consistency(w) == []


def test_team_inactive_after_its_pool_shrank_is_still_completed_when_it_has_a_match():
    # 2026-12-04 (real world, third season): Turkmenistan entered a competition, its pool then fell below MIN_POOL (flag active
    # recomputed to 0) and the match-day emergency call-up skipped it -> "team has no players to field". A forced call-up completes it.
    w, _ = generate_world("tiny", seed=4)
    a, ta = _team(w, "SMR")
    _retire_nationals(w, a)
    w.tables["nteams"].cols["active"][w.tables["nteams"].row(ta)] = 0
    assert N.callup(w, [ta], w.calendar.today + 7) == []                 # an inactive team without a match is never padded
    assert N.callup(w, [ta], w.calendar.today + 7, force=True) == [ta]   # with a scheduled match it is (labelled synthetic)
