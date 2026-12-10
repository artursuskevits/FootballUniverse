"""Economy, owners, contracts and the transfer market: money and contract invariants on a living world."""
import json
import shutil
from datetime import date

import numpy as np
import pytest

from footballuniverse import contracts, finance, market, owners
from footballuniverse.db.modes import create_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import load_world, save_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def living(tmp_path_factory):
    w = create_world("synthetic", "small", seed=7)[0]
    Simulation(w).run_days(430)
    root = tmp_path_factory.mktemp("economy") / "world"
    save_world(w, root)
    return w, root


def test_every_balance_is_explained_by_the_ledger(living):
    w, _ = living
    assert check_invariants(w) == []
    ct = w.tables["clubs"]
    rows = finance.business_clubs(w)
    total = np.zeros(ct.n, dtype=np.int64)
    lg = finance.archive.view(w, "ledger")
    index = {int(i): r for r, i in enumerate(ct.ids())}
    np.add.at(total, [index[int(c)] for c in lg.col("club_id")], lg.col("amount"))
    assert np.array_equal(total[rows], ct.col("balance")[rows])
    cat = lg.col("cat")
    # transfer money only moves between clubs
    assert lg.col("amount")[cat == finance.C["transfer income"]].sum() == -lg.col("amount")[cat == finance.C["transfer fees paid"]].sum()


def test_contracts_are_single_and_follow_the_player(living):
    w, _ = living
    co, pt = w.tables["contracts"], w.tables["persons"]
    act = co.col("state") == contracts.ACTIVE_C
    ids = co.col("person_id")[act]
    assert len(ids) == len(np.unique(ids)) and len(ids) > 10_000
    holders = pt.col("contract") > 0
    assert (pt.col("status")[holders] == ACTIVE).all()
    assert w.events.counts.get("ContractRenewed") and w.events.counts.get("ContractRefused")


def test_market_moves_players_between_countries_without_mass_failure(living):
    w, _ = living
    tr, ct = w.tables["transfers"], w.tables["clubs"]
    assert (tr.col("kind") == market.TRANSFER).sum() > 100
    assert (tr.col("kind") == market.LOAN).sum() > 0 and (tr.col("kind") == market.FREE).sum() > 0
    abroad = sum(1 for a, b in zip(tr.col("from_club").tolist(), tr.col("to_club").tolist())
                 if a and ct.cols["assoc_id"][ct.row(a)] != ct.cols["assoc_id"][ct.row(b)])
    assert abroad > 20
    rows = finance.business_clubs(w)
    assert (ct.col("crisis")[rows] >= 2).mean() < 0.1
    assert w.events.counts.get("ClubBankrupt", 0) == 0                     # nobody goes bankrupt in the first year


def test_nobody_under_contract_moves_while_the_buyers_window_is_closed(living):
    w, _ = living
    tr, ct, at = w.tables["transfers"], w.tables["clubs"], w.tables["assocs"]
    late = []
    for kind, day, buyer in zip(tr.col("kind").tolist(), tr.col("day").tolist(), tr.col("to_club").tolist()):
        if kind not in (market.TRANSFER, market.LOAN) or not buyer:
            continue
        main, mid = market.open_months(int(at.cols["start_month"][at.row(int(ct.cols["assoc_id"][ct.row(buyer)]))]) or 7)
        if date.fromordinal(day).month not in main + mid:
            late.append((str(date.fromordinal(day)), buyer, kind))
    assert not late, f"{len(late)} moves outside the window, e.g. {late[:5]}"


def test_owner_strategies_change_budgets(living):
    w, _ = living
    ct = w.tables["clubs"]
    rows = finance.business_clubs(w)
    share = ct.col("wage_budget")[rows] / np.maximum(ct.col("revenue")[rows], 1)
    wage = owners.column(w, "wage", rows)
    healthy = ct.col("crisis")[rows] == 0
    assert share[healthy & (wage >= 0.65)].mean() > share[healthy & (wage <= 0.48)].mean() + 0.1


def test_reload_continues_identically(living, tmp_path):
    _, root = living
    shutil.copytree(root, tmp_path / "a")
    shutil.copytree(root, tmp_path / "b")
    a, _ = load_world(tmp_path / "a")
    b, _ = load_world(tmp_path / "b")
    Simulation(a).run_days(25)
    for _ in range(25):
        Simulation(b).run_days(1)
    save_world(b, tmp_path / "b")
    b, _ = load_world(tmp_path / "b")
    assert a.state_hash() == b.state_hash()
    Simulation(a).run_days(10)
    Simulation(b).run_days(10)
    assert a.state_hash() == b.state_hash()


def test_public_business_views_open_and_keep_secrets(living):
    from footballuniverse.api import business as B

    w, _ = living
    ct, tr = w.tables["clubs"], w.tables["transfers"]
    club = int(ct.id[finance.business_clubs(w)[0]])
    person = int(tr.col("person_id")[0])
    aid = int(w.tables["economy"].col("assoc_id")[0])
    views = [B.club_finance(w, club), B.club_contracts(w, club), B.club_transfers(w, club), B.person_business(w, person),
             B.transfers(w, sort="fee"), B.free_agents(w), B.expiring(w), B.countries(w), B.country(w, aid),
             B.youth_competitions(w), B.news_feed(w)]
    assert views[0]["years"] and views[4]["total"] and views[10]["rows"] and views[9]["rows"]
    text = json.dumps(views)   # every view is plain JSON
    for secret in ("wealth", "ambition", "patience", "release", "potential", '"ability"', "wage_budget\""):   # "scouting" is a published expense line
        assert secret not in text, secret
