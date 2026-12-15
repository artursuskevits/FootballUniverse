"""Club insolvency: bankruptcy is a state of the books, not a count of months.

A club that cannot pay first asks its owner, then its bank (which lends only against revenue and existing debt), and
what it still cannot pay becomes ARREARS (``clubs.overdue``): an unpaid obligation, not money from nowhere. Arrears and
debt weigh on revenue (the burden). A club whose burden stays high is "in administration" (crisis level 3) and the
resolution runs every month, driven by its own numbers:

* a new investor may buy it (more likely for a famous club in a country that attracts investment): arrears are paid
  with the investor's own money, which is taken from his wealth;
* creditors may accept a restructuring (a write-down; a write-down is not income): the going concern must be worth more
  than a liquidation, the wage bill is cut to the new budget;
* a club that cannot be financed loses professional status (wages and squad cut hard) and may later be liquidated.
  Liquidation happens only with deeply negative net assets, after a year in administration, with no investor and an
  owner who will not pay. It is a draw with a hazard, so some clubs survive far longer than others and none is
  guaranteed to be saved. The club enters its next season as a SUCCESSOR in the same division slot (a new legal club,
  new owner, empty squad, a reduced reputation): SYNTHETIC, the real way back depends on each country's pyramid.
* sporting sanctions come only from regulation data (``meta["insolvency_rules"][association code]``,
  ``{"points": n, "status": ...}``); no country is assumed to have one. Real rules have not been checked: UNKNOWN.

Everything is SYNTHETIC (a game of club finance, not real accounts)."""
from __future__ import annotations

import numpy as np

from . import finance, owners
from .ids import Kind

ADMIN, RESTRUCTURE_AFTER, LIQUIDATE_AFTER, AMATEUR_AFTER = 3, 6, 12, 18
COVENANT_DAYS = 3 * 365       # creditors who write a debt down tie the club's hands for three years
COVENANT_WAGE_CAP = 0.6       # wages at most this share of revenue while the covenant lasts
COVENANT_REPAYMENT = 0.6      # and this share of spare cash goes to the creditors (0.25 otherwise)


def covenant(w, rows: np.ndarray) -> np.ndarray:
    """Clubs whose creditors wrote a debt down in the last three years: no spending on transfer fees, wages capped, most spare
    cash repays what is left. SYNTHETIC terms; the real ones differ by country and are not modelled."""
    ct = w.tables["clubs"]
    day = ct.cols["restr_day"][rows]
    return (day > 0) & (w.calendar.today - day < COVENANT_DAYS)


def rate(burden: np.ndarray) -> np.ndarray:
    """Yearly interest: a heavily indebted club pays much more."""
    return np.clip(0.045 + 0.05 * np.asarray(burden, dtype=np.float64), 0.04, 0.16)


def burden(w, rows: np.ndarray) -> np.ndarray:
    ct = w.tables["clubs"]
    return (ct.cols["debt"][rows] + ct.cols["overdue"][rows]) / np.maximum(ct.cols["revenue"][rows].astype(float), 1.0)


def assets(w, rows: np.ndarray) -> np.ndarray:
    """What the club could realise: most of the squad's market value and the ground (rough, for decisions only)."""
    from . import market
    pt, ct = w.tables["persons"], w.tables["clubs"]
    out = np.zeros(len(rows))
    ids = ct.ids()[rows]
    mine = np.nonzero(np.isin(pt.col("club_id"), ids) & (pt.col("status") == 0))[0]
    if len(mine):
        value = market.market_value(w, mine)
        where = np.searchsorted(np.sort(ids), pt.cols["club_id"][mine])
        order = np.argsort(ids, kind="stable")
        np.add.at(out, order[where], 0.55 * value)
    return out + ct.cols["capacity"][rows] * 600.0


def monthly(w, rows: np.ndarray) -> None:
    """Called after the month's money has moved: finance the shortfall, pay what can be paid, classify, resolve."""
    ct = w.tables["clubs"]
    rows = rows[ct.cols["owner"][rows] > 0]
    if not len(rows):
        return
    short = rows[ct.cols["balance"][rows] < 0]
    if len(short):
        _shortfall(w, short)
    _pay(w, rows)
    _classify(w, rows)
    _resolve(w, rows[ct.cols["crisis"][rows] == ADMIN])


def _shortfall(w, short: np.ndarray) -> None:
    ct, ow = w.tables["clubs"], w.tables["owners"]
    need = -ct.cols["balance"][short]
    o = ct.cols["owner"][short] - 1
    willing = ow.cols["generosity"][o].astype(float) / 20.0
    gift = np.floor(np.minimum(need * willing, ow.cols["wealth"][o] * 0.15)).astype(np.int64)
    ow.cols["wealth"][o] -= gift
    finance.post(w, short, "owner investment", gift)
    need = need - gift
    revenue = ct.cols["revenue"][short].astype(float)
    room = np.clip(0.5 * revenue - ct.cols["debt"][short] - 0.5 * ct.cols["overdue"][short], 0, None)
    room = np.where(ct.cols["crisis"][short] >= ADMIN, 0.0, room)            # a bank does not lend to a club in administration
    loan = np.floor(np.minimum(need, room)).astype(np.int64)
    ct.cols["debt"][short] += loan
    finance.post(w, short, "loan", loan)
    unpaid = need - loan
    ct.cols["overdue"][short] += unpaid
    finance.post(w, short, "unpaid obligations", unpaid)


def _pay(w, rows: np.ndarray) -> None:
    ct = w.tables["clubs"]
    revenue = ct.cols["revenue"][rows].astype(float)
    spare = np.clip(ct.cols["balance"][rows] - 0.10 * revenue, 0, None)
    arrears = np.floor(np.minimum(spare, ct.cols["overdue"][rows])).astype(np.int64)
    ct.cols["overdue"][rows] -= arrears
    finance.post(w, rows, "arrears paid", -arrears)
    spare = spare - arrears
    share = np.where(covenant(w, rows), COVENANT_REPAYMENT, 0.25)
    pay = np.floor(np.minimum(spare * share, ct.cols["debt"][rows])).astype(np.int64)
    ct.cols["debt"][rows] -= pay
    finance.post(w, rows, "loan repayment", -pay)


def _classify(w, rows: np.ndarray) -> None:
    ct = w.tables["clubs"]
    revenue = np.maximum(ct.cols["revenue"][rows].astype(float), 1.0)
    b = burden(w, rows)
    over = ct.cols["overdue"][rows] / revenue
    old = ct.cols["crisis"][rows].copy()
    state = np.select([(over > 0.08) | (b > 1.3), (over > 0) | (b > 0.6), b > 0.25], [3, 2, 1], 0)
    ct.cols["crisis_months"][rows] = np.where(state == 3, ct.cols["crisis_months"][rows] + 1, 0)
    ct.cols["crisis"][rows] = state
    ch = (state != old) & ((state >= 2) | (old >= 2))
    for r, a, s in zip(rows[ch].tolist(), old[ch].tolist(), state[ch].tolist()):
        w.log_event("FinancialCrisis" if s > a else "FinancialRecovery", {"club_id": int(ct.id[r]), "level": int(s)})


def _resolve(w, rows: np.ndarray) -> None:
    if not len(rows):
        return
    ct, ow = w.tables["clubs"], w.tables["owners"]
    rng = w.rng.get("distress")
    gdp = w.tables["economy"]
    climate = dict(zip(gdp.col("assoc_id").tolist(), gdp.col("investment").tolist())) if gdp.n else {}
    worth = assets(w, rows)
    for i, r in enumerate(rows.tolist()):
        if ct.cols["closing"][r]:
            continue
        revenue = float(max(ct.cols["revenue"][r], 1))
        claims = float(ct.cols["debt"][r] + ct.cols["overdue"][r])
        net = worth[i] - claims
        months = int(ct.cols["crisis_months"][r])
        # 1. an investor buys the club
        attract = float(ct.cols["reputation"][r]) / 60.0 * float(climate.get(int(ct.cols["assoc_id"][r]), 1.0))
        if rng.random() < float(np.clip(0.05 * attract * (1.5 if net > -revenue else 0.6), 0.0, 0.25)):
            _investor(w, r, claims)
            continue
        # 2. creditors accept a write-down when the club is worth more running than broken up
        if months >= RESTRUCTURE_AFTER and revenue * 1.2 > worth[i] * 0.8 and ct.cols["restr_day"][r] + 730 < w.calendar.today:
            _restructure(w, r, worth[i], claims)
            continue
        # 3. no financing and no deal: professional status is lost, then the club may be liquidated
        if months >= AMATEUR_AFTER and not ct.cols["amateur"][r] and claims > 1.5 * revenue:
            _lose_status(w, r)
        if months >= LIQUIDATE_AFTER and net < -0.5 * revenue:
            willing = float(ow.cols["generosity"][ct.cols["owner"][r] - 1]) / 20.0
            hazard = float(np.clip(0.03 * (claims / revenue - 1.3), 0.0, 0.2)) * (1.0 - 0.7 * willing)
            if rng.random() < hazard:
                ct.cols["closing"][r] = 1
                w.log_event("ClubBankrupt", {"club_id": int(ct.id[r]), "debt": int(claims),
                                             "outcome": "liquidation at the end of the season; a successor may be founded"})


def _investor(w, r: int, claims: float) -> None:
    ct, ow = w.tables["clubs"], w.tables["owners"]
    owners.appoint(w, np.array([r]), np.array([float(ct.cols["revenue"][r])]), "investor")
    o = int(ct.cols["owner"][r]) - 1
    pay = min(float(ct.cols["overdue"][r]) + 0.3 * float(ct.cols["debt"][r]), float(ow.cols["wealth"][o]) * 0.4)
    pay = int(pay)
    ow.cols["wealth"][o] -= pay
    finance.post(w, np.array([r]), "owner investment", pay)
    clear = int(min(pay, ct.cols["overdue"][r]))
    ct.cols["overdue"][r] -= clear
    finance.post(w, np.array([r]), "arrears paid", -clear)
    rest = int(min(pay - clear, ct.cols["debt"][r]))
    ct.cols["debt"][r] -= rest
    finance.post(w, np.array([r]), "loan repayment", -rest)
    ct.cols["crisis_months"][r] = 0


def _restructure(w, r: int, worth: float, claims: float) -> None:
    ct = w.tables["clubs"]
    recovery = float(np.clip(worth * 0.8 / max(claims, 1.0), 0.2, 0.8))      # what creditors would get if the club were broken up
    keep = max(recovery, 0.35)
    written = int(ct.cols["debt"][r] * (1.0 - keep))
    ct.cols["debt"][r] -= written                       # a write-down is a creditor's loss, not income: no ledger line
    ct.cols["overdue"][r] = int(ct.cols["overdue"][r] * keep)
    ct.cols["restr_day"][r] = w.calendar.today
    ct.cols["crisis_months"][r] = 0
    from . import contracts
    contracts.cut_to_budget(w, r, 0.7 * float(ct.cols["revenue"][r]) * 0.5)
    w.log_event("DebtRestructured", {"club_id": int(ct.id[r]), "written_off": written, "claims": int(claims), "kept_share": round(keep, 3),
                                      "liquidation_value_share": round(recovery, 3), "covenant_days": COVENANT_DAYS})


def _lose_status(w, r: int) -> None:
    ct = w.tables["clubs"]
    from . import contracts
    ct.cols["amateur"][r] = 1
    contracts.cut_to_budget(w, r, 0.25 * float(ct.cols["revenue"][r]) * 0.5)
    w.log_event("ProfessionalStatusLost", {"club_id": int(ct.id[r])})


def rollover(w, assoc_id: int) -> None:
    """Before a season is drawn: clubs in liquidation disappear and their successors take the places."""
    ct = w.tables["clubs"]
    dead = np.nonzero((ct.col("closing") == 1) & (ct.col("assoc_id") == assoc_id) & (ct.col("alive") == 1))[0]
    for r in dead.tolist():
        _liquidate(w, r)


def _liquidate(w, r: int) -> None:
    from . import contracts, academy
    ct, pt, ow = w.tables["clubs"], w.tables["persons"], w.tables["owners"]
    old = int(ct.id[r])
    people = np.nonzero((pt.col("club_id") == old) & (pt.col("status") == 0) & (pt.col("role") == 0))[0]
    _cancel_commitments(w, old)
    if len(people):
        cs = pt.cols["contract"][people] - 1
        contracts.end(w, cs[cs >= 0], contracts.TERMINATED)
        academy.release(w, people, compensate=False)
    new = int(w.ids.allocate_many(Kind.CLUB, 1)[0])
    year = w.calendar.date.year
    ct.append(np.array([new]), assoc_id=int(ct.cols["assoc_id"][r]), balance=0, reputation=max(1, int(ct.cols["reputation"][r]) - 12),
              founded_day=w.calendar.today, alive=1, comp_id=int(ct.cols["comp_id"][r]), origin=int(ct.cols["origin"][r]),
              org_id=0, team_type=0, region=int(ct.cols["region"][r]), capacity=int(ct.cols["capacity"][r]),
              name=[f"{ct.str_cols['name'][r]} {year}"])
    n = ct.n - 1
    staff = np.nonzero((pt.col("club_id") == old) & (pt.col("status") == 0) & (pt.col("role") == 1))[0]
    from . import staff as staff_module
    for r_ in staff.tolist():                                    # the people running the club stay, on new contracts
        c_ = int(pt.cols["contract"][r_]) - 1
        if c_ >= 0:
            contracts.end(w, np.array([c_]), contracts.TERMINATED)
        pid = int(pt.id[r_])
        staff_module._close_job(w, pid, staff_module.R_CLOSED, old)
        staff_module._open_job(w, pid, new, int(pt.cols["staff_role"][r_]))
    pt.cols["club_id"][staff] = new
    for k in ("org_id",):                                      # reserve and youth teams stay in their division under the successor
        sel = np.nonzero(ct.col(k) == old)[0]
        ct.cols[k][sel] = new
    ct.cols["alive"][r] = 0
    ct.cols["comp_id"][r] = 0
    ct.cols["closing"][r] = 0
    ct.cols["owner"][r] = 0
    ow_row = np.nonzero((ow.col("club_id") == old) & (ow.col("until") == 0))[0]
    ow.cols["until"][:ow.n][ow_row] = w.calendar.today
    finance.post(w, np.array([r]), "liquidation settlement", -int(ct.cols["balance"][r]))      # the old entity's books close
    from . import academy as ac
    ac.ensure_clubs(w)
    ct.cols["debt"][r] = ct.cols["overdue"][r] = 0                 # claims against the dead entity are the creditors' loss
    ct.cols["level_anchor"][n] = max(30.0, float(ct.cols["level_anchor"][r]) - 25.0)
    finance.forecast(w)
    owners.appoint(w, np.array([n]), np.array([float(ct.cols["revenue"][n])]), "successor", strategy=owners.RECOVERY)
    o = int(ct.cols["owner"][n]) - 1
    capital = int(min(ow.cols["wealth"][o] * 0.1, ct.cols["revenue"][n] * 0.1))
    ow.cols["wealth"][o] -= capital
    finance.post(w, np.array([n]), "owner investment", capital)
    finance.budgets(w)
    _found_squad(w, n)
    w.version += 1
    w.log_event("ClubLiquidated", {"club_id": old, "successor": new})
    w.log_event("SuccessorFounded", {"club_id": new, "predecessor": old, "comp_id": int(ct.cols["comp_id"][n])})


def _cancel_commitments(w, old: int) -> None:
    """Negotiations and pre-contracts that name the dissolved club fall through; nothing is left pointing at it."""
    from . import contracts, market
    dl, co = w.tables["deals"], w.tables["contracts"]
    if dl.n:
        open_ = np.nonzero((dl.col("stage") <= market.TERMS) & ((dl.col("buyer") == old) | (dl.col("seller") == old)))[0]
        for d in open_.tolist():
            market._fail(w, d, "no longer available")
    future = np.nonzero((co.col("state") == contracts.FUTURE) & (co.col("club_id") == old))[0]
    co.cols["state"][future] = contracts.TERMINATED


def _found_squad(w, n: int) -> None:
    """A successor starts with whoever is on the market (often the old club's own released players, who may come back)
    and, when the country cannot supply a squad, with youth players raised by the new organisation, plus a manager."""
    from . import academy, systems
    ct, pt = w.tables["clubs"], w.tables["persons"]
    academy.sign_free_agents(w, np.array([n]), emergency=True)
    have = int(((pt.col("club_id") == int(ct.id[n])) & (pt.col("status") == 0) & (pt.col("role") == 0)).sum())
    if have < academy.MIN_SQUAD:
        arow = w.tables["assocs"].row(int(ct.cols["assoc_id"][n]))
        academy.youth_intake(w, n, arow, academy.MIN_SQUAD - have, ages=(16, 19), have=np.zeros(0, dtype=np.int64), why="successor")
    systems._fill_manager_vacancies(w)


def check(w) -> list:
    ct = w.tables["clubs"]
    out = []
    if np.any(ct.col("overdue") < 0):
        out.append("distress: negative arrears")
    return out
