"""The autonomous transfer market. Clubs buy what their squad needs, from what they can see and afford; negotiations take
days; sellers and players can say no.

Search never scans the world per club: once per pass the players are indexed by position (and by country) and a club draws a
bounded sample from the slice it can reach. No club knows true ability or potential: it sees only what
``knowledge`` gives it: public information plus what its own scouting department has watched.

Registration rules: real foreign-player limits and work permits are UNKNOWN and not applied unless set in
``meta["foreign_limit"]``; international moves of minors are limited by a simplified SYNTHETIC rule.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import contracts, director, dna, economy2, finance, knowledge, negotiation, owners, registration, staff
from . import migration
from .calendar import day_to_date
from .ids import Kind
from .state import ACTIVE, ROLE_PLAYER, World

TRANSFER, LOAN, FREE, PRE_CONTRACT, LOAN_RETURN, SWAP = 0, 1, 2, 3, 4, 5
KIND_NAMES = ("transfer", "loan", "free transfer", "end of contract move", "return from loan", "player exchange")
BID, TERMS, DONE, FAILED = 0, 1, 2, 3
REASONS = ("", "seller refused", "price too high", "player refused", "player chose another club", "no longer available",
           "not affordable", "registration rule", "withdrawn", "window closed", "no reply", "exchange player refused", "wage budget")
# deals.user states
U_NONE, U_BUY, U_OFFER, U_COUNTER, U_TERMS = 0, 1, 2, 3, 4
WAITING_FOR_USER = (U_OFFER, U_COUNTER, U_TERMS)
NEED = np.array([3, 8, 8, 5])
XI = np.array([1, 4, 4, 2])
SAMPLE = 48
VALUE_KNEE = 8e7
# euros a 27-year-old of level 100 is worth. The second economy model uses the scale the imported levels were read from
# (``db.realdata.estimate_ability`` turns a market value into a level; this is that curve backwards). The first model keeps
# its old, much lower one.
VALUE_BASE, VALUE_BASE_V1 = 550_000.0, 250_000.0


PRICE_CENTRE, PRICE_STRETCH = 85.0, 1.15


def market_value(w: World, rows: np.ndarray, perceived_ability=None) -> np.ndarray:
    """Public estimate of what a player is worth: level, age, years left on the contract and (for the young) promise."""
    pt, co = w.tables["persons"], w.tables["contracts"]
    today = w.calendar.today
    seen = knowledge.public(w, rows)[0] if perceived_ability is None else perceived_ability
    # an estimate is drawn towards the level of the squad around the player, so it spreads less than real levels do; the
    # money in the market was set for the real spread, and prices are stretched back to it (measured, see docs)
    seen = PRICE_CENTRE + PRICE_STRETCH * (np.asarray(seen, dtype=np.float64) - PRICE_CENTRE)
    age = (today - pt.cols["birth_day"][rows]) / 365.25
    young = np.clip((24.0 - age) / 6.0, 0, 1)
    value = _value_base(w) * np.exp((seen + 14.0 * young - 100.0) * 0.075)
    value *= np.interp(age, [16, 19, 23, 27, 30, 33, 36], [0.7, 0.95, 1.1, 1.0, 0.65, 0.3, 0.1])
    c = pt.cols["contract"][rows] - 1
    left = np.where(c >= 0, (co.cols["end"][np.maximum(c, 0)] - today) / 365.25, 0.0) if co.n else np.zeros(len(rows))
    value = value * np.clip(0.35 + 0.33 * left, 0.2, 1.25)
    over = value > VALUE_KNEE                                      # above the knee growth is logarithmic: noise in the public opinion must not price a star at a billion
    return np.where(over, VALUE_KNEE * (1.0 + 0.9 * np.log(np.maximum(value, 1.0) / VALUE_KNEE)), value)


def _value_base(w: World) -> float:
    return VALUE_BASE if economy2.active(w) else VALUE_BASE_V1


# -------------------------------------------------------------------------------------------------------------- windows
def open_months(start_month: int) -> tuple:
    """(main window, mid-season window) of a country whose season starts in ``start_month`` (SYNTHETIC calendar).

    The main window surrounds the first month of the season. The second one is in the middle of it: January where a season
    runs over the new year, July where it follows the calendar year."""
    wrap = lambda m: (m - 1) % 12 + 1  # noqa: E731
    return (wrap(start_month - 1), wrap(start_month), wrap(start_month + 1)), (7 if start_month <= 5 else 1,)


@lru_cache(maxsize=1)
def window_rules() -> dict:
    """Registration periods taken from published dates (``data/transfer_windows_v1.json``)."""
    return json.loads((Path(__file__).with_name("data") / "transfer_windows_v1.json").read_text(encoding="utf-8"))


def window_open(w: World, assoc_row: int, ahead: int = 0) -> bool:
    """May a club of this association register a player from another club, today or ``ahead`` days from now? Talks, free
    agents and pre-contracts are not bound by it."""
    at = w.tables["assocs"]
    date = day_to_date(w.calendar.today + ahead)
    month = int(at.cols["start_month"][assoc_row]) or 7
    main, mid = open_months(month)
    rule = None
    if economy2.active(w) and w.meta.get("data_origin") in ("real", "hybrid"):
        rule = window_rules()["associations"].get(at.str_cols["code"][assoc_row])
    if rule is None:
        return date.month in main + mid
    today = f"{date.month:02d}-{date.day:02d}"
    if any(a <= today <= b for a, b in rule["windows"]):
        return True
    return rule.get("mid") == "synthetic" and date.month in mid


def _wait_for_window(w: World, ready: np.ndarray) -> np.ndarray:
    """A move agreed in talks that began while the buyer's window was shut waits for it to open; the player answers then.
    Returns the talks that can go on today. Talks begun inside a window get no such grace: missing the deadline ends them."""
    deals, ct, at = w.tables["deals"], w.tables["clubs"], w.tables["assocs"]
    today = w.calendar.today
    keep = []
    for d in ready.tolist():
        if int(deals.cols["kind"][d]) not in (FREE, PRE_CONTRACT):
            ar = at.row(int(ct.cols["assoc_id"][ct.row(int(deals.cols["buyer"][d]))]))
            if not window_open(w, ar) and not window_open(w, ar, int(deals.cols["day"][d]) - today):
                deals.cols["next_day"][d] = today + next((n for n in range(1, 367) if window_open(w, ar, n)), 1)
                continue
        keep.append(d)
    return np.array(keep, dtype=np.int64)


def may_register(w: World, person_row: int, club_row: int, squads: dict) -> bool:
    """May this club field the player at all? Separate from contract and from club membership."""
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    if not registration.may_join(w, person_row, club_row, squads):        # minors, list size, quotas, permits: one rule engine
        return False
    aid = int(ct.cols["assoc_id"][club_row])
    nation = int(pt.cols["nation_assoc"][person_row])
    if nation == aid or not at.has(aid):
        return True
    limit = w.meta.get("foreign_limit", {}).get(at.str_cols["code"][at.row(aid)])
    if limit is not None:
        rows = squads.get(int(ct.id[club_row]), np.zeros(0, dtype=np.int64))
        if int((pt.cols["nation_assoc"][rows] != aid).sum()) >= limit:
            return False
    return True


# ----------------------------------------------------------------------------------------------------------------- index
class Index:
    """Players by position, ordered by public value; the home list of each country. Built once per market day."""

    def __init__(self, w: World):
        pt, ct = w.tables["persons"], w.tables["clubs"]
        rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("position") < 4))[0]
        self.value = np.zeros(pt.n)
        self.value[rows] = market_value(w, rows)
        club = contracts.rows_of_clubs(w, pt.cols["club_id"][rows])
        assoc = np.where(club >= 0, ct.cols["assoc_id"][np.maximum(club, 0)], pt.cols["nation_assoc"][rows])
        self.world, self.home = [], []
        for pos in range(4):
            sel = pt.cols["position"][rows] == pos
            r, a = rows[sel], assoc[sel]
            order = np.argsort(self.value[r], kind="stable")
            self.world.append((r[order], self.value[r[order]]))
            by = np.lexsort((self.value[r], a))
            ids, start = np.unique(a[by], return_index=True)
            stop = np.append(start[1:], len(by))
            self.home.append({int(i): (r[by[s:e]], self.value[r[by[s:e]]]) for i, s, e in zip(ids, start, stop)})
        free = rows[(pt.cols["club_id"][rows] == 0) & (pt.cols["scope"][rows] < 2)]
        self.free = [free[pt.cols["position"][free] == p] for p in range(4)]
        # players the user's director has put on the transfer list: clubs see them (nothing creates a buyer, they only get noticed)
        self.listed = [np.zeros(0, dtype=np.int64) for _ in range(4)]
        c = w.meta.get("career")
        if c and c.get("active") and (c.get("listed") or c.get("loan_listed")):
            ids = [int(x) for x in list(c.get("listed", {})) + list(c.get("loan_listed", {})) if pt.has(int(x))]
            lr = np.array(sorted({pt.row(i) for i in ids}), dtype=np.int64)
            lr = lr[(pt.cols["status"][lr] == ACTIVE) & (pt.cols["position"][lr] < 4)] if len(lr) else lr
            self.listed = [lr[pt.cols["position"][lr] == p] for p in range(4)]

    def candidates(self, rng, pos: int, assoc: int, reach: int, ceiling: float, network: dict | None = None) -> np.ndarray:
        """A bounded sample of players a club could look at: mostly the upper part of what it can pay for."""
        out = []
        lists = [(self.home[pos].get(assoc), SAMPLE if reach == 0 else SAMPLE // 2)]
        abroad = sorted(((s, a) for a, s in (network or {}).items() if a != assoc and s >= (0.3 if reach == 0 else 0.1)),
                        reverse=True)[:2 + 2 * reach]
        share = (SAMPLE // 4) * (1 + reach)                       # the countries the club knows, by how well it knows them
        total = sum(s for s, _a in abroad)
        lists += [(self.home[pos].get(a), max(2, int(share * s / total))) for s, a in abroad]
        if reach > 0:                                             # and a few looks further afield: this is how new links begin
            lists.append((self.world[pos], SAMPLE // (6 if reach == 2 else 12)))
        for entry, k in lists:
            if entry is None:
                continue
            rows, values = entry
            hi = int(np.searchsorted(values, ceiling, "right"))
            if hi:
                lo = int(hi * 0.5) if hi > 4 * k else 0
                out.append(rows[rng.integers(lo, hi, min(k, hi))])
        if len(self.free[pos]):
            out.append(self.free[pos][rng.integers(0, len(self.free[pos]), min(8, len(self.free[pos])))])
        if len(self.listed[pos]):
            out.append(self.listed[pos])
        return np.unique(np.concatenate(out)) if out else np.zeros(0, dtype=np.int64)


# ------------------------------------------------------------------------------------------------------------- planning
def squad_needs(w: World, club_row: int, rows: np.ndarray) -> list:
    """[(urgency, position, level to beat)] from numbers, quality of the first choices, age and expiring contracts."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    anchor = float(ct.cols["level_anchor"][club_row])
    today = w.calendar.today
    pos = pt.cols["position"][rows]
    ability = knowledge.estimate(w, int(ct.id[club_row]), rows)["mu"]             # the club's own judgement, not the truth
    age = (today - pt.cols["birth_day"][rows]) / 365.25
    c = pt.cols["contract"][rows] - 1
    leaving = (c >= 0) & (co.cols["end"][np.maximum(c, 0)] < today + 200) if co.n else np.zeros(len(rows), dtype=bool)
    out = []
    form = int(ct.cols["st_form"][club_row]) - 1                      # the manager's own shape sets how many of each he wants
    xi, need = staff.needs_of(form) if form >= 0 else (XI, NEED)
    for p in range(4):
        mine = pos == p
        staying = mine & ~leaving
        best = np.sort(ability[staying])[::-1][:xi[p]]
        short = int(need[p] - staying.sum())
        gap = anchor - (best.mean() if len(best) == xi[p] else anchor - 25)
        old = len(best) and age[staying][np.argsort(-ability[staying])][:xi[p]].mean() > 31.5
        urgency = 1.4 * max(short, 0) + max(gap, 0) / 6.0 + (0.8 if old else 0.0)
        if urgency > 0.6:
            level = anchor - 14 if short >= 2 else (best.min() if len(best) else anchor - 20)
            out.append((urgency, p, float(level)))
    return sorted(out, reverse=True)


def _attraction(w: World, person_row: int, club_row: int, role: int) -> float:
    """How much a player likes the move itself, money aside (0 = indifferent)."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    h = dna.hidden_traits(w, pt.id[person_row:person_row + 1])[0]
    ambition, adapt = h[dna.HIDDEN.index("ambition")], h[dna.HIDDEN.index("adaptability")]
    cur = contracts.rows_of_clubs(w, pt.cols["club_id"][person_row:person_row + 1])[0]
    here = float(ct.cols["reputation"][cur]) if cur >= 0 else 25.0
    step = (float(ct.cols["reputation"][club_row]) - here) / 40.0 * (0.5 + ambition / 20.0)
    abroad = int(ct.cols["assoc_id"][club_row]) != int(pt.cols["nation_assoc"][person_row])
    already = cur >= 0 and ct.cols["assoc_id"][cur] != pt.cols["nation_assoc"][person_row]
    move = -(14.0 - adapt) / 40.0 if abroad and not already else 0.0
    minutes = {1: 0.25, 2: 0.15, 3: 0.0, 4: -0.2, 5: -0.1}.get(role, 0.0)
    return float(step + move + minutes + negotiation.preference(w, person_row, club_row, role))


def asking_price(w: World, person_row: int, seller_row: int, squads: dict, value: float) -> float:
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rows = squads.get(int(ct.id[seller_row]), np.zeros(0, dtype=np.int64))
    view = knowledge.perceived(w, int(ct.id[seller_row]), np.append(rows, person_row))        # the seller's own judgement
    better = int((view[:-1] > view[-1]).sum())
    importance = 1.8 if better < 5 else 1.4 if better < 11 else 1.1 if better < 18 else 0.8
    c = w.meta.get("career")
    if c and c.get("active") and int(ct.id[seller_row]) == int(c["club_id"]):
        listed = c.get("listed", {}).get(str(int(pt.id[person_row])))
        if listed:
            return float(listed)                                  # the director named the price
    if economy2.active(w) and contracts.status_of(w, np.array([person_row]))[0] < contracts.PROFESSIONAL:
        return negotiation.training_compensation(w, person_row, value)
    sell = owners.of(w, seller_row)["plan"]["sell"]
    crisis = (1.0, 0.9, 0.75, 0.65)[int(ct.cols["crisis"][seller_row])]
    return value * importance * (1.35 - 0.5 * sell) * crisis


def scouting_skill(w: World, club_row: int) -> float:
    """1-20: how good the club's scouting department is (its head scout, else what the club itself can do)."""
    ct = w.tables["clubs"]
    staffed = float(ct.cols["st_scout"][club_row])
    return float(np.clip(staffed if staffed > 0 else 0.7 * float(ct.cols["scouting"][club_row]), 1.0, 20.0))


def _study(w: World, club_row: int, cands: np.ndarray, promise: np.ndarray) -> None:
    """Before deciding, the scouting department watches the most promising candidates it does not know well yet: as many as
    its scouts can see in the fortnight between two planning days. The same observations as the director's scouts make."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    cid = int(ct.id[club_row])
    skill = scouting_skill(w, club_row)
    known = knowledge.studied(w, cid)
    views = w.tables["know"].cols["views"]
    order = cands[np.argsort(-promise, kind="stable")]
    fresh = [int(p) for p in order.tolist() if sum(float(views[r]) for r in known.get(int(pt.id[p]), ())) < 4.0]
    fresh = np.array(fresh[:3 + int(skill // 3)], dtype=np.int64)
    if not len(fresh):
        return
    ages = knowledge.ages(w, fresh)
    played = np.clip(0.35 + pt.cols["exposure"][fresh] / 100.0, 0.0, 1.0)             # little to see of a man who does not play
    knowledge.observe(w, np.full(len(fresh), cid), np.full(len(fresh), cid), fresh,
                      knowledge.bias_sd(skill, knowledge.familiarity(w, cid, fresh), ages), played)


def wage_bill(w: World, rows: np.ndarray) -> float:
    """Yearly wages of the given players' running contracts."""
    pt, co = w.tables["persons"], w.tables["contracts"]
    cur = pt.cols["contract"][rows] - 1 if len(rows) else np.zeros(0, dtype=np.int64)
    return float(co.cols["wage"][cur[cur >= 0]].sum())


def pending_wages(w: World, club_id: int, skip: int = -1) -> float:
    """Wages already promised in talks that are still open (free agents, transfers, agreements for later): a commitment the
    contract table does not show yet. Two talks that each fit the budget must not both be signed if together they do not."""
    deals = w.tables["deals"]
    if not deals.n:
        return 0.0
    m = (deals.col("buyer") == club_id) & (deals.col("stage") <= TERMS) & (deals.col("kind") != LOAN)
    if skip >= 0:
        m[skip] = False
    return float(deals.col("wage")[m].sum())


def owed_fees(w: World, club_id: int) -> float:
    """Money a club has promised to pay later: instalments and add-ons not yet paid, and options it is obliged to take up."""
    ob, loans = w.tables["obligations"], w.tables["loans"]
    total = float(ob.col("amount")[(ob.col("payer") == club_id) & (ob.col("paid") == 0)].sum()) if ob.n else 0.0
    if loans.n:
        due = (loans.col("host") == club_id) & (loans.col("state") == 0) & (loans.col("obligation") == 1)
        total += float(loans.col("option")[due].sum())
    return total


def plan_club(w: World, index: Index, club_row: int, squads: dict, open_deals: set, later: bool = False) -> bool:
    """One planning session: the most urgent need, the best target within reach, an opening bid. Returns True if a talk
    started."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rng = w.rng.get("market")
    cid = int(ct.id[club_row])
    if director.is_user_club(w, cid):
        return False                                            # the user's director plans for his club
    rows = squads.get(cid, np.zeros(0, dtype=np.int64))
    anchor = float(ct.cols["level_anchor"][club_row])
    if len(rows):                                              # teenagers count once the club judges them ready
        rows = rows[((w.calendar.today - pt.cols["birth_day"][rows]) >= 19 * 365) | (knowledge.perceived(w, cid, rows) >= anchor - 10)]
    if len(rows) >= (int(ct.cols["squad_target"][club_row]) or 24) + 4:
        return False
    plan = owners.of(w, club_row)
    needs = squad_needs(w, club_row, rows)
    if not needs:
        # an ambitious or trading club may still improve its weakest first choice
        if rng.random() > 0.015 * plan["ambition"] / 10.0 + 0.04 * plan["plan"]["resale"]:
            return False
        p = int(rng.integers(0, 4))
        mine = np.sort(knowledge.perceived(w, cid, rows[pt.cols["position"][rows] == p]))[::-1]
        needs = [(0.5, p, float(mine[:XI[p]].min()) if len(mine) else 40.0)]
    _, pos, level = needs[0]
    budget = max(float(ct.cols["transfer_budget"][club_row]) - owed_fees(w, cid), 0.0)         # what is already promised is not free
    # look at players of the club's own level, not at everybody the money could theoretically buy
    stretch = 22.0 if economy2.active(w) else 10.0          # a club with the money may try for a player clearly better than its own
    sensible = _value_base(w) * np.exp((float(ct.cols["level_anchor"][club_row]) + stretch - 100.0) * 0.075)
    ceiling = max(min(budget * 1.1, sensible), 20_000.0)
    cands = index.candidates(rng, pos, int(ct.cols["assoc_id"][club_row]), int(ct.cols["reach"][club_row]), ceiling,
                             knowledge.network(w, cid))
    cands = cands[(pt.cols["club_id"][cands] != cid) & (pt.cols["loan_from"][cands] == 0) & (pt.cols["status"][cands] == ACTIVE)]
    cands = cands[w.calendar.today - pt.cols["moved_day"][cands] > 200]
    if later and len(cands):                               # nothing can move now: only the free and the soon free
        con = pt.cols["contract"][cands] - 1
        ends = np.where(con >= 0, w.tables["contracts"].cols["end"][np.maximum(con, 0)], 0)
        cands = cands[(pt.cols["club_id"][cands] == 0) | ((con >= 0) & (ends - w.calendar.today < 183))]
    if not len(cands):
        return False
    age = (w.calendar.today - pt.cols["birth_day"][cands]) / 365.25
    low, high = plan["plan"]["age"]
    _study(w, club_row, cands, knowledge.perceived(w, cid, cands) - level - np.clip(low - age, 0, None) * 3.0 - np.clip(age - high, 0, None) * 3.0
           - 6.0 * index.value[cands] / max(budget, 20_000.0))
    seen = knowledge.perceived(w, cid, cands)
    fit = seen - level
    fit -= np.clip(low - age, 0, None) * 3.0 + np.clip(age - high, 0, None) * 3.0
    fit += plan["plan"]["resale"] * np.clip(23 - age, 0, None) * 2.5
    fit += plan["plan"]["local"] * 8.0 * (pt.cols["nation_assoc"][cands] == ct.cols["assoc_id"][club_row])
    fit -= np.clip(seen - (float(ct.cols["level_anchor"][club_row]) + 20), 0, None) * 2.0          # out of reach
    fit += migration.fit(w, club_row, cands)
    cost = index.value[cands] / max(budget, 20_000.0)
    idle = np.where(pt.cols["club_id"][cands] == 0, (w.calendar.today - pt.cols["released_day"][cands]) / 365.25, 0.0)
    fit -= np.where(pt.cols["club_id"][cands] == 0, 4.0 + 4.0 * np.clip(idle, 0, 2), 0.0)     # nobody has seen him play lately
    fit -= 6.0 * cost * (1.0 if plan["strategy"] != 0 else 2.0)
    cur = pt.cols["contract"][rows] - 1
    bill = wage_bill(w, squads.get(cid, rows)) + pending_wages(w, cid)      # what his players cost now and what is promised in open talks: the budget is a ceiling for the club's own signings too
    ceiling = float(ct.cols["wage_budget"][club_row])
    for i in np.argsort(-fit, kind="stable")[:10].tolist():
        p = int(cands[i])
        if fit[i] < -4.0 or int(pt.id[p]) in open_deals:
            continue
        role = int(np.clip(np.rint(2.5 - (seen[i] - float(ct.cols["level_anchor"][club_row])) / 10.0), 1, 4))
        wage = float(contracts.demand(w, np.array([p]), np.array([club_row]))[0])
        if wage > max(ct.cols["wage_budget"][club_row] * 0.2, contracts.market_wage(w, [level + 10], np.array([club_row]))[0] * 1.8):
            continue
        if bill + wage > ceiling * 0.97:
            continue
        if not may_register(w, p, club_row, squads):
            continue
        if _start_deal(w, index, p, club_row, role, wage, budget, squads, rows, later):
            open_deals.add(int(pt.id[p]))
            return True
    return False


def _start_deal(w, index, p: int, buyer: int, role: int, wage: float, budget: float, squads: dict, own: np.ndarray,
                later: bool = False) -> bool:
    pt, ct, co, deals = w.tables["persons"], w.tables["clubs"], w.tables["contracts"], w.tables["deals"]
    rng = w.rng.get("market")
    today = w.calendar.today
    seller = int(contracts.rows_of_clubs(w, pt.cols["club_id"][p:p + 1])[0])
    value = float(index.value[p])
    c = contracts.current(w, p)
    base = dict(person_id=int(pt.id[p]), buyer=int(ct.id[buyer]), day=today, next_day=today + int(rng.integers(2, 7)), wage=int(wage),
                role=role, value=int(value), stage=BID)
    if seller < 0:                                                     # a free agent: talk to the player at once
        base.update(kind=FREE, stage=TERMS)
    else:
        if int(ct.cols["org_id"][seller]) or ct.cols["owner"][seller] == 0:
            return False
        left = (int(co.cols["end"][c]) - today) if c >= 0 else 0
        if 0 < left < 183 and (later or rng.random() < 0.6):
            if (w.tables["contracts"].col("state") == contracts.FUTURE).any() and np.any(
                    co.col("person_id")[co.col("state") == contracts.FUTURE] == pt.id[p]):
                return False
            base.update(kind=PRE_CONTRACT, stage=TERMS, seller=int(ct.id[seller]))
        elif later:
            return False
        else:
            asking = asking_price(w, p, seller, squads, value)
            age = (today - pt.cols["birth_day"][p]) / 365.25
            better = int((pt.cols["ability"][squads.get(int(ct.id[seller]), own)] > pt.cols["ability"][p]).sum())
            clause = int(co.cols["clause"][c]) if c >= 0 else 0
            if better >= 15 and age < 24 and (budget < asking or rng.random() < 0.4):
                base.update(kind=LOAN, seller=int(ct.id[seller]), asking=int(value * 0.06), offer=int(min(budget, value * 0.05)),
                            share=int(rng.integers(3, 11) * 10),
                            option=int(value * 1.3) if rng.random() < 0.35 else 0, obligation=int(rng.random() < 0.15))
                if base["obligation"] and base["option"] > budget:
                    base["obligation"] = 0                              # no commitment the club cannot pay
            elif clause and clause <= budget:
                base.update(kind=TRANSFER, stage=TERMS, seller=int(ct.id[seller]), asking=clause, offer=clause, clause_used=1)
            else:
                offer = min(budget, asking * rng.uniform(0.7, 1.02) * (1.0 - float(np.clip(0.012 * ct.cols["st_negot"][buyer], -0.08, 0.08))))
                if offer < asking * 0.6:
                    return False
                extra = dict()
                if offer > ct.cols["balance"][buyer] * 0.5 and rng.random() < 0.8:
                    extra["installments"] = int(rng.integers(2, 4))
                if rng.random() < 0.25:
                    extra["addon"] = int(offer * 0.1)
                if age < 23 and rng.random() < 0.3:
                    extra["sellon"] = int(rng.integers(1, 5) * 5)
                swap = _swap_candidate(w, own, squads.get(int(ct.id[seller])), pt.cols["position"][p])
                if swap is not None and rng.random() < 0.06:
                    extra.update(swap=int(pt.id[swap]))
                    offer = max(0.0, offer - 0.7 * float(index.value[swap]))
                base.update(kind=TRANSFER, seller=int(ct.id[seller]), asking=int(asking), offer=int(offer), **extra)
    if seller >= 0 and director.is_user_club(w, int(ct.id[seller])) and _turned_down(w, int(pt.id[p]), int(ct.id[buyer])):
        return False
    if seller >= 0 and base.get("stage") == BID and director.is_user_club(w, int(ct.id[seller])):
        base.update(user=U_OFFER, exp=today + 8)                 # the user's director decides on offers for his players
    deals.append(w.ids.allocate_many(Kind.RECORD, 1), **base)
    return True


ASK_AGAIN_DAYS = 180


def _turned_down(w, person_id: int, buyer_id: int) -> bool:
    """Was this club told no for this player (by him or by the seller) in the last half year?"""
    d = w.tables["deals"]
    if not d.n:
        return False
    said_no = [REASONS.index(r) for r in ("seller refused", "player refused", "player chose another club")]
    return bool(((d.col("person_id") == person_id) & (d.col("buyer") == buyer_id) & (d.col("stage") == FAILED)
                 & np.isin(d.col("reason"), said_no) & (d.col("day") >= w.calendar.today - ASK_AGAIN_DAYS)).any())


def _swap_candidate(w, own: np.ndarray, theirs, wanted_pos: int):
    """A surplus player of the buyer who fills a position the seller is short of."""
    pt = w.tables["persons"]
    if theirs is None or len(own) < 22:
        return None
    for pos in range(4):
        mine = own[pt.cols["position"][own] == pos]
        if pos != wanted_pos and len(mine) > NEED[pos] and int((pt.cols["position"][theirs] == pos).sum()) < NEED[pos]:
            return int(mine[np.argsort(pt.cols["ability"][mine], kind="stable")][len(mine) // 3])
    return None


# ---------------------------------------------------------------------------------------------------------- negotiation
def _package(deals, d: int) -> float:
    """What a contract offer is worth a year to the player: wage, signing bonus spread over the years, appearance bonuses at ~20 games."""
    years = max(int(deals.cols["years"][d]), 1)
    return float(deals.cols["wage"][d]) + float(deals.cols["signing"][d]) / years + 0.5 * 20.0 * float(deals.cols["bonus"][d])


def _loan_willingness(w, pid: int, seller_id: int) -> float:
    """A club lends a player it does not need: the more important he is to the squad, the less likely."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    if not pt.has(pid) or not seller_id or not ct.has(seller_id):
        return 0.5
    team = np.nonzero((pt.col("club_id") == seller_id) & (pt.col("status") == ACTIVE))[0]
    better = int((pt.cols["ability"][team] > pt.cols["ability"][pt.row(pid)]).sum())
    return 0.2 if better < 6 else 0.55 if better < 11 else 0.85


def _player_counter(w, d: int, p: int) -> None:
    """The player turns the terms down but names the wage at which he would sign (the user decides whether to meet it)."""
    deals, ct = w.tables["deals"], w.tables["clubs"]
    buyer = ct.row(int(deals.cols["buyer"][d]))
    ask = float(contracts.demand(w, np.array([p]), np.array([buyer]))[0])
    deals.cols["wage_ask"][d] = int(ask * 1.03)
    deals.cols["rounds"][d] += 1
    deals.cols["user"][d], deals.cols["exp"][d] = U_TERMS, w.calendar.today + 7


def _promised(w: World, deal_id: int) -> list:
    c = w.meta.get("career") or {}
    return c.get("deal_promises", {}).get(str(deal_id), [])


def _fail(w, d: int, reason: str) -> None:
    deals = w.tables["deals"]
    deals.cols["stage"][d] = FAILED
    deals.cols["reason"][d] = REASONS.index(reason)
    deals.cols["exp"][d] = w.calendar.today                              # a closed talk keeps the day it closed (see _prune_deals)


def negotiate(w: World, squads: dict) -> None:
    """Today's steps of every open talk: sellers answer, then players choose among the offers they hold."""
    deals, pt, ct = w.tables["deals"], w.tables["persons"], w.tables["clubs"]
    if not deals.n:
        return
    today = w.calendar.today
    rng = w.rng.get("market")
    user_wait = np.isin(deals.col("user"), WAITING_FOR_USER)
    due = np.nonzero((deals.col("stage") <= TERMS) & (deals.col("next_day") <= today) & ~user_wait)[0]
    for d in due[deals.cols["stage"][due] == BID].tolist():
        asking, offer = float(deals.cols["asking"][d]), float(deals.cols["offer"][d])
        buyer = ct.row(int(deals.cols["buyer"][d]))
        mine = int(deals.cols["user"][d]) == U_BUY                    # the user's own bid: the seller answers by the same rules
        if deals.cols["kind"][d] == LOAN:
            ok = rng.random() < (0.75 if not mine else _loan_willingness(w, int(deals.cols["person_id"][d]), int(deals.cols["seller"][d])))
        else:
            ok = offer >= asking * 0.97
        if ok:
            deals.cols["stage"][d], deals.cols["next_day"][d] = TERMS, today + int(rng.integers(1, 5))
            if mine:
                deals.cols["user"][d], deals.cols["exp"][d] = U_TERMS, today + 10      # agreed with the club: now the player
        elif mine and deals.cols["kind"][d] == TRANSFER and offer >= asking * 0.7 and deals.cols["rounds"][d] < 3:
            deals.cols["asking"][d] = int(max((offer + asking) / 2.0, asking * 0.93))      # the seller names a lower price; the user decides
            deals.cols["rounds"][d] += 1
            deals.cols["user"][d], deals.cols["exp"][d] = U_COUNTER, today + 7
        elif deals.cols["kind"][d] == TRANSFER and not mine and offer >= asking * 0.7 and deals.cols["rounds"][d] < 3:
            counter = (offer + asking) / 2.0                          # counter-offer; the buyer may raise
            raised = min(float(ct.cols["transfer_budget"][buyer]), max(offer * 1.08, counter * rng.uniform(0.95, 1.05)))
            if raised <= offer:
                _fail(w, d, "price too high")
                continue
            deals.cols["offer"][d], deals.cols["asking"][d] = int(raised), int(max(counter, asking * 0.93))
            deals.cols["rounds"][d] += 1
            deals.cols["next_day"][d] = today + int(rng.integers(2, 6))
        else:
            _fail(w, d, "seller refused")
    ready = due[deals.cols["stage"][due] == TERMS]
    ready = ready[deals.cols["next_day"][ready] <= today]
    ready = ready[deals.cols["user"][ready] != U_TERMS]            # the user has not made his terms yet
    ready = _wait_for_window(w, ready)
    by_player: dict = {}
    for d in ready.tolist():
        by_player.setdefault(int(deals.cols["person_id"][d]), []).append(d)
    for pid, talks in by_player.items():
        p = pt.row(pid)
        if pt.cols["status"][p] != ACTIVE or pt.cols["loan_from"][p]:
            for d in talks:
                _fail(w, d, "no longer available")
            continue
        scores = []
        for d in talks:
            buyer = ct.row(int(deals.cols["buyer"][d]))
            ask = float(contracts.demand(w, np.array([p]), np.array([buyer]))[0])
            money = _package(deals, d) / max(ask, 1.0) - 1.0
            score = money + _attraction(w, p, buyer, int(deals.cols["role"][d])) + rng.normal(0, 0.18)
            score -= negotiation.NOT_KEPT_PENALTY * negotiation.broken_by(w, int(deals.cols["buyer"][d]), pid)
            if int(deals.cols["user"][d]):
                score += negotiation.promise_bonus(w, p, buyer, _promised(w, int(deals.id[d])))
            if pt.cols["club_id"][p] == 0:
                score += min((today - int(pt.cols["released_day"][p])) / 365.25, 1.0) * 0.5 + 0.15
            elif deals.cols["kind"][d] == LOAN:
                score += 0.15
            scores.append(score)
        best = int(np.argmax(scores))
        for k, d in enumerate(talks):
            if scores[best] < -0.12:
                if int(deals.cols["user"][d]) == U_BUY and deals.cols["rounds"][d] < 6 and k == best \
                        and _package(deals, d) < 0.97 * float(contracts.demand(w, np.array([p]), np.array([ct.row(int(deals.cols["buyer"][d]))]))[0]) * (1 + 0.5):
                    _player_counter(w, d, p)                       # he does not walk away: he says what it would take
                else:
                    _fail(w, d, "player refused")
            elif k != best:
                _fail(w, d, "player chose another club")
        if scores[best] >= -0.12:
            _complete(w, talks[best], p, squads)


def record(w: World, person_id: int, old: int, new: int, kind: int, fee: int, value: int = 0, sellon: int = 0,
           installments: int = 0, addon: int = 0) -> None:
    tr, pt = w.tables["transfers"], w.tables["persons"]
    tr.append(w.ids.allocate_many(Kind.RECORD, 1), person_id=person_id, from_club=old, to_club=new, day=w.calendar.today,
              kind=kind, fee=fee, value=value, sellon=sellon, installments=installments, addon=addon)
    pt.cols["moved_day"][pt.row(person_id)] = w.calendar.today
    w.version += 1
    w.log_event("PlayerTransferred", {"person_id": int(person_id), "from": int(old), "to": int(new), "kind": KIND_NAMES[kind],
                                      "fee": int(fee)})


def _owe(w, payer: int, payee: int, amount: int, due: int, person: int, apps: int = 0) -> None:
    ob = w.tables["obligations"]
    ob.append(w.ids.allocate_many(Kind.RECORD, 1), payer=payer, payee=payee, amount=amount, due=due, person_id=person, apps=apps)


def _pay(w, payer_row: int, payee_row: int, amount: float, person: int) -> None:
    """A transfer payment between two clubs: it leaves one ledger and arrives in the other."""
    if amount <= 0:
        return
    finance.post(w, payer_row, "transfer fees paid", -amount, ref=person)
    finance.post(w, payee_row, "transfer income", amount, ref=person)


def _sell_on(w, person: int, seller: int, fee: float) -> None:
    """A club that sold with a share of the next sale gets it from the seller."""
    tr, ct = w.tables["transfers"], w.tables["clubs"]
    mine = np.nonzero((tr.col("person_id") == person) & (tr.col("to_club") == seller) & (tr.col("sellon") > 0))[0]
    if len(mine) and fee > 0:
        i = int(mine[-1])
        old = int(tr.cols["from_club"][i])
        if ct.has(old):
            _pay(w, ct.row(seller), ct.row(old), fee * int(tr.cols["sellon"][i]) / 100.0, person)


def _complete(w: World, d: int, p: int, squads: dict) -> None:
    deals, pt, ct, co = w.tables["deals"], w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    rng = w.rng.get("market")
    today = w.calendar.today
    kind = int(deals.cols["kind"][d])
    buyer = ct.row(int(deals.cols["buyer"][d]))
    pid, new = int(pt.id[p]), int(ct.id[buyer])
    old = int(pt.cols["club_id"][p])
    seller_id = int(deals.cols["seller"][d])
    if seller_id and old != seller_id:
        return _fail(w, d, "no longer available")
    if int(pt.cols["role"][p]) != ROLE_PLAYER or int(pt.cols["status"][p]) != ACTIVE:
        return _fail(w, d, "no longer available")                      # retired during the talks (and perhaps already on a staff career)
    if kind != PRE_CONTRACT and negotiation.has_future_contract(w, pid):
        return _fail(w, d, "no longer available")
    if not may_register(w, p, buyer, squads):
        return _fail(w, d, "registration rule")
    other = int(deals.cols["swap"][d])
    if other and pt.has(other):
        q = pt.row(other)
        if (int(pt.cols["club_id"][q]) != new or not negotiation.swap_consents(w, q, ct.row(old))
                or negotiation.has_future_contract(w, other)):
            return _fail(w, d, "exchange player refused")
    age = (today - pt.cols["birth_day"][p]) / 365.25
    years = 1 if age >= 33 else 2 if age >= 30 else int(rng.integers(2, 5))
    wage, role = float(deals.cols["wage"][d]), int(deals.cols["role"][d])
    fee = int(deals.cols["offer"][d])
    signing = wage * (0.25 if kind == FREE else 0.1)
    mine = int(deals.cols["user"][d]) == U_BUY and int(deals.cols["years"][d]) > 0
    if mine:                                                      # the user's own contract terms
        years, signing = int(deals.cols["years"][d]), float(deals.cols["signing"][d])
    # a player under contract moves only while the buyer's window is open, whoever runs the buyer: talks that outlast the
    # deadline are off (talks begun while it was shut waited for it, see _wait_for_window). Free agents and agreements for
    # a later date are signed all year.
    if kind not in (FREE, PRE_CONTRACT) and not window_open(w, w.tables["assocs"].row(int(ct.cols["assoc_id"][buyer]))):
        return _fail(w, d, "window closed")
    own_deal = int(deals.cols["user"][d]) == 0                  # the club's own decision; the user's director decides for his club
    owed = owed_fees(w, new) if own_deal else 0.0
    if kind != LOAN and (fee + signing + owed) > max(ct.cols["balance"][buyer], 0) * (1.0 if deals.cols["installments"][d] == 0 else 3.0) + ct.cols["revenue"][buyer] * 0.1:
        return _fail(w, d, "not affordable")
    if own_deal and kind != LOAN and len(squads.get(new, ())) >= 16:       # the budget may have fallen, or another deal been signed, since the talk began
        if wage_bill(w, squads.get(new, np.zeros(0, dtype=np.int64))) + pending_wages(w, new, skip=d) + wage > float(ct.cols["wage_budget"][buyer]):
            return _fail(w, d, "wage budget")
    deals.cols["stage"][d] = DONE
    deals.cols["exp"][d] = w.calendar.today
    if kind == PRE_CONTRACT:
        old_row = contracts.current(w, p)
        if old_row < 0 or np.any(co.col("person_id")[co.col("state") == contracts.FUTURE] == pid):
            return _fail(w, d, "no longer available")
        rows = contracts.sign(w, [p], [buyer], wage, years + 1, role)           # agreed now, starts when the old one ends
        co.cols["state"][old_row], co.cols["ended"][old_row] = contracts.ACTIVE_C, 0
        co.cols["state"][rows] = contracts.FUTURE
        co.cols["start"][rows] = co.cols["end"][old_row] + 1
        pt.cols["contract"][p] = old_row + 1
        w.log_event("PreContractSigned", {"person_id": pid, "club_id": new, "from": old})
        return
    squads[new] = np.append(squads.get(new, np.zeros(0, dtype=np.int64)), p)
    if old in squads:
        squads[old] = squads[old][squads[old] != p]
    if kind == LOAN:
        seller = ct.row(old)
        c = contracts.current(w, p)
        if c < 0:
            return
        _pay(w, buyer, seller, fee, pid)
        co.cols["loan_to"][c], co.cols["loan_share"][c] = new, deals.cols["share"][d]
        month = int(w.tables["assocs"].cols["start_month"][w.tables["assocs"].row(int(ct.cols["assoc_id"][buyer]))]) or 7
        from .calendar import ymd_to_day
        y = w.calendar.date.year
        until = min(x for x in (ymd_to_day(y, month, 1), ymd_to_day(y + 1, month, 1), ymd_to_day(y + 2, month, 1)) if x > today + 120) - 1
        pt.cols["loan_from"][p], pt.cols["loan_until"][p] = old, min(until, int(co.cols["end"][c]))
        pt.cols["club_id"][p], pt.cols["squad"][p] = new, 0
        w.tables["loans"].append(w.ids.allocate_many(Kind.RECORD, 1), person_id=pid, parent=old, host=new,
                                 option=deals.cols["option"][d], obligation=deals.cols["obligation"][d], state=0)
        record(w, pid, old, new, LOAN, fee, int(deals.cols["value"][d]))
        return
    if old and seller_id:
        seller = ct.row(old)
        parts = max(1, int(deals.cols["installments"][d]))
        _pay(w, buyer, seller, fee / parts, pid)
        for k in range(1, parts):
            _owe(w, new, old, int(fee / parts), today + 365 * k, pid)
        if deals.cols["addon"][d]:
            _owe(w, new, old, int(deals.cols["addon"][d]), today + 360, pid, apps=15)
        _sell_on(w, pid, old, fee)
        if director.is_user_club(w, old):                  # the owner may have agreed that sales pay for purchases
            back = int(fee / parts * float(w.meta["career"].get("may_keep_sales", 0.0)))
            ct.cols["transfer_budget"][seller] = int(ct.cols["transfer_budget"][seller]) + back
        at_home = int(ct.cols["assoc_id"][seller])
        if at_home != int(ct.cols["assoc_id"][buyer]):
            exports = w.meta.setdefault("exports", {})
            exports[str(at_home)] = exports.get(str(at_home), 0) + fee
        c = contracts.current(w, p)
        if c >= 0:
            contracts.end(w, np.array([c]), contracts.TERMINATED)
    rows = contracts.sign(w, [p], [buyer], wage, years, role, signing=signing,
                          clause=int(deals.cols["clause"][d]) if mine else 0, option=int(deals.cols["opt"][d]) if mine else 0)
    if mine:
        co.cols["appearance_bonus"][rows] = int(deals.cols["bonus"][d])
        negotiation.record(w, pid, new, _promised(w, int(deals.id[d])))
    finance.post(w, buyer, "signing bonuses and compensation", -signing, ref=pid)
    ct.cols["transfer_budget"][buyer] = max(0, int(ct.cols["transfer_budget"][buyer]) - fee)
    pt.cols["club_id"][p], pt.cols["released_day"][p], pt.cols["squad"][p] = new, 0, 0
    pt.cols["unlisted"][p] = 0
    swap = int(deals.cols["swap"][d])
    record(w, pid, old, new, SWAP if swap else kind, fee, int(deals.cols["value"][d]), int(deals.cols["sellon"][d]),
           int(deals.cols["installments"][d]), int(deals.cols["addon"][d]))
    if swap and pt.has(swap):
        q = pt.row(swap)
        if (pt.cols["club_id"][q] == new and pt.cols["status"][q] == ACTIVE and pt.cols["role"][q] == ROLE_PLAYER
                and not pt.cols["loan_from"][q] and old):
            seller = ct.row(old)
            c = contracts.current(w, q)
            swapped = float(co.cols["wage"][c]) if c >= 0 else float(contracts.demand(w, np.array([q]), np.array([seller]))[0])
            contracts.sign(w, [q], [seller], swapped, 3, 3)
            pt.cols["club_id"][q] = old
            pt.cols["unlisted"][q] = 0
            record(w, swap, new, old, SWAP, 0)
    registration.refresh_club(w, buyer, squads)


def loan_returns(w: World) -> None:
    pt, co, ct, loans = w.tables["persons"], w.tables["contracts"], w.tables["clubs"], w.tables["loans"]
    if not loans.n:
        return
    today = w.calendar.today
    for i in np.nonzero(loans.col("state") == 0)[0].tolist():
        pid = int(loans.cols["person_id"][i])
        p = pt.row(pid)
        if pt.cols["status"][p] != ACTIVE:
            loans.cols["state"][i] = 1
            pt.cols["loan_from"][p] = 0
            continue
        if pt.cols["loan_until"][p] >= today:
            continue
        parent, host = int(loans.cols["parent"][i]), int(loans.cols["host"][i])
        loans.cols["state"][i] = 1
        pt.cols["loan_from"][p] = pt.cols["loan_until"][p] = 0
        c = contracts.current(w, p)
        if c >= 0:
            co.cols["loan_to"][c] = co.cols["loan_share"][c] = 0
        option = int(loans.cols["option"][i])
        h = ct.row(host)
        must = bool(loans.cols["obligation"][i])
        buys = option and c >= 0 and not negotiation.has_future_contract(w, pid) and (
            must or (option <= ct.cols["transfer_budget"][h] and may_register(w, p, h, _squads_now(w))
                     and knowledge.perceived(w, host, np.array([p]))[0] >= ct.cols["level_anchor"][h] - 3))
        if buys:
            wage = float(contracts.demand(w, np.array([p]), np.array([h]))[0])
            parts = 3 if option > ct.cols["transfer_budget"][h] else 1     # owed anyway: spread what cannot be paid at once
            _pay(w, h, ct.row(parent), option / parts, pid)
            for k in range(1, parts):
                _owe(w, host, parent, int(option / parts), today + 365 * k, pid)
            ct.cols["transfer_budget"][h] = max(0, int(ct.cols["transfer_budget"][h]) - int(option / parts))
            contracts.end(w, np.array([c]), contracts.TERMINATED)
            contracts.sign(w, [p], [h], wage, 3, 2)
            record(w, pid, parent, host, TRANSFER, option)
            loans.cols["state"][i] = 2
        elif c >= 0:
            pt.cols["club_id"][p] = parent
            record(w, pid, host, parent, LOAN_RETURN, 0)
        else:
            pt.cols["club_id"][p], pt.cols["released_day"][p] = 0, today
            w.version += 1


def _squads_now(w: World) -> dict:
    from . import academy
    return academy._club_players(w)[1]


def pay_obligations(w: World) -> None:
    """Instalments and conditional add-ons that fall due."""
    ob, ct, ps = w.tables["obligations"], w.tables["clubs"], w.tables["pstats"]
    if not ob.n:
        return
    due = np.nonzero((ob.col("paid") == 0) & (ob.col("due") <= w.calendar.today))[0]
    for i in due.tolist():
        payer, payee = int(ob.cols["payer"][i]), int(ob.cols["payee"][i])
        need = int(ob.cols["apps"][i])
        ob.cols["paid"][i] = 1
        if need:
            mine = (ps.col("person_id") == ob.cols["person_id"][i]) & (ps.col("club_id") == payer)
            if int(ps.col("apps")[mine].sum()) < need:
                ob.cols["paid"][i] = 2                              # condition not met
                continue
        _pay(w, ct.row(payer), ct.row(payee), float(ob.cols["amount"][i]), int(ob.cols["person_id"][i]))


def market_day(w: World) -> None:
    """Daily: open talks move; clubs whose window is open plan on their own weekday (fortnightly); free agents are
    approached all year by clubs that are short."""
    from . import academy
    ct, at, deals = w.tables["clubs"], w.tables["assocs"], w.tables["deals"]
    today = w.calendar.today
    open_assoc = np.array([int(at.id[r]) for r in range(at.n) if window_open(w, r)], dtype=np.int64)
    rows = finance.business_clubs(w)
    rows = rows[(ct.cols["owner"][rows] > 0) & (ct.cols["comp_id"][rows] != 0)]
    is_open = np.isin(ct.cols["assoc_id"][rows], open_assoc)
    turn = rows[((rows % 14 == today % 14) & is_open) | ((rows % 42 == today % 42) & ~is_open)]
    due = bool(deals.n) and bool(((deals.col("stage") <= TERMS) & (deals.col("next_day") <= today)).any())
    if not len(turn) and not due:
        return
    _, squads = academy._club_players(w)
    if deals.n:
        _user_expiry(w)
    if due:
        negotiate(w, squads)
    if len(turn):
        index = Index(w)
        talking: dict = {}                                    # a club does not bid twice for the same player
        if deals.n:
            live = deals.col("stage") <= TERMS
            for b, p in zip(deals.col("buyer")[live].tolist(), deals.col("person_id")[live].tolist()):
                talking.setdefault(b, set()).add(p)
        for r in turn.tolist():
            plan_club(w, index, r, squads, talking.get(int(ct.id[r]), set()),
                      later=int(ct.cols["assoc_id"][r]) not in set(open_assoc.tolist()))
    _prune_deals(w)


def _user_expiry(w: World) -> None:
    """The user did not answer in time: an offer for his player lapses, a club or player he kept waiting walks away."""
    deals = w.tables["deals"]
    late = np.nonzero((deals.col("stage") <= TERMS) & np.isin(deals.col("user"), WAITING_FOR_USER) & (deals.col("exp") > 0)
                      & (deals.col("exp") < w.calendar.today))[0]
    for d in late.tolist():
        _fail(w, d, "no reply" if deals.cols["user"][d] == U_OFFER else "withdrawn")


def _prune_deals(w: World) -> None:
    """Closed talks are kept for 120 days after they CLOSED (the browser shows them), then dropped; completed moves stay in
    ``transfers``. A talk that waited months for a transfer window must not be dropped the day it closes, before the inbox has
    told the user how it ended; ``exp`` holds the closing day (older saves have the last answer day, which is never later)."""
    from . import archive
    deals = w.tables["deals"]
    if deals.n and w.calendar.date.day == 1:
        closed = np.maximum(deals.col("exp"), deals.col("day"))
        archive._drop(deals, (deals.col("stage") >= DONE) & (closed < w.calendar.today - 120))


def check(w: World) -> list:
    pt, ct = w.tables["persons"], w.tables["clubs"]
    out = []
    loaned = np.nonzero(pt.col("loan_from") != 0)[0]
    if len(loaned) and np.any(pt.col("club_id")[loaned] == pt.col("loan_from")[loaned]):
        out.append("market: loaned player still at the parent club")
    ob = w.tables["obligations"]
    if ob.n and np.any(ob.col("amount") < 0):
        out.append("market: negative obligation")
    return out


def sys_market(w: World) -> None:
    """The business day: contracts, wages, loans, instalments and the market."""
    if not finance.enabled(w) or not w.tables["economy"].n:
        return
    today, date = w.calendar.today, w.calendar.date
    if today == w.calendar.start_day:
        contracts.cover(w)
        registration.refresh_all(w)
        return
    contracts.close_inactive(w)
    if date.day == 1:
        contracts.refresh_wage_scale(w)
        contracts.cover(w)
        registration.refresh_all(w)                                     # lists are rebuilt every month; windows decide who can join
        contracts.monthly_wages(w)
        contracts.renewals(w)
        if date.month == 7:
            contracts.compact(w)
    if date.day == 1 and date.month == 7:
        knowledge.forget(w)
    loan_returns(w)
    negotiation.check_promises(w)
    contracts.expire(w)
    pay_obligations(w)
    market_day(w)
    registration.sync_periods(w)
