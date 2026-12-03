import numpy as np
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
    assert not any(N.is_blackout(int(d)) for d in np.unique(mt.col("day")[club_rows]))
    assert check_competition_consistency(world) == [] and check_invariants(world) == []


def test_world_championship_edition_is_complete(world):
    cu, ct, mt, sd = world.tables["cups"], world.tables["comps"], world.tables["matches"], world.tables["standings"]
    wc = [i for i in range(cu.n) if cu.cols["ctype"][i] == C.CUP_NT_FINAL and ct.str_cols["name"][ct.row(int(cu.cols["comp_id"][i]))] == "World Championship"]
    assert wc, "no World Championship started within 5 years"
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
    assert nq.n > 0 and set(nq.col("via").tolist()) <= {0, 1, 2}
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


def test_a_national_team_without_a_squad_forfeits_0_3_instead_of_stopping_the_world(monkeypatch):
    from footballuniverse import competitions as K
    w, _ = generate_world("tiny", seed=4)
    sim = Simulation(w)
    nt, mt = w.tables["nteams"], w.tables["matches"]
    victim = None
    for _ in range(800):                                         # find the next national-team match that is still to be played
        sim.run_days(1)
        pend = np.nonzero((mt.col("status") == 0) & np.isin(mt.col("home"), nt.ids()) & (mt.col("tie") == 0))[0]
        if len(pend):
            r = pend[np.argmin(mt.col("day")[pend])]
            victim, mid, r = int(mt.cols["home"][r]), int(mt.ids()[r]), int(r)
            break
    assert victim is not None
    real = K.build_lineup
    monkeypatch.setattr(K, "build_lineup", lambda rt, cid, c, s: None if cid == victim else real(rt, cid, c, s))
    K.runtime(w).lu.pop(victim, None)
    while int(mt.ids()[r]) == mid and mt.cols["status"][r] == 0:              # the matches table is not id-indexed: follow the row
        sim.run_days(1)
    ev = [e for e in w.events.pending() if e.type == "Forfeits"]
    assert ev and mid in ev[0].payload["matches"] and ev[0].payload["score"] == "0-3"
    assert (int(mt.cols["hg"][r]), int(mt.cols["ag"][r])) == (0, 3)
    assert check_invariants(w) == [] and check_competition_consistency(w) == []
