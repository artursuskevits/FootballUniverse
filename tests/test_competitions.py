import numpy as np
import pytest

from footballuniverse import matchday, nations, tactics
from footballuniverse.competition_checks import check_competition_consistency
from footballuniverse.competitions import (RULES, league_rounds, round_robin, runtime, season_label_for)
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation


@pytest.mark.parametrize("n", [2, 3, 4, 5, 8, 11, 16, 20])
def test_round_robin_every_pair_exactly_once_per_leg(n):
    rounds = round_robin(n)
    pairs = [tuple(sorted(p)) for r in rounds for p in r.tolist()]
    assert len(pairs) == n * (n - 1) // 2 and len(set(pairs)) == len(pairs)
    for r in rounds:
        flat = r.ravel().tolist()
        assert len(flat) == len(set(flat))
    home = np.zeros(n, int)
    for r in league_rounds(n):
        for h, _ in r.tolist():
            home[h] += 1
    assert (home == n - 1).all()


@pytest.fixture(scope="module")
def played_world():
    w, _ = generate_world("small", seed=7)
    Simulation(w).run_days(3 * 365)
    return w


def test_all_associations_participate(played_world):
    w = played_world
    mt, ct, at = w.tables["matches"], w.tables["comps"], w.tables["assocs"]
    comp_assoc = dict(zip(ct.ids().tolist(), ct.col("assoc_id").tolist()))
    got = {comp_assoc[c] for c in np.unique(mt.col("comp_id")).tolist()}
    got.discard(0)                      # continental competitions have no association
    assert got == set(at.ids().tolist()) and len(got) == 211


def test_calendars_differ_and_seasons_are_not_calendar_years(played_world):
    w = played_world
    assert len(set(w.tables["assocs"].col("start_month").tolist())) >= 6
    mt = w.tables["matches"]
    comps = np.unique(mt.col("comp_id"))
    labels = set()
    for c in comps.tolist():
        s = int(mt.col("season")[np.nonzero(mt.col("comp_id") == c)[0][0]])
        labels.add("/" in season_label_for(w, c, s))
    assert labels == {True, False}
    first_days = {int(mt.col("day")[mt.col("comp_id") == c].min()) for c in comps.tolist()}
    assert len(first_days) > 20


def test_standings_stats_and_results_consistent(played_world):
    assert check_competition_consistency(played_world) == []
    assert check_invariants(played_world) == []


def test_plausible_football(played_world):
    mt = played_world.tables["matches"]
    pl = mt.col("status") == 1
    hg, ag = mt.col("hg")[pl].astype(int), mt.col("ag")[pl].astype(int)
    assert 2.2 < (hg + ag).mean() < 3.4
    assert 0.38 < (hg > ag).mean() < 0.55 and (hg > ag).mean() > (ag > hg).mean()
    assert 0.18 < (hg == ag).mean() < 0.33


def test_season_close_results_and_promotion_relegation(played_world):
    w = played_world
    sr, cl = w.tables["season_results"], w.tables["clubs"]
    assert sr.n > 0
    assert (sr.col("move") == 1).sum() == (sr.col("move") == -1).sum() > 0
    top = {}
    for c, s, pos, pts in zip(sr.col("comp_id").tolist(), sr.col("season").tolist(), sr.col("pos").tolist(), sr.col("pts").tolist()):
        top.setdefault((c, s), []).append((pos, pts))
    for rows in top.values():
        rows.sort()
        assert rows[0][1] == max(p for _, p in rows)
    assert (cl.col("comp_id")[cl.col("borrowed") == 0] != 0).all()      # youth entry teams are not league clubs
    sd = w.tables["standings"]
    per = {}
    for c, s in zip(sd.col("comp_id").tolist(), sd.col("season").tolist()):
        per[(c, s)] = per.get((c, s), 0) + 1
    by_comp = {}
    for (c, s), n in per.items():
        by_comp.setdefault(c, set()).add(n)
    # competition sizes conserved across seasons. National-team qualifiers are the one exception since stage E6: the real
    # automatic qualifiers (hosts) differ per edition and do not play, so their size is checked against that rule instead.
    ed = w.tables["nt_edition"]
    quals = {int(c): (int(p), int(cf)) for c, p, cf, e in zip(ed.col("comp_id"), ed.col("parent"), ed.col("confed_id"), ed.col("etype")) if e == 1}
    # youth and reserve entry is decided each season (who can field an eligible squad), so their size is not conserved
    ct = w.tables["comps"]
    open_entry = {int(c) for c, k in zip(ct.ids(), ct.col("kind")) if k in (8, 9)}
    assert all(len(v) == 1 for c, v in by_comp.items() if c not in quals and c not in open_entry)
    for (c, s), n in per.items():
        if c in quals:
            parent, confed = quals[c]
            auto = set(nations.edition_meta(w, parent, s).get("auto", []))
            assert n == len(nations._active_teams(w, confed, exclude=auto)), (c, s)


def test_formations_vary_not_only_442(played_world):
    w = played_world
    rt = runtime(w)
    rt.refresh()
    ids = w.tables["clubs"].ids()[:300]
    ids = ids[[len(rt.grp.get(int(c), ())) >= 11 for c in ids.tolist()]]
    forms = set(matchday.select(rt, ids, np.zeros(len(ids), dtype=np.int64))["form"].tolist())
    assert len(forms) >= 4 and len(tactics.FORM_NAMES) >= 6


def test_player_stats_split_by_club_competition_season(played_world):
    ps = played_world.tables["pstats"]
    keys = set(zip(ps.col("person_id").tolist(), ps.col("club_id").tolist(), ps.col("comp_id").tolist(),
                   ps.col("season").tolist()))
    assert len(keys) == ps.n
    assert len(set(ps.col("season").tolist())) >= 2


def test_reload_mid_season_matches_continuous(tmp_path):
    cont, _ = generate_world("tiny", seed=11)
    Simulation(cont).run_days(500)
    w, _ = generate_world("tiny", seed=11)
    Simulation(w).run_days(237)
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    Simulation(w2).run_days(500 - 237)
    assert w2.state_hash() == cont.state_hash()
    assert check_competition_consistency(w2) == []


def test_rules_constants():
    assert RULES.win == 3 and RULES.draw == 1
