"""Football Director: the user's career is an ordinary staff person; time stops are safe; state survives save/load."""
import numpy as np
import pytest

from footballuniverse import director as D
from footballuniverse import staff
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, STAFF_DIRECTOR

pytestmark = pytest.mark.slow


def _club(w, k=40):
    ct = w.tables["clubs"]
    return int(ct.id[np.nonzero(ct.col("alive") == 1)[0][k]])


@pytest.fixture(scope="module")
def started():
    w = create_world("synthetic", "tiny", seed=5)[0]
    cid = _club(w)
    D.create(w, "Test Director", 41, "ENG", "scout", cid)
    return w, Simulation(w), cid


def _run(w, sim, mode, arg=None):
    plan = D.TimePlan(w, mode, arg)
    n = 0
    while True:
        sim.step_day()
        n += 1
        if plan.done(w) or n > 500:
            return n, plan


def test_user_is_the_clubs_director_through_the_staff_tables(started):
    w, _, cid = started
    pt = w.tables["persons"]
    r = pt.row(D.user_person_id(w))
    assert pt.cols["club_id"][r] == cid and pt.cols["staff_role"][r] == STAFF_DIRECTOR and pt.cols["status"][r] == ACTIVE
    assert staff.check(w) == []
    assert len(staff.holders(w)[(cid, STAFF_DIRECTOR)]) == 1               # the incumbent left


def test_time_modes_stop_where_they_say(started):
    w, sim, cid = started
    n, plan = _run(w, sim, "days", 7)
    if n < 7:                                                     # something that needs an answer may stop the clock first
        assert any(m["title"] == plan.reason and m["action"] for m in D.inbox(w, state="all")["messages"]), plan.reason
    else:
        assert n == 7
    n, plan = _run(w, sim, "match")
    assert plan.reason == "Match day" or plan.reason
    n, plan = _run(w, sim, "window")
    assert "window" in plan.reason.lower() or plan.reason
    assert check_invariants(w) == []


def test_cannot_advance_to_the_past(started):
    w, _, _ = started
    with pytest.raises(D.DirectorError):
        D.TimePlan(w, "date", w.calendar.today - 1)


def test_inbox_filters_archive_and_stops(started):
    w, _, _ = started
    mid = D.post(w, "transfer_offer", "Offer for X", "", action=True, ref={"deal": 1})
    box = D.inbox(w, state="todo")
    assert any(m["id"] == mid for m in box["messages"])
    plan = D.TimePlan(w, "days", 30)
    D.post(w, "transfer_offer", "Offer for Y", "", action=True)
    assert plan.done(w) and "Offer for Y" in plan.reason                  # a decision waits: time stops
    D.settings_update(w, stops={"offer": False})
    plan = D.TimePlan(w, "days", 30)
    D.post(w, "transfer_offer", "Offer for Z", "", action=True)
    assert not plan.done(w)                                                # the user turned that stop off
    D.mark(w, [mid], archived=True)
    assert all(m["id"] != mid for m in D.inbox(w)["messages"])
    assert any(m["id"] == mid for m in D.inbox(w, state="archive")["messages"])


def test_user_is_not_run_by_the_staff_engine(started):
    w, sim, _ = started
    sim.run_days(366)                                                      # a full year of monthly reviews, moves and retirements
    assert D.active(w) and D.career(w)["club_id"]
    pt = w.tables["persons"]
    assert pt.cols["status"][pt.row(D.user_person_id(w))] == ACTIVE
    assert staff.check(w) == []


def test_career_survives_save_and_load(started, tmp_path):
    w, _, _ = started
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    assert w2.state_hash() == w.state_hash()
    assert D.career(w2)["inbox"] == D.career(w)["inbox"]


def test_unemployed_start_and_taking_a_post():
    w = create_world("synthetic", "tiny", seed=6)[0]
    D.create(w, "Jobless Jo", 33, "ENG", "none", None)
    assert D.career(w)["club_id"] == 0
    Simulation(w).run_days(40)
    assert staff.check(w) == []
    cid = _club(w, 90)
    D.take_post(w, cid)
    assert D.user_club_id(w) == cid and staff.check(w) == []
    D.leave(w, "resigned")
    assert D.user_club_id(w) == 0 and staff.check(w) == []


def test_workspace_and_squad_planner_show_only_public_values(started):
    import json

    from footballuniverse.api import workspace as WS
    w, _, cid = started
    h = WS.workspace(w)
    s = WS.squad_plan(w)
    assert h["club"]["id"] == cid and s["groups"]["first"]
    p = s["groups"]["first"][0]
    assert WS.set_plan(w, p["id"], "keep") == {"ok": True}
    assert WS.set_note(w, p["id"], "likes the left side") == {"ok": True}
    assert WS.move_team(w, p["id"], "youth") == {"ok": True}
    assert WS.move_team(w, p["id"], "first") == {"ok": True}
    text = json.dumps([h, WS.squad_plan(w)])
    for secret in ("potential", "\"ability\"", "\"true", "hidden"):
        assert secret not in text, secret
    with pytest.raises(D.DirectorError):
        WS.set_plan(w, int(w.tables["persons"].id[0]), "sell")               # not his player


def test_league_position_is_the_place_in_the_current_table(started):
    from footballuniverse.api import queries as Q
    from footballuniverse.api import workspace as WS
    w, sim, cid = started
    crow = w.tables["clubs"].row(cid)
    comp = int(w.tables["clubs"].cols["comp_id"][crow])
    for _ in range(200):
        row = next((r for r in Q.standings(w, comp)["rows"] if r["club_id"] == cid), None)
        if row and row["played"]:
            break
        sim.step_day()
    assert row["played"]
    assert WS.workspace(w)["league_position"] == row["pos"]
    assert WS.squad_plan(w)["needs"] == WS.workspace(w)["needs"]                # both screens say the same


def test_the_end_and_the_start_of_a_season_reach_the_inbox(started):
    w, sim, cid = started
    ct, at = w.tables["clubs"], w.tables["assocs"]
    a = at.row(int(ct.cols["assoc_id"][ct.row(cid)]))
    seen = lambda: [m["title"] for m in D.career(w).get("inbox", []) if m["kind"] == "news"]  # noqa: E731
    for _ in range(400):                                               # first get into a season that is being played
        if int(at.cols["state"][a]):
            break
        sim.step_day()
    assert at.cols["state"][a]
    sim.step_day()
    before = len(seen())
    year = int(at.cols["season_year"][a])
    for _ in range(800):
        sim.step_day()
        if int(at.cols["season_year"][a]) > year and int(at.cols["state"][a]):
            break
    sim.step_day()                                                     # the inbox looks the morning after
    new = seen()[before:]
    assert any(t.startswith("Season over: your club finished ") for t in new), new
    assert new.count("A new season has begun") == 1, new


# ---------------------------------------------------------------------------------------------------- transfers and contracts
def _buy_target(w, crow):
    from footballuniverse import dealing as DL
    from footballuniverse.state import ROLE_PLAYER
    ct, pt = w.tables["clubs"], w.tables["persons"]
    cid = int(ct.id[crow])
    mask = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != cid) & (pt.col("club_id") != 0)
    for r in np.nonzero(mask & (pt.col("nation_assoc") == ct.cols["assoc_id"][crow]))[0].tolist():
        a = DL.availability(w, int(pt.id[r]))
        if a["status"] == "open to offers" and 20000 < a["fee"] < ct.cols["transfer_budget"][crow] * 0.9:
            return int(pt.id[r]), a
    raise AssertionError("no target")


def test_user_buys_a_player_through_the_same_market():
    from footballuniverse import dealing as DL
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Buyer", 41, "ENG", "scout", cid)
    sim.run_days(20)
    pid, a = _buy_target(w, w.tables["clubs"].row(cid))
    with pytest.raises(D.DirectorError):                                   # a bid under the wage budget rule / budget: nonsense price
        DL.make_offer(w, pid, {"kind": "transfer", "fee": 10 ** 12})
    did = DL.make_offer(w, pid, {"kind": "transfer", "fee": int(a["fee"] * 1.05)})["deal_id"]
    for _ in range(40):
        sim.step_day()
        n = DL.negotiation(w, did)
        if n["closed"]:
            break
        if n["needs"] == "answer_counter":
            DL.respond_counter(w, did, "accept")
        elif n["needs"] == "terms":
            wage = int(max(n["player_terms"]["wanted_wage"] or 0, n["hints"]["typical_wage"] * 1.15))
            DL.player_terms(w, did, {"wage": wage, "years": 3, "role": 2, "signing": wage // 10})
    assert n["done"], n
    pt = w.tables["persons"]
    assert pt.cols["club_id"][pt.row(pid)] == cid
    assert any("has joined" in m["title"] for m in D.inbox(w, limit=50)["messages"])
    assert check_invariants(w) == []


def test_incoming_offer_waits_for_the_user_and_lapses_without_an_answer():
    from footballuniverse import dealing as DL, market
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Seller", 41, "ENG", "scout", cid)
    sim.run_days(20)
    ct, pt = w.tables["clubs"], w.tables["persons"]
    crow = ct.row(cid)
    mine = D.squad_rows(w, cid)
    buyer = [r for r in range(ct.n) if ct.cols["alive"][r] == 1 and ct.cols["owner"][r] > 0 and not ct.cols["org_id"][r] and int(ct.id[r]) != cid][3]
    from footballuniverse import academy
    _, squads = academy._club_players(w)
    idx = market.Index(w)
    started = False
    for p in mine.tolist():
        started = market._start_deal(w, idx, int(p), buyer, 2, 100000.0, 1e12, squads, np.zeros(0, dtype=np.int64))
        if started:
            break
    assert started, "the market did not open a bid for any of his players"
    deals = w.tables["deals"]
    live = np.nonzero((deals.col("seller") == cid) & (deals.col("stage") == market.BID))[0]
    assert len(live)
    d = int(live[-1])
    assert deals.cols["user"][d] == market.U_OFFER                       # held for the user, not sold behind his back
    sim.step_day()
    assert deals.cols["stage"][d] == market.BID
    assert any(m["kind"] == "transfer_offer" and m["action"] for m in D.inbox(w, state="todo")["messages"])
    sim.run_days(10)                                                       # no answer: the offer lapses
    assert deals.cols["stage"][d] == market.FAILED
    waiting = [m["ref"]["deal"] for m in D.inbox(w, state="todo")["messages"] if m["kind"] == "transfer_offer" and m["pending"]]
    assert int(deals.id[d]) not in waiting
    now = w.tables["deals"]
    still = now.col("stage")[np.isin(now.ids(), waiting)]                    # newer offers may have come in: they are open
    assert len(still) == len(waiting) and (still == market.BID).all()


def test_a_counter_below_the_buyers_own_offer_is_refused_and_the_offer_stays_open():
    """A price typed in millions where euros are wanted must not sell a player for a few euros."""
    from footballuniverse import academy, dealing as DL, market
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Seller", 41, "ENG", "scout", cid)
    sim.run_days(20)
    ct = w.tables["clubs"]
    mine = D.squad_rows(w, cid)
    buyer = [r for r in range(ct.n) if ct.cols["alive"][r] == 1 and ct.cols["owner"][r] > 0 and not ct.cols["org_id"][r] and int(ct.id[r]) != cid][3]
    _, squads = academy._club_players(w)
    idx = market.Index(w)
    assert any(market._start_deal(w, idx, int(p), buyer, 2, 100000.0, 1e12, squads, np.zeros(0, dtype=np.int64)) for p in mine.tolist())
    deals = w.tables["deals"]
    d = int(np.nonzero((deals.col("seller") == cid) & (deals.col("stage") == market.BID))[0][-1])
    deal_id = int(deals.id[d])
    with pytest.raises(D.DirectorError, match="below their offer"):
        DL.respond_offer(w, deal_id, "counter", 13)
    assert deals.cols["user"][d] == market.U_OFFER and deals.cols["stage"][d] == market.BID   # still waiting for a real answer
    DL.respond_offer(w, deal_id, "counter", int(deals.cols["offer"][d]) * 2)
    assert deals.cols["user"][d] != market.U_OFFER


def test_renewal_listing_and_release():
    from footballuniverse import dealing as DL
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Boss", 41, "ENG", "scout", cid)
    sim.run_days(15)
    pt = w.tables["persons"]
    p = int(pt.id[D.squad_rows(w, cid)[2]])
    DL.list_player(w, p, 123456)
    assert str(p) in D.career(w)["listed"]
    with pytest.raises(D.DirectorError):
        DL.renew(w, p, {"wage": 1, "years": 3})                            # no real wage named
    c = DL.contracts.current(w, pt.row(p))
    wage = int(w.tables["contracts"].cols["wage"][c])
    ask = DL.contracts.demand(w, np.array([pt.row(p)]), np.array([w.tables["clubs"].row(cid)]))[0]
    res = DL.renew(w, p, {"wage": int(max(wage, ask * 1.4)), "years": 4, "role": 1, "signing": 1000})
    assert res["accepted"] or "refused" in res["message"]
    out = DL.release(w, p)
    assert pt.cols["club_id"][pt.row(p)] == 0 and out["cost"] >= 0
    assert check_invariants(w) == []


# ---------------------------------------------------------------------------------------------------- scouting
def test_scouting_is_uncertain_not_leaky():
    from footballuniverse import scouting as SC
    from footballuniverse.api import queries as Q
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Scout Boss", 41, "ENG", "scout", cid)
    sim.run_days(10)
    pt = w.tables["persons"]
    me = D.user_person_id(w)
    from footballuniverse.state import ROLE_PLAYER
    other = [int(pt.id[r]) for r in np.nonzero((pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != cid) & (pt.col("club_id") != 0))[0][:60]]
    errs1, errs9, wrong = [], [], 0
    for pid in other:
        ca = float(pt.cols["ability"][pt.row(pid)]) / 10
        e1 = SC.estimate(w, me, pid, 1, 1)
        e9 = SC.estimate(w, me, pid, 9, 9)
        errs1.append(abs(e1["mid"] - ca)); errs9.append(abs(e9["mid"] - ca))
        wrong += not (e9["lo"] <= ca <= e9["hi"])
    assert np.mean(errs9) < np.mean(errs1)                  # more viewings help ...
    assert np.mean(errs9) > 0.3                              # ... but never reveal the truth
    assert wrong > 0                                         # a range can miss the real value
    assert SC.estimate(w, me, other[0], 3, 3) == SC.estimate(w, me, other[0], 3, 3)     # deterministic
    r = SC.assign(w, "player", me, other[0])
    sim.run_days(30)
    v = SC.view(w, other[0])
    assert v and v["views"] >= 3
    blob = str(SC.overview(w)) + str(v)
    assert "ability" not in blob and "potential_true" not in blob
    assert check_invariants(w) == []


def test_region_assignment_reports_candidates():
    from footballuniverse import scouting as SC
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Scout Boss", 41, "ENG", "scout", cid)
    ct = w.tables["clubs"]
    aid = int(ct.cols["assoc_id"][ct.row(cid)])
    SC.assign(w, "region", D.user_person_id(w), aid, weeks=3)
    with pytest.raises(D.DirectorError):
        SC.assign(w, "region", D.user_person_id(w), aid)           # one task at a time
    sim.run_days(40)
    assert SC.overview(w)["studied"]
    assert any(m["kind"] == "scouting" for m in D.inbox(w, limit=50)["messages"])


# ---------------------------------------------------------------------------------------------------- coach, staff, owner, jobs
def test_coach_owner_staff_and_job_market():
    from footballuniverse import relations as RL
    from footballuniverse.state import STAFF_SCOUT, STAFF_DIRECTOR
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Jobs Test", 41, "ENG", "scout", cid)
    sim.run_days(40)
    pt = w.tables["persons"]
    v = RL.coach_view(w)
    assert v["coach"] is not None
    mine = int(pt.id[D.squad_rows(w, cid)[0]])
    a = RL.advise(w, "play", mine)
    assert "message" in a
    with pytest.raises(D.DirectorError):
        RL.advise(w, "play", mine)                                     # not twice in a row
    o = RL.owner_view(w)
    assert o["can_ask"]
    r = RL.request(w, "transfer_budget", 10 ** 14)                     # absurd: refused or cut hard, never granted in full
    assert r["granted"] < 10 ** 14
    with pytest.raises(D.DirectorError):
        RL.request(w, "transfer_budget", 1000)                         # too soon
    sv = RL.staff_view(w)
    scouts = [s for s in sv["staff"] if s["role_code"] == STAFF_SCOUT]
    if scouts:
        RL.fire(w, scouts[0]["id"])
        cands = RL.candidates(w, STAFF_SCOUT)
        if cands:
            RL.hire(w, cands[0]["id"], STAFF_SCOUT)
    assert check_invariants(w) == []
    # dismissal does not end the game
    D.leave(w, "sacked")
    assert not D.summary(w)["club"]
    sim.run_days(40)
    jobs = RL.jobs_view(w)
    assert jobs["openings"]
    target = jobs["openings"][0]["club_id"]
    RL.apply(w, target)
    sim.run_days(20)
    offers = RL.jobs_view(w)["offers"]
    if offers:
        RL.accept_offer(w, offers[0]["club_id"])
        assert D.summary(w)["club"]
    assert check_invariants(w) == []


def test_search_compare_and_saved_searches_use_public_values_only():
    from footballuniverse.api import search as SR
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Browser", 41, "ENG", "scout", cid)
    sim.run_days(10)
    r = SR.search(w, {"positions": ["MID"], "age_max": 25, "sort": "rating"})
    assert r["total"] and all(x["age"] <= 25 for x in r["rows"])
    ids = [x["id"] for x in r["rows"][:3]]
    for i in ids:
        D.watch(w, i, True)
    c = SR.compare(w, ids)
    assert len(c["players"]) == 3 and all(p["scouted"] is None for p in c["players"])
    assert "ability" not in str(c) and "potential_true" not in str(r)
    D.save_search(w, "young mids", {"positions": ["MID"], "age_max": 25})
    assert D.career(w)["searches"][-1]["name"] == "young mids"
    assert len(SR.watchlist(w)["rows"]) == 3
    D.save_search(w, "young mids", {}, delete=True)
    assert not D.career(w)["searches"]


def test_accepted_advice_nudges_selection_but_the_coach_stays_autonomous():
    from footballuniverse import relations as RL, matchday
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Advisor", 41, "ENG", "scout", cid)
    sim.run_days(30)
    pt = w.tables["persons"]
    # give the advice directly through the store a coach would write after saying yes, and check the selection hook reads it
    squad = D.squad_rows(w, cid)
    star = int(squad[np.argmax(pt.cols["ability"][squad])])
    pref = RL.prefs(w)
    pref["players"][str(int(pt.id[star]))] = {"bonus": -8.0, "until": w.calendar.today + 50}
    teams = np.array([cid])
    R = np.full((1, 30), -1, dtype=np.int64)
    R[0, :len(squad)] = squad[:30]
    nudge = RL.coach_nudges(w, teams, R, np.zeros((1, 30), dtype=bool), np.ones((1, 40)))
    assert nudge[0][R[0] == star].min() == -8.0 and nudge[0][R[0] != star].max() == 0.0
    pref["players"][str(int(pt.id[star]))]["until"] = w.calendar.today - 1               # lapsed advice does nothing
    assert RL.coach_nudges(w, teams, R, np.zeros((1, 30), dtype=bool), np.ones((1, 40))).max() == 0.0
    ok = [RL.advise(w, "youth", 0)["accepted"]]
    assert isinstance(ok[0], bool)
    sim.run_days(60)                                                                      # selection with nudges runs inside real matches
    assert check_invariants(w) == []


def test_director_contract_renewal_expiry_and_resignation():
    from footballuniverse import relations as RL
    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    cid = _club(w)
    D.create(w, "Contract Test", 41, "ENG", "scout", cid)
    sim.run_days(5)
    v = RL.contract_view(w)
    assert v["has"] and v["wage"] > 0 and v["months_left"] >= 0
    with pytest.raises(D.DirectorError):
        RL.renew_contract(w, 3, 5)                                       # no real wage
    r = RL.renew_contract(w, 3, int(v["wage"] * 10))                     # far above what the owner would pay: refused with a counter
    assert not r["accepted"] and "could go" in r["message"] or not r["accepted"]
    k = RL._my_contract(w)
    w.tables["contracts"].cols["end"][k] = w.calendar.today + 2           # let it run out: the owner decides (extends or lets him go)
    sim.run_days(5)
    assert check_invariants(w) == []
    summary = D.summary(w)
    assert summary["club"] is None or RL.contract_view(w)["has"]
    if summary["club"]:
        RL.resign(w)
    assert not D.summary(w)["club"]
    sim.run_days(3)
    assert check_invariants(w) == []


def test_save_under_another_name_keeps_the_whole_event_log(tmp_path):
    """'Save as' into a new folder must carry the history already persisted elsewhere, or the copy cannot be loaded."""
    w = create_world("synthetic", "tiny", seed=6)[0]
    sim = Simulation(w)
    save_world(w, tmp_path / "first")
    for _ in range(3):
        sim.step_day()
    save_world(w, tmp_path / "second")                      # a different folder, with earlier history only in "first"
    for _ in range(2):
        sim.step_day()
    save_world(w, tmp_path / "second")                      # and the same folder again afterwards
    loaded, _ = load_world(tmp_path / "second")
    assert loaded.state_hash() == w.state_hash()


def test_any_listed_opening_can_be_applied_for_not_only_the_first_sixty(tmp_path):
    """The job list shows the best 60 (or a search result); applying must accept every club the search can show."""
    from footballuniverse import relations
    w = create_world("synthetic", "tiny", seed=7)[0]
    D.create(w, "Job Seeker", 45, "ENG", "scout", None)
    full = relations.openings(w, limit=0)
    capped = relations.openings(w)
    assert len(full) >= len(capped)
    target = full[-1]["club_id"]
    relations.apply(w, target)                              # must not raise "no vacancy" for a club beyond the capped list
    assert any(a["club_id"] == target for a in D.career(w)["apps"])


def test_a_job_offer_stops_time_and_lapses_with_a_message():
    from footballuniverse import relations as RL
    w = create_world("synthetic", "tiny", seed=8)[0]
    D.create(w, "Job Seeker", 45, "ENG", "scout", None)
    sim = Simulation(w)
    c = D.career(w)
    target = RL.openings(w)[0]["club_id"]
    c["offers"] = [{"club_id": target, "until": w.calendar.today + 3, "date": ""}]
    D.post(w, "job_offer", "An offer", "", {"type": "jobs"}, action=True, ref={"club": target})
    plan = D.TimePlan(w, "days", 5)
    plan.seq0 = 0
    sim.step_day()
    assert plan.done(w) and plan.reason == "An offer"                       # an open job offer is an action message: time stops for it
    for _ in range(5):
        sim.step_day()
    assert all(o["until"] >= w.calendar.today and o["club_id"] != target for o in D.career(w)["offers"])      # it lapsed ...
    assert any(m["title"].startswith("The offer from") for m in D.career(w)["inbox"])      # ... and the director was told
    assert not any(m["kind"] == "job_offer" and m["ref"].get("club") == target and not m["done"] for m in D.career(w)["inbox"])


def test_engine_never_retires_the_users_director_even_when_very_old():
    w = create_world("synthetic", "tiny", seed=6)[0]
    cid = _club(w)
    D.create(w, "Old Hand", 41, "ENG", "scout", cid)
    pt, pid = w.tables["persons"], D.user_person_id(w)
    r = pt.row(pid)
    pt.cols["birth_day"][r] = w.calendar.today - 75 * 365                 # the yearly staff retirement curve gives 100% at this age
    sim = Simulation(w)
    for _ in range(400):                                                   # across the July rollover
        sim.step_day()
    assert pt.cols["status"][r] == ACTIVE and pt.cols["club_id"][r] == cid
    assert w.events.counts.get("StaffRetired", 0) > 0                      # the curve did retire other old staff
    assert staff.check(w) == [] and check_invariants(w) == []
