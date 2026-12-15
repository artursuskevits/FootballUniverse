"""Football economy, second model (v0.3). New worlds use it; worlds saved before keep the first one (``finance.py``),
because switching the books of a running world would move every club's income overnight.

What changed: a club's income is no longer only its share of its country's market. It has

* the broadcasting deal of its DIVISION (``data/economy_v2.json``; renegotiated every few seasons by the league's own pull),
* its home market (as before: population, income, interest), and
* its own FOLLOWING abroad (``clubs.following``: yearly euros of commercial income that following is worth). It starts from
  the published revenue where one is on file (``data/club_finance_v1.json``) and otherwise from the quality of the squad,
  and then follows results, so a small club can grow into an international name and a famous one can fade,
* match days at its own ground (tickets and hospitality), and money from continental competitions.

Every figure is an estimate or a game value except where the data files say otherwise; nothing here is a club's account."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import owners
from . import knowledge
from .ids import Kind
from .state import World

# yearly running costs as shares of expected revenue (player wages come from the contracts themselves)
STAFF, ADMIN, UPKEEP = 0.085, 0.09, 0.03
OTHER_COSTS = 0.27                       # all of the above with training, academy, scouting, travel and matchday, for planning
HOME_GAMES = 24
# the part of the first model's home market that is still counted as a club's own commercial income, because broadcasting,
# match days, continental money and the following abroad are now counted separately. Where a league sells a large
# broadcasting deal that part is small (set so that the big leagues add up to roughly what UEFA reports for them); without
# one, local sponsors and the shop remain most of what a club lives on
HOME_SHARE_BIG, HOME_SHARE = 0.24, 0.6
BIG_DEAL = 4e8
PRIZE_SHARE = 0.25                      # domestic prize money; most of what a league pays out is broadcasting, counted above
FOLLOWING_BASE = 3.8e8                   # euros a year the audience abroad of one of the world's few most watched clubs is worth
# the audience abroad is concentrated: it halves around the ninth most watched squad and is a twentieth around the thirtieth
FOLLOWING_HALF, FOLLOWING_FALL = 8.0, 2.2
SPONSOR_KINDS = ("shirt", "kit", "stadium", "partners")
SPONSOR_SPLIT = (0.36, 0.30, 0.10, 0.24)


@lru_cache(maxsize=1)
def config() -> dict:
    return json.loads((Path(__file__).with_name("data") / "economy_v2.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def reports() -> list:
    return json.loads((Path(__file__).with_name("data") / "club_finance_v1.json").read_text(encoding="utf-8"))["clubs"]


def active(w: World) -> bool:
    return w.meta.get("economy_model") == 2


# ---------------------------------------------------------------------------------------------------------- the squad
def squad_quality(w: World, rows: np.ndarray) -> np.ndarray:
    """How strong each club's squad looks from outside, relative to the best twenty clubs of the world today (1.0 = their
    average). Relative on purpose: a world where everybody gets better does not get richer for it."""
    from . import market
    ct, pt = w.tables["clubs"], w.tables["persons"]
    have = np.nonzero((pt.col("status") == 0) & (pt.col("role") == 0) & (pt.col("club_id") != 0))[0]
    worth = np.zeros(ct.n)
    if len(have):
        club = pt.cols["club_id"][have]
        org = dict(zip(ct.ids().tolist(), ct.col("org_id").tolist()))
        row_of = {int(i): r for r, i in enumerate(ct.ids().tolist())}
        home = np.array([row_of.get(int(org.get(int(c)) or c), -1) for c in club], dtype=np.int64)
        value = 250_000.0 * np.exp((knowledge.public(w, have)[0] - 100.0) * 0.045)
        keep = home >= 0
        home, value = home[keep], value[keep]
        order = np.lexsort((-value, home))
        home, value = home[order], value[order]
        rank = np.arange(len(home)) - np.searchsorted(home, home, "left")
        best = rank < 18
        np.add.at(worth, home[best], value[best])
    top = np.sort(worth)[::-1][:20]
    return worth[rows] / max(float(top.mean()) if len(top) else 1.0, 1.0)


def audience(quality: np.ndarray) -> np.ndarray:
    """Share (0-1) of the largest following abroad a squad earns, from its place among all squads of the world."""
    rank = np.empty(len(quality))
    rank[np.argsort(-quality, kind="stable")] = np.arange(len(quality))
    return np.where(quality > 0, 1.0 / (1.0 + (rank / FOLLOWING_HALF) ** FOLLOWING_FALL), 0.0)


# ---------------------------------------------------------------------------------------------------------- broadcasting
def _tiers(w) -> np.ndarray:
    from . import finance
    return finance._club_tiers(w)


def tv_deals(w: World) -> dict:
    """``{"assoc_id:tier": deal}`` for the divisions that have a configured broadcasting pool."""
    deals = w.meta.get("tv_deals")
    if deals is None:
        at = w.tables["assocs"]
        by_code = {c: int(i) for c, i in zip(at.str_cols["code"], at.ids().tolist())}
        deals = {}
        for i, d in enumerate(config()["tv_pools"]):
            if d["assoc"] in by_code:
                deals[f"{by_code[d['assoc']]}:{d['tier']}"] = {"pool": float(d["pool"]), "status": d["status"],
                                                               "until": w.calendar.date.year + 2 + i % 3, "pull": 0.0}
        w.meta["tv_deals"] = deals
    return deals


def renegotiate_tv(w: World, rows: np.ndarray) -> None:
    """Yearly: a deal that has run out is sold again. It grows with prices and with what the league has gained or lost in
    audience since the last sale: the following of its clubs."""
    ct = w.tables["clubs"]
    deals = tv_deals(w)
    tiers = _tiers(w)[rows]
    rng = w.rng.get("economy")
    year = w.calendar.date.year
    total = float(ct.cols["following"][rows].sum()) or 1.0
    for key in sorted(deals):
        d = deals[key]
        aid, tier = (int(x) for x in key.split(":"))
        sel = rows[(ct.cols["assoc_id"][rows] == aid) & (tiers == tier)]
        if not len(sel):
            continue
        pull = float(ct.cols["following"][sel].sum()) / total             # the league's share of the world's audience
        if d["pull"] <= 0:
            d["pull"] = pull
        if year < d["until"]:
            continue
        gain = float(np.clip((pull / max(d["pull"], 1e-9)) ** 0.6, 0.82, 1.22))
        factor = gain * 1.02 ** 3 * float(np.exp(rng.normal(0.0, 0.05)))
        d.update(pool=d["pool"] * factor, pull=pull, until=year + 3, status="SIMULATED")
        w.log_event("TvDealSigned", {"assoc_id": aid, "tier": tier, "pool": int(d["pool"]), "change": round(factor - 1.0, 3)})


def _tv_income(w, rows: np.ndarray, tiers: np.ndarray, quality: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    """Each configured pool is split into an equal share, a share by last season's place and a share by popularity."""
    ct = w.tables["clubs"]
    split = config()["tv_split"]
    out = fallback.copy()
    for key, d in tv_deals(w).items():
        aid, tier = (int(x) for x in key.split(":"))
        sel = np.nonzero((ct.cols["assoc_id"][rows] == aid) & (tiers == tier))[0]
        n = len(sel)
        if not n:
            continue
        rep = ct.cols["reputation"][rows[sel]].astype(float)
        place = ct.cols["last_pos"][rows[sel]].astype(float) / 100.0
        if not place.any():                                      # no season finished yet: the standing of the clubs
            place = np.argsort(np.argsort(-rep, kind="stable")) / max(n - 1, 1)
        merit = 1.5 - place
        popular = np.sqrt(quality[sel] + 0.02)
        share = split["equal"] / n + split["merit"] * merit / merit.sum() + split["popularity"] * popular / popular.sum()
        # the pool belongs to a division of the usual size: a smaller one is not worth the whole deal
        out[sel] = d["pool"] * share * min(1.0, n / 18.0)
    return out


# ---------------------------------------------------------------------------------------------------------- forecast
def _continental_expected(w, rows: np.ndarray, tiers: np.ndarray) -> np.ndarray:
    """What a club can expect from continental football: what it earned in the last twelve months, or, in a world that has
    not played yet, what its country's strongest clubs usually earn."""
    from . import finance
    ct, lg = w.tables["clubs"], w.tables["ledger"]
    earned = np.zeros(ct.n)
    if lg.n:
        sel = (lg.col("cat") == finance.C["international competitions"]) & (lg.col("day") > w.calendar.today - 365)
        if sel.any():
            row_of = {int(i): r for r, i in enumerate(ct.ids().tolist())}
            np.add.at(earned, np.array([row_of[int(c)] for c in lg.col("club_id")[sel]], dtype=np.int64), lg.col("amount")[sel])
    if earned.any() or w.day_counter > 400:
        return earned[rows]
    confed = dict(zip(w.tables["confeds"].ids().tolist(), w.tables["confeds"].str_cols["code"]))
    at = w.tables["assocs"]
    amounts = config()["continental"]
    pools = tv_deals(w)
    out = np.zeros(len(rows))
    assoc = ct.cols["assoc_id"][rows]
    for aid in np.unique(assoc[tiers == 1]).tolist():
        if not at.has(int(aid)):
            continue
        levels = amounts.get(confed.get(int(at.cols["confed_id"][at.row(int(aid))]), ""))
        if not levels:
            continue
        sel = np.nonzero((assoc == aid) & (tiers == 1))[0]
        order = sel[np.argsort(-ct.cols["reputation"][rows[sel]], kind="stable")]
        pool = float(pools.get(f"{aid}:1", {}).get("pool", 0))
        places = 4 if pool >= BIG_DEAL else 2 if pool >= 1e8 else 1
        # outside the strong leagues the champion usually goes out in qualifying and sees a small part of the money
        reach = 1.0 if pool >= BIG_DEAL else float(np.clip(pool / 3e8, 0.04, 0.6))
        out[order[:places]] = levels[0][0] * 1.8 * reach
        if len(levels) > 1:
            out[order[places:places + 2]] = levels[1][0] * 1.4 * reach
    return out


def _parts(w, rows: np.ndarray) -> dict:
    """Everything the forecast is made of, per club (without the following abroad)."""
    from . import finance
    ct, e = w.tables["clubs"], w.tables["economy"]
    tiers = _tiers(w)[rows]
    quality = squad_quality(w, rows)
    where = finance.country_of(w)
    idx = np.array([where.get(int(a), -1) for a in ct.cols["assoc_id"][rows]], dtype=np.int64)
    key = np.where(idx >= 0, idx, e.n)
    market = np.where(idx >= 0, e.cols["market"][np.maximum(idx, 0)], 0.0)
    weight = (ct.cols["reputation"][rows].astype(float).clip(1, 100) / 100.0) ** 3 * finance._TIER[tiers]
    total = np.bincount(key, weights=weight, minlength=e.n + 1)
    share = weight / np.maximum(total[key], 1e-12)
    count = np.bincount(key, minlength=e.n + 1)
    cap = np.minimum(1.0, count[key] / 8.0)
    flat = np.bincount(key, weights=share ** 0.6, minlength=e.n + 1)[key]
    local_tv = market * finance.TV * (0.5 * share + 0.5 * np.where(tiers > 0, share ** 0.6, share) / np.maximum(flat, 1e-12)) * cap
    tv = _tv_income(w, rows, tiers, quality, local_tv)
    rich = {int(k.split(":")[0]) for k, d in tv_deals(w).items() if k.endswith(":1") and d["pool"] >= BIG_DEAL}
    part = np.where(np.isin(ct.cols["assoc_id"][rows], list(rich)), HOME_SHARE_BIG, HOME_SHARE)
    home = market * (finance.SPONSOR + finance.MERCH) * share * cap * part
    gdp = finance.price_level(w, rows)
    appeal = np.where(idx >= 0, e.cols["appeal"][np.maximum(idx, 0)], 0.5)
    level = np.array([0.35, 1.0, 0.65, 0.45, 0.35, 0.3, 0.25, 0.25])[tiers]
    price = np.clip((2.0 + gdp / 5200.0) * np.sqrt(np.clip(appeal, 0.25, 4.0)) * (1.0 + 1.7 * np.clip(quality, 0, 1.3)) * level, 1.0, 110.0)
    premium = 0.06 + 0.45 * np.clip(quality, 0, 1.0) ** 2                # hospitality on top of ordinary tickets
    interest = np.where(idx >= 0, e.cols["interest"][np.maximum(idx, 0)], 0.6)
    fill = np.clip(0.18 + 0.35 * interest + 0.4 * np.clip(quality, 0, 1.0) ** 0.5, 0.05, 0.96)
    gate = ct.cols["capacity"][rows] * fill * price * np.where(tiers > 0, HOME_GAMES, 0)
    prizes = market * finance.PRIZE * share * cap * PRIZE_SHARE
    return dict(tiers=tiers, quality=quality, tv=tv, home=home, price=price, premium=premium, gate=gate,
                continental=_continental_expected(w, rows, tiers), prizes=prizes)


def start_following(w: World, rows: np.ndarray) -> None:
    """The following abroad each club begins with: from its squad, and for clubs with a published revenue on file whatever
    that revenue leaves unexplained by broadcasting, the ground, the home market and continental money."""
    ct, at = w.tables["clubs"], w.tables["assocs"]
    p = _parts(w, rows)
    base = p["tv"] + p["gate"] * (1.0 + p["premium"]) + p["home"] + p["continental"] + p["prizes"]
    known = {}
    if w.meta.get("data_origin") in ("real", "hybrid"):
        code = {int(i): c for i, c in zip(at.ids().tolist(), at.str_cols["code"])}
        index = {(code.get(int(ct.cols["assoc_id"][r])), ct.str_cols["name"][r].casefold()): k for k, r in enumerate(rows.tolist())}
        for rec in reports():
            for name in rec["names"]:
                k = index.get((rec["assoc"], name.casefold()))
                if k is not None:
                    known[k] = rec
                    break
    seen = audience(p["quality"])
    scale = FOLLOWING_BASE
    fitted = [(rec["revenue"] - base[k]) / seen[k] for k, rec in known.items() if seen[k] > 0.25]
    if len(fitted) >= 4:
        scale = float(np.clip(np.median(fitted), 0.5 * FOLLOWING_BASE, 1.6 * FOLLOWING_BASE))
    following = scale * seen * np.where(p["tiers"] == 1, 1.0, 0.45)
    for k, rec in known.items():
        following[k] = max(0.0, rec["revenue"] - base[k])
    ct.cols["following"][rows] = following
    w.meta["following_scale"] = scale
    w.meta["finance_reports"] = {str(int(ct.id[rows[k]])): {f: rec[f] for f in ("revenue", "period", "source", "status", "url")}
                                 for k, rec in known.items()}


def forecast(w: World) -> None:
    from . import finance
    ct, e = w.tables["clubs"], w.tables["economy"]
    rows = finance.business_clubs(w)
    if not len(rows) or not e.n:
        return
    p = _parts(w, rows)
    abroad = ct.cols["following"][rows].astype(float)
    ct.cols["tv"][rows] = p["tv"]
    ct.cols["sponsor"][rows] = _sponsors(w, rows, 0.55 * p["home"] + 0.55 * abroad)
    ct.cols["merch"][rows] = 0.45 * p["home"] + 0.45 * abroad
    ct.cols["ticket"][rows] = p["price"]
    ct.cols["hospitality"][rows] = p["premium"]
    ct.cols["revenue"][rows] = (ct.cols["tv"][rows] + ct.cols["sponsor"][rows] + ct.cols["merch"][rows]
                                + p["gate"] * (1.0 + p["premium"]) + p["continental"] + p["prizes"])


def _sponsors(w: World, rows: np.ndarray, worth: np.ndarray) -> np.ndarray:
    """Sponsorship is a contract, not a share: each category is signed for two to five years at what the club was worth
    then, so success and decline reach this income only when a deal is renewed. Returns the yearly total per club."""
    sp, ct = w.tables["sponsors"], w.tables["clubs"]
    rng = w.rng.get("sponsors")
    today = w.calendar.today
    ids = ct.ids()[rows]
    live = np.nonzero((sp.col("state") == 0) & (sp.col("end") > today))[0] if sp.n else np.zeros(0, dtype=np.int64)
    over = np.nonzero((sp.col("state") == 0) & (sp.col("end") <= today))[0] if sp.n else np.zeros(0, dtype=np.int64)
    sp.cols["state"][over] = 1
    have = set(zip(sp.col("club_id")[live].tolist(), sp.col("category")[live].tolist())) if len(live) else set()
    opening = sp.n == 0
    new_club, new_cat, new_value, new_end, new_bonus = [], [], [], [], []
    for k, cid in enumerate(ids.tolist()):
        if worth[k] < 1000:
            continue
        for cat, part in enumerate(SPONSOR_SPLIT):
            if (cid, cat) in have:
                continue
            value = worth[k] * part * float(np.exp(rng.normal(0.0, 0.06)))
            years = int(rng.integers(1 if opening else 2, 6))
            new_club.append(cid)
            new_cat.append(cat)
            new_value.append(int(value))
            new_end.append(today + 365 * years)
            new_bonus.append(int(value * 0.12))
    if new_club:
        n = len(new_club)
        sp.append(w.ids.allocate_many(Kind.RECORD, n), club_id=np.array(new_club), category=np.array(new_cat),
                  value=np.array(new_value), start=np.full(n, today), end=np.array(new_end), bonus=np.array(new_bonus),
                  state=np.zeros(n, dtype=np.int8))
    total = np.zeros(ct.n)
    sel = np.nonzero(sp.col("state") == 0)[0]
    if len(sel):
        row_of = {int(i): r for r, i in enumerate(ct.ids().tolist())}
        np.add.at(total, np.array([row_of[int(c)] for c in sp.col("club_id")[sel]], dtype=np.int64), sp.col("value")[sel])
    return total[rows]


def sponsor_bonuses(w: World, rows: np.ndarray) -> None:
    """At a club's year end: sponsors pay their bonus after a season in the top quarter of the division."""
    from . import finance
    sp, ct = w.tables["sponsors"], w.tables["clubs"]
    good = rows[(ct.cols["last_pos"][rows] <= 25) & (ct.cols["comp_id"][rows] != 0)]
    if not sp.n or not len(good) or w.day_counter < 200:
        return
    sel = np.nonzero((sp.col("state") == 0) & np.isin(sp.col("club_id"), ct.ids()[good]))[0]
    total = np.zeros(ct.n)
    row_of = {int(i): r for r, i in enumerate(ct.ids().tolist())}
    for c, b in zip(sp.col("club_id")[sel].tolist(), sp.col("bonus")[sel].tolist()):
        total[row_of[c]] += b
    finance.post(w, good, "sponsor bonuses", total[good])


# ---------------------------------------------------------------------------------------------------------- the following
def update_following(w: World, rows: np.ndarray) -> None:
    """Yearly: the audience abroad moves a step towards what the club's football now earns it: the squad people come to
    watch, the place it finished and the continental nights. It moves slowly both ways, so a name outlives a bad year."""
    ct = w.tables["clubs"]
    if not len(rows):
        return
    rng = w.rng.get("economy")
    quality = squad_quality(w, rows)
    tiers = _tiers(w)[rows]
    place = ct.cols["last_pos"][rows].astype(float) / 100.0
    played = _continental_expected(w, rows, tiers)
    success = np.where(tiers == 1, 1.0 + 0.25 * (0.4 - place) + 0.3 * np.clip(played / 6e7, 0, 1), 0.7)
    scale = float(w.meta.get("following_scale", FOLLOWING_BASE))
    # people follow a name as well as a team: history keeps part of a crowd through a poor spell, and a new side has to
    # win its following year by year
    brand = ct.cols["brand"][rows].astype(float)
    drawn = 0.65 * audience(quality) + 0.35 * audience(brand ** 4) if (brand > 0).any() else audience(quality)
    target = scale * drawn * np.where(tiers == 1, 1.0, 0.45) * success
    old = ct.cols["following"][rows].astype(float)
    rate = np.where(target > old, 0.14, 0.07)                       # a following is won faster than it is lost
    ct.cols["following"][rows] = np.maximum(0.0, (old + rate * (target - old)) * np.exp(rng.normal(0.015, 0.025, len(rows))))


# ---------------------------------------------------------------------------------------------------------- budgets
LASTING_SHARE = 0.3          # of the continental money a club expects, what its wage budget counts on


def budgets(w: World, only: np.ndarray | None = None) -> None:
    """Wage and transfer budgets from what the club expects to earn, what it holds, what it owes, what players sales have
    brought and how much its owner is prepared to risk. A rich club with debts or a heavy wage bill gets little."""
    from . import distress, finance
    ct = w.tables["clubs"]
    rows = finance.business_clubs(w) if only is None else only
    if not len(rows):
        return
    revenue = ct.cols["revenue"][rows].astype(float)
    crisis = ct.cols["crisis"][rows]
    burden = distress.burden(w, rows)
    cut = np.array([1.0, 0.93, 0.8, 0.65])[crisis] * np.where(ct.cols["amateur"][rows] == 1, 0.3, 1.0)
    # wages are promised for years, continental money comes only in the years a club qualifies: most of it is not built on
    once = _continental_expected(w, rows, finance._club_tiers(w)[rows])
    steady = revenue - (1.0 - LASTING_SHARE) * np.minimum(once, revenue)
    wage = steady * owners.column(w, "wage", rows) * cut * (1.0 - 0.2 * np.clip(burden, 0, 1))
    cov = distress.covenant(w, rows)
    wage = np.where(cov, np.minimum(wage, distress.COVENANT_WAGE_CAP * revenue), wage)
    ct.cols["wage_budget"][rows] = wage
    service = (ct.cols["debt"][rows] * distress.rate(burden) + ct.cols["overdue"][rows])
    surplus = revenue * (1.0 - OTHER_COSTS) - np.maximum(wage * 0.95, _wage_bill(w)[rows]) - service
    spare = ct.cols["balance"][rows] - 0.07 * revenue
    sales = _recent_sales(w)[rows]
    nerve = owners.trait(w, "risk", rows) / 20.0
    credit = np.clip(0.3 * revenue - ct.cols["debt"][rows], 0, None) * 0.4 * nerve
    plan = (0.45 + 0.55 * owners.column(w, "spend", rows)) * (np.clip(surplus, 0, None) * (0.7 + 0.4 * nerve) + 0.8 * np.clip(spare, 0, None)
                                                            + 0.4 * sales + credit) + np.minimum(spare, 0) * 0.5
    limit = np.clip(ct.cols["balance"][rows], 0, None) + 0.35 * revenue + 0.5 * sales
    ct.cols["transfer_budget"][rows] = np.where((crisis >= 2) | cov, 0.0, np.clip(plan, 0, limit))


def _wage_bill(w) -> np.ndarray:
    co, ct = w.tables["contracts"], w.tables["clubs"]
    out = np.zeros(ct.n)
    if co.n:
        from . import contracts
        act = np.nonzero(co.col("state") == contracts.ACTIVE_C)[0]
        club = contracts.rows_of_clubs(w, co.col("club_id")[act])
        np.add.at(out, club[club >= 0], co.col("wage")[act][club >= 0])
    return out


def _recent_sales(w) -> np.ndarray:
    """Net transfer money of the last twelve months, when it was in the club's favour."""
    from . import finance
    ct, lg = w.tables["clubs"], w.tables["ledger"]
    out = np.zeros(ct.n)
    if lg.n:
        cats = (finance.C["transfer income"], finance.C["transfer fees paid"])
        sel = np.isin(lg.col("cat"), cats) & (lg.col("day") > w.calendar.today - 365)
        if sel.any():
            row_of = {int(i): r for r, i in enumerate(ct.ids().tolist())}
            np.add.at(out, np.array([row_of[int(c)] for c in lg.col("club_id")[sel]], dtype=np.int64), lg.col("amount")[sel])
    return np.clip(out, 0, None)


def continental_fee(w: World, club_row: int, confed_code: str, tier: int) -> float:
    """What one continental match brings a club: part of the starting fee and the money for the match itself."""
    levels = config()["continental"].get(confed_code)
    if not levels:
        return 0.0
    start, per_match = levels[min(max(tier, 1), len(levels)) - 1]
    full = start / 7.0 + per_match * 0.7
    # UEFA's summer rounds are qualifying: they pay a small fraction of the money of the league phase
    return full * (0.08 if confed_code == "UEFA" and w.calendar.date.month in (6, 7, 8) else 1.0)


def open_free_agents(w: World, rows: np.ndarray) -> int:
    """An invented world begins with some players between clubs, as a real market does: about one in three large squads has
    one, and no squad is left with fewer than twenty. Only INVENTED players are used. A world of real people starts with none, because the data lists squads and a name
    missing from them does not show that the person is without a club."""
    if w.meta.get("data_origin") == "real":
        return 0
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rng = w.rng.get("free_agents")
    sel = np.nonzero((pt.col("status") == 0) & (pt.col("role") == 0) & (pt.col("club_id") != 0) & (pt.col("origin") == 0)
                     & (pt.col("loan_from") == 0) & (pt.col("contract") == 0))[0]
    if not len(sel):
        return 0
    club = pt.cols["club_id"][sel]
    order = np.lexsort((-pt.cols["ability"][sel], club))
    sel, club = sel[order], club[order]
    first = np.searchsorted(club, club, "left")
    rank = np.arange(len(sel)) - first
    size = np.searchsorted(club, club, "right") - first
    age = (w.calendar.today - pt.cols["birth_day"][sel]) / 365.25
    spare = (size >= 20) & (rank >= 16) & (age >= 21) & (age <= 34)
    mine = set(ct.ids()[rows].tolist())
    out, room = [], {}
    for r, c, n, s in zip(sel.tolist(), club.tolist(), size.tolist(), spare.tolist()):
        if s and c in mine and rng.random() < 0.09 and room.setdefault(c, n - 20) > 0:
            room[c] -= 1
            out.append(r)
    pt.cols["club_id"][out] = 0
    pt.cols["released_day"][out] = w.calendar.today
    return len(out)


def fiscal_month(start_month: int) -> int:
    """Clubs close their year before the season: January for calendar-year leagues, July for the rest."""
    return 1 if 1 <= start_month <= 4 else 7
