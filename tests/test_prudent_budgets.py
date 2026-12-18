"""v0.5: one good continental season must not be turned into years of wages."""
import numpy as np
import pytest

from footballuniverse import finance
from footballuniverse.ids import Kind
from worldcache import world_after

pytestmark = pytest.mark.slow


def test_continental_money_lifts_the_wage_budget_only_a_little():
    w = world_after(420)
    ct, lg = w.tables["clubs"], w.tables["ledger"]
    rows = finance.business_clubs(w)
    r = rows[(ct.cols["comp_id"][rows] != 0) & (ct.cols["crisis"][rows] == 0)][:1]
    finance.forecast(w)
    finance.budgets(w)
    revenue, wages = float(ct.cols["revenue"][r[0]]), float(ct.cols["wage_budget"][r[0]])
    lg.append(w.ids.allocate_many(Kind.RECORD, 1), club_id=ct.id[r], day=np.full(1, w.calendar.today),
              cat=np.full(1, finance.C["international competitions"]), amount=np.full(1, int(9 * revenue)), ref=np.zeros(1, dtype=np.int64))
    finance.forecast(w)
    finance.budgets(w)
    rich_revenue, rich_wages = float(ct.cols["revenue"][r[0]]), float(ct.cols["wage_budget"][r[0]])
    assert rich_revenue > 5 * revenue                    # the forecast does expect the money
    assert rich_wages < wages * (rich_revenue / revenue) * 0.6
    assert rich_wages > wages                            # and some of it is spent on players


# --- v0.5 final stage: a signing must fit the budget when it is made, not only when the talk begins -------------------------------
def _club_with_squad(w, minimum=18):
    from footballuniverse import academy, director
    ct = w.tables["clubs"]
    squads = academy._club_players(w)[1]
    for r in np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0) & (ct.col("comp_id") != 0))[0].tolist():
        cid = int(ct.id[r])
        if len(squads.get(cid, ())) >= minimum and not director.is_user_club(w, cid):
            return r, cid, squads
    raise AssertionError("no club with a squad")


def _free_player(w):
    pt = w.tables["persons"]
    rows = np.nonzero((pt.col("club_id") == 0) & (pt.col("status") == 0) & (pt.col("role") == 0))[0]
    assert len(rows)
    return int(rows[0])


def _add_deal(w, club_id, person_row, wage, kind):
    from footballuniverse import market
    pt, d = w.tables["persons"], w.tables["deals"]
    d.append(w.ids.allocate_many(Kind.RECORD, 1), person_id=int(pt.id[person_row]), buyer=club_id, day=w.calendar.today,
             next_day=w.calendar.today, wage=int(wage), role=2, value=1000, stage=market.TERMS, kind=kind)
    return d.n - 1


def test_open_talks_count_against_the_wage_budget():
    from footballuniverse import market
    w = world_after(420)
    r, cid, squads = _club_with_squad(w)
    p = _free_player(w)
    base = market.pending_wages(w, cid)                    # the club may already have talks of its own in this world
    d = _add_deal(w, cid, p, 123_456, market.FREE)
    assert market.pending_wages(w, cid) == base + 123_456
    assert market.pending_wages(w, cid, skip=d) == base
    w.tables["deals"].cols["stage"][d] = market.FAILED
    assert market.pending_wages(w, cid) == base


def test_a_talk_that_no_longer_fits_the_wage_budget_is_dropped(monkeypatch):
    from footballuniverse import market
    w = world_after(420)
    ct, pt = w.tables["clubs"], w.tables["persons"]
    r, cid, squads = _club_with_squad(w)
    monkeypatch.setattr(market, "may_register", lambda *a, **k: True)
    bill = market.wage_bill(w, squads[cid]) + market.pending_wages(w, cid)         # what the club has already promised in other talks too
    p = _free_player(w)
    ct.cols["balance"][r] = 10 ** 12
    wage = max(50_000, int(bill * 0.05))
    ct.cols["wage_budget"][r] = bill + wage * 0.5                                  # half of what the player asks is missing
    d = _add_deal(w, cid, p, wage, market.FREE)
    market._complete(w, d, p, squads)
    assert w.tables["deals"].cols["stage"][d] == market.FAILED
    assert market.REASONS[int(w.tables["deals"].cols["reason"][d])] == "wage budget"
    assert pt.cols["club_id"][p] == 0
    ct.cols["wage_budget"][r] = bill + wage * 1.5                                  # with the room the same talk closes
    d2 = _add_deal(w, cid, p, wage, market.FREE)
    market._complete(w, d2, p, squads)
    assert w.tables["deals"].cols["stage"][d2] == market.DONE and pt.cols["club_id"][p] == cid


def test_promised_instalments_and_obligatory_options_are_counted():
    from footballuniverse import market
    w = world_after(420)
    r, cid, squads = _club_with_squad(w)
    before = market.owed_fees(w, cid)
    ob = w.tables["obligations"]
    ob.append(w.ids.allocate_many(Kind.RECORD, 1), payer=cid, payee=0, amount=777_000, due=w.calendar.today + 300, person_id=0, apps=0)
    assert market.owed_fees(w, cid) == before + 777_000
    lo = w.tables["loans"]
    lo.append(w.ids.allocate_many(Kind.RECORD, 1), person_id=0, parent=0, host=cid, option=5_000_000, obligation=1, state=0)
    assert market.owed_fees(w, cid) == before + 777_000 + 5_000_000


def test_renewals_in_one_month_share_the_room_that_is_left(monkeypatch):
    from footballuniverse import contracts, market
    w = world_after(420)
    ct, pt, co = w.tables["clubs"], w.tables["persons"], w.tables["contracts"]
    r, cid, squads = _club_with_squad(w, 20)
    rows = squads[cid][:6]
    cur = pt.cols["contract"][rows] - 1
    co.cols["wage"][cur] = 1000                                                    # far below what they ask: every one wants a raise
    co.cols["end"][cur] = w.calendar.today + 100
    co.cols["talks"][cur] = 0
    act = (co.col("state") == contracts.ACTIVE_C) & (co.col("club_id") == cid)
    bill = float(co.col("wage")[act].sum())                                         # the bill renewals itself reckons with
    room = 60_000
    monkeypatch.setattr(contracts, "demand", lambda w_, p_, c_: np.full(len(p_), 51_000.0))      # each one asks 50,000 more
    from footballuniverse import knowledge
    monkeypatch.setattr(knowledge, "training_view", lambda w_, c_, r_: np.full(len(r_), float(ct.cols["level_anchor"][r]) + 5.0))     # all six are worth keeping, none has outgrown the club
    ct.cols["wage_budget"][r] = bill + room
    old = co.cols["wage"][cur].astype(float).copy()

    class Sure:
        """The dice of the 'contracts' stream, fixed: the player's mood and the club's opinion are not what this test is about.
        Whoever has any chance of accepting (an offer above three quarters of what he asks) does accept."""
        def normal(self, loc, scale, size):
            return np.zeros(size)

        def random(self, size):
            return np.zeros(size)

        def integers(self, low, high, size):
            return np.full(size, low)
    real_get = w.rng.get
    monkeypatch.setattr(w.rng, "get", lambda name: Sure() if name == "contracts" else real_get(name))
    contracts.renewals(w)
    new = np.array([co.cols["wage"][pt.cols["contract"][p] - 1] for p in rows], dtype=float)
    changed = pt.cols["contract"][rows] - 1 != cur
    assert changed.any()
    assert (new[changed] - old[changed]).sum() <= room + 1


def test_an_emergency_contract_is_paid_from_the_room_the_club_has():
    from footballuniverse import contracts, market
    w = world_after(420)
    ct, pt, co = w.tables["clubs"], w.tables["persons"], w.tables["contracts"]
    r, cid, squads = _club_with_squad(w)
    ages = (w.calendar.today - pt.cols["birth_day"][squads[cid]]) / 365.25
    p = int(squads[cid][ages > 24][0])
    ct.cols["wage_budget"][r] = 1                                                  # nothing left
    pt.cols["contract"][p] = 0
    usual = float(contracts.market_wage(w, pt.cols["ability"][[p]].astype(float), np.array([r]))[0]) * 0.85
    contracts.cover(w)
    got = float(co.cols["wage"][pt.cols["contract"][p] - 1])
    assert got <= 0.25 * usual + 1 and got >= 600 - 1


def test_a_restructured_club_is_under_covenant_for_three_years():
    from footballuniverse import distress, economy2
    w = world_after(420)
    ct = w.tables["clubs"]
    rows = finance.business_clubs(w)
    r = int(rows[(ct.cols["comp_id"][rows] != 0)][0])
    assert not distress.covenant(w, np.array([r]))[0]
    ct.cols["restr_day"][r] = w.calendar.today - 100
    assert distress.covenant(w, np.array([r]))[0]
    economy2.budgets(w, np.array([r]))
    assert ct.cols["transfer_budget"][r] == 0
    assert ct.cols["wage_budget"][r] <= distress.COVENANT_WAGE_CAP * ct.cols["revenue"][r] + 1
    ct.cols["balance"][r], ct.cols["debt"][r], ct.cols["overdue"][r] = int(ct.cols["revenue"][r]) * 2, 10 ** 9, 0
    spare = ct.cols["balance"][r] - 0.10 * ct.cols["revenue"][r]
    distress._pay(w, np.array([r]))
    assert abs((10 ** 9 - ct.cols["debt"][r]) - distress.COVENANT_REPAYMENT * spare) < 2
    ct.cols["restr_day"][r] = w.calendar.today - 3 * 365 - 1
    assert not distress.covenant(w, np.array([r]))[0]
