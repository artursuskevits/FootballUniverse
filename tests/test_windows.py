"""When clubs may buy: around the start of their season, and once in the middle of it."""
from footballuniverse import director, market



def test_a_season_over_the_new_year_has_its_second_window_in_january():
    for month in (7, 8, 9, 10):
        main, mid = market.open_months(month)
        assert month in main and mid == (1,)


def test_a_calendar_year_season_has_its_second_window_in_july():
    for month in (1, 2, 3, 4):
        main, mid = market.open_months(month)
        assert month in main and mid == (7,)


def test_the_next_opening_is_the_first_day_of_an_open_month(monkeypatch):
    class World:
        class calendar:
            today = 100

    monkeypatch.setattr(director, "window_state", lambda w, club, ahead=0: ahead >= 12)
    assert director.window_opens(World, 1) == 112


def test_a_deal_agreed_while_the_window_is_shut_is_completed_when_it_opens(monkeypatch):
    import numpy as np
    from footballuniverse import dealing
    from footballuniverse.calendar import format_day
    from footballuniverse.db.modes import create_world
    from footballuniverse.invariants import check_invariants
    from footballuniverse.sim import Simulation

    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    ct, pt = w.tables["clubs"], w.tables["persons"]
    cid = int(ct.id[np.nonzero(ct.col("alive") == 1)[0][40]])
    director.create(w, "Early Bird", 41, "ENG", "scout", cid)
    sim.run_days(20)
    opening = w.calendar.today + 25
    monkeypatch.setattr(market, "window_open", lambda w_, assoc_row, ahead=0: w_.calendar.today + ahead >= opening)
    crow = ct.row(cid)
    budget = float(ct.cols["transfer_budget"][crow])
    others = np.nonzero((pt.col("status") == 0) & (pt.col("role") == 0) & (pt.col("club_id") != 0) & (pt.col("club_id") != cid) & (pt.col("loan_from") == 0))[0]
    deal = None
    for p in others[np.argsort(pt.col("ability")[others], kind="stable")][len(others) // 3:].tolist():
        try:
            ask = dealing.availability(w, int(pt.id[p]))
            if ask["status"] != "open to offers" or not 0 < ask["fee"] * 1.1 <= budget:
                continue
            deal, pid = dealing.make_offer(w, int(pt.id[p]), {"kind": "transfer", "fee": int(ask["fee"] * 1.1)}), int(pt.id[p])
            break
        except director.DirectorError:
            continue
    assert deal, "no player could be bid for"
    assert "window opens" in deal["message"]
    for _ in range(60):
        sim.step_day()
        n = dealing.negotiation(w, deal["deal_id"])
        if n["closed"]:
            break
        assert pt.cols["club_id"][pt.row(pid)] != cid                      # nobody is registered while it is shut
        if not n["needs"] and w.calendar.today < opening:                   # the page says what the deal waits for, and until when
            assert n["waiting"] == "waiting for the transfer window to open" and n["window_opens"] == format_day(opening), n
        if n["needs"] == "answer_counter":
            dealing.respond_counter(w, deal["deal_id"], "accept")
        elif n["needs"] == "terms":
            wage = int(max(n["player_terms"]["wanted_wage"] or 0, n["hints"]["typical_wage"] * 1.3))
            dealing.player_terms(w, deal["deal_id"], {"wage": wage, "years": 3, "role": 1, "signing": wage // 10})
    assert n["done"], n
    assert w.calendar.today >= opening and pt.cols["club_id"][pt.row(pid)] == cid
    assert check_invariants(w) == []


def test_a_talk_that_waited_months_is_not_dropped_the_day_it_closes():
    """Closed talks are dropped 120 days after they CLOSED, not after they began: one that waited for a window must still reach the inbox."""
    import numpy as np
    from footballuniverse.db.modes import create_world
    from footballuniverse.sim import Simulation

    w = create_world("synthetic", "tiny", seed=5)[0]
    sim = Simulation(w)
    sim.run_days(20)
    while w.calendar.date.day != 1:
        sim.step_day()
    deals = w.tables["deals"]
    assert deals.n, "the market opened no talks"
    d = 0
    pid = int(deals.id[d])
    deals.cols["day"][d] = w.calendar.today - 300                          # began long ago ...
    deals.cols["stage"][d] = market.FAILED
    deals.cols["exp"][d] = w.calendar.today                                # ... and closed today
    market._prune_deals(w)
    assert pid in deals.ids().tolist()
    deals.cols["exp"][np.nonzero(deals.id[:deals.n] == pid)[0][0]] = w.calendar.today - 200   # closed long ago
    market._prune_deals(w)
    assert pid not in deals.ids().tolist()
