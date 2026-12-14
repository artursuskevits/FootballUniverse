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
