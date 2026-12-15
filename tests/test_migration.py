"""v0.5: routes follow what happened to the signings; standing of the leagues shows in what a player asks."""
import numpy as np
import pytest

from footballuniverse import contracts, knowledge, migration
from footballuniverse.ids import Kind
from footballuniverse.state import ACTIVE, ROLE_PLAYER
from worldcache import world_after

pytestmark = pytest.mark.slow


def _moves(w, buyer, seller, minutes):
    """Signings from ``seller`` to ``buyer`` a year and a half ago, who then played ``minutes`` each."""
    pt, ct, tr, st = w.tables["persons"], w.tables["clubs"], w.tables["transfers"], w.tables["pstats"]
    who = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0][:6]
    n = len(who)
    tr.append(w.ids.allocate_many(Kind.RECORD, n), person_id=pt.id[who], from_club=ct.id[seller], to_club=ct.id[buyer],
              fee=0, value=0, addon=0, day=w.calendar.today - 500, kind=0, sellon=0, installments=0)
    if minutes:
        st.append(w.ids.allocate_many(Kind.RECORD, n), person_id=pt.id[who], club_id=ct.id[buyer], comp_id=ct.cols["comp_id"][buyer],
                  season=int(w.tables["assocs"].cols["season_year"][0]), minutes=np.full(n, minutes))
    w._knowledge = None
    return who


def _pair(w):
    ct = w.tables["clubs"]
    rows = np.nonzero((ct.col("comp_id") != 0) & (ct.col("team_type") == 0))[0]
    buyer = int(rows[0])
    seller = int(next(r for r in rows if ct.cols["assoc_id"][r] != ct.cols["assoc_id"][buyer]))
    return buyer, seller, int(ct.cols["assoc_id"][seller])


@pytest.mark.parametrize("minutes,sign", [(2000, 1), (0, -1)])
def test_a_route_is_opened_by_success_and_narrowed_by_failure(minutes, sign):
    w = world_after(40)
    ct = w.tables["clubs"]
    buyer, seller, source = _pair(w)
    _moves(w, buyer, seller, minutes)
    migration.yearly(w)
    score = migration.routes_of(w, int(ct.id[buyer])).get(source, 0.0)
    assert score * sign > 0.3
    seen = knowledge.network(w, int(ct.id[buyer])).get(source, 0.0)
    w.meta["routes"] = {}
    w._knowledge = None
    plain = knowledge.network(w, int(ct.id[buyer])).get(source, 0.0)
    assert (seen - plain) * sign > 0


def test_a_player_asks_more_to_drop_into_a_weaker_league():
    w = world_after(40)
    ct, pt, e = w.tables["clubs"], w.tables["persons"], w.tables["economy"]
    buyer, seller, source = _pair(w)
    p = np.nonzero((pt.col("club_id") == ct.id[seller]) & (pt.col("role") == ROLE_PLAYER))[0][:3]
    at = {int(a): k for k, a in enumerate(e.col("assoc_id"))}
    here, there = at[source], at[int(ct.cols["assoc_id"][buyer])]
    e.cols["league_rep"][here], e.cols["league_rep"][there] = 80.0, 40.0
    down = migration.reluctance(w, p, np.full(len(p), buyer))
    e.cols["league_rep"][here], e.cols["league_rep"][there] = 40.0, 80.0
    up = migration.reluctance(w, p, np.full(len(p), buyer))
    assert (down > 1.3).all() and (up < 1.0).all()
    assert (migration.reluctance(w, p, np.full(len(p), seller)) == 1.0).all()


def test_a_foreigner_who_has_just_arrived_is_trusted_less_and_it_fades():
    from footballuniverse import migration
    w = world_after(420)
    ct, pt, at = w.tables["clubs"], w.tables["persons"], w.tables["assocs"]
    from footballuniverse import academy
    squads = academy._club_players(w)[1]
    cid = next(c for c, r in squads.items() if len(r) >= 18 and ct.has(c) and ct.cols["team_type"][ct.row(c)] == 0)
    rows = squads[cid]
    home = int(ct.cols["assoc_id"][ct.row(cid)])
    other = next(int(a) for a in at.ids() if int(a) != home)
    p = rows[:2]
    pt.cols["nation_assoc"][p[0]], pt.cols["nation_assoc"][p[1]] = other, home        # one foreigner, one local
    pt.cols["moved_day"][p] = w.calendar.today - 10
    pen = migration.settling(w, p, np.full(2, cid))
    assert pen[0] > 0.5 and pen[1] == 0
    pt.cols["moved_day"][p] = w.calendar.today - 150
    later = migration.settling(w, p, np.full(2, cid))
    assert 0 < later[0] < pen[0]
    pt.cols["moved_day"][p] = w.calendar.today - 500
    assert migration.settling(w, p, np.full(2, cid)).max() == 0
    assert migration.settling(w, p, np.zeros(2, dtype=np.int64)).max() == 0         # not a club of the world: nothing to settle into
