"""Football economy: countries, championships and clubs.

EVERY figure here is SYNTHETIC or ESTIMATED (population and GDP per head are rounded general-knowledge estimates, the rest
are game values); nothing is a real club account. Amounts are whole euros.

Money rules:
* ``clubs.balance`` changes only through ``post``, which writes a ledger line with a category. The opening cash is a line
  too, so balance == sum of the club's ledger at any time (``clubs.booked``).
* Outside money is bounded: broadcasting, sponsorship and merchandise of a country come out of its football market
  (population x GDP per head x interest x appeal); gate money comes from spectators; owners pay out of their own wealth;
  loans create a matching debt. Transfer money only moves between clubs.
* A negative balance is not bankruptcy: owner support, loans, cuts, administration and restructuring come first.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import archive, economy2, owners
from .ids import Kind
from .state import World

CATEGORIES = ("opening balance", "match tickets", "season tickets", "broadcasting", "sponsorship", "merchandising",
              "league prize money", "cup prize money", "international competitions", "transfer income", "owner investment",
              "loan", "player wages", "staff wages", "stadium upkeep", "training ground", "academy", "scouting",
              "matchday costs", "travel", "transfer fees paid", "debt interest", "loan repayment", "infrastructure",
              "signing bonuses and compensation", "performance bonuses", "dividends", "unpaid obligations", "arrears paid",
              "liquidation settlement", "hospitality", "sponsor bonuses", "administration")
C = {n: i for i, n in enumerate(CATEGORIES)}
MARKET_SHARE = 0.0009        # football's share of national income, before interest and appeal
TV, SPONSOR, MERCH, PRIZE, CUP_PRIZE, CONT = 0.40, 0.28, 0.14, 0.08, 0.03, 0.07
_TIER = np.array([0.04, 1.0, 0.32, 0.12, 0.05, 0.025, 0.015, 0.01])
LEDGER_YEARS = 2
PROJECTS = ("stadium", "training ground", "academy")


@lru_cache(maxsize=1)
def _inputs() -> dict:
    return json.loads((Path(__file__).with_name("data") / "nation_economy_v1.json").read_text(encoding="utf-8"))


def enabled(w: World) -> bool:
    return w.meta.get("economy") is not False and w.tables["assocs"].n > 0


def post(w: World, club_rows, category: str, amounts, ref=0) -> None:
    """The only way money moves in or out of a club. ``amounts`` > 0 = income."""
    if "preplay" in w.meta:
        return          # the elapsed part of a season at world start (preplay.py): the opening balances already reflect it
    ct, lg = w.tables["clubs"], w.tables["ledger"]
    rows = np.atleast_1d(np.asarray(club_rows, dtype=np.int64))
    amount = np.rint(np.broadcast_to(np.asarray(amounts, dtype=np.float64), rows.shape)).astype(np.int64)
    keep = amount != 0
    rows, amount = rows[keep], amount[keep]
    if not len(rows):
        return
    refs = np.broadcast_to(np.asarray(ref, dtype=np.int64), keep.shape)[keep]
    np.add.at(ct.cols["balance"], rows, amount)
    np.add.at(ct.cols["booked"], rows, amount)
    lg.append(w.ids.allocate_many(Kind.RECORD, len(rows)), club_id=ct.id[rows], day=np.full(len(rows), w.calendar.today),
              cat=np.full(len(rows), C[category]), amount=amount, ref=refs)


# ------------------------------------------------------------------------------------------------------------ countries
def _club_tiers(w) -> np.ndarray:
    ct, co = w.tables["clubs"], w.tables["comps"]
    tier_of = {int(i): int(t) for i, t in zip(co.ids().tolist(), co.col("tier").tolist())}
    return np.array([min(tier_of.get(int(c), 0), len(_TIER) - 1) if c else 0 for c in ct.col("comp_id").tolist()], dtype=np.int64)


def business_clubs(w) -> np.ndarray:
    """Rows of clubs that keep accounts: living first teams (reserve and youth teams are part of their organisation)."""
    ct = w.tables["clubs"]
    return np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0))[0]


def league_reputation(w, assoc_id: int) -> float:
    """Where a league starts: the standing of its leading clubs. Later it is earned (``reputation.league_targets``)."""
    ct = w.tables["clubs"]
    rows = business_clubs(w)
    rows = rows[ct.cols["assoc_id"][rows] == assoc_id]
    rows = rows[ct.cols["comp_id"][rows] != 0]
    if not len(rows):
        return 20.0
    return float(np.sort(ct.cols["reputation"][rows])[::-1][:8].mean())


def _market(e, r: int) -> float:
    appeal = float(np.clip(np.exp((e.cols["league_rep"][r] - 55.0) / 20.0), 0.25, 4.0))
    e.cols["appeal"][r] = appeal
    return float(e.cols["population"][r] * 1e6 * e.cols["gdp"][r] * MARKET_SHARE * e.cols["interest"][r] * appeal)


def _init_countries(w) -> None:
    at, e = w.tables["assocs"], w.tables["economy"]
    if e.n >= at.n:
        return
    data = _inputs()
    from .academy import _population
    rng = w.rng.get("economy")
    confed_code = dict(zip(w.tables["confeds"].ids().tolist(), w.tables["confeds"].str_cols["code"]))
    for a in range(e.n, at.n):
        code = at.str_cols["code"][a]
        gdp = data["gdp_thousand"].get(code) or data["gdp_default"].get(confed_code.get(int(at.cols["confed_id"][a]), ""), 6.0)
        e.append(w.ids.allocate_many(Kind.RECORD, 1), assoc_id=int(at.id[a]), population=_population().get(code, 8.0),
                 gdp=float(gdp) * 1000.0, interest=data["interest"].get(code, float(np.clip(rng.normal(0.65, 0.1), 0.4, 0.9))),
                 infrastructure=float(np.clip(0.3 + gdp / 60.0, 0.3, 1.3)), investment=float(np.clip(0.5 + gdp / 50.0, 0.5, 1.6)),
                 league_rep=league_reputation(w, int(at.id[a])))
        e.cols["market"][e.n - 1] = _market(e, e.n - 1)
    ensure_country_base(w)


def _countries_year(w) -> None:
    """A year in the life of the countries. Money is in constant prices (no inflation): income grows while it is catching
    up, slows when it is high and has good and bad spells; interest, facilities and coaching follow what really happens in
    the country's football and the money it has. SYNTHETIC model; no figure here is a statistic of a real country."""
    from . import labour, migration, reputation
    e, at = w.tables["economy"], w.tables["assocs"]
    rng = w.rng.get("economy")
    exports = w.meta.pop("exports", {})
    built = w.meta.pop("built", {})
    reputation.season(w)
    labour.record_census(w)
    migration.yearly(w)
    targets = reputation.league_targets(w)
    ensure_country_base(w)
    for r in range(e.n):
        aid = int(e.cols["assoc_id"][r])
        gdp = float(e.cols["gdp"][r])
        cycle = 0.6 * float(e.cols["cycle"][r]) + rng.normal(0, 0.012) - (0.045 if rng.random() < 0.05 else 0.0)
        e.cols["cycle"][r] = cycle
        growth = 0.008 + 0.02 * max(0.0, (40_000 - gdp) / 40_000) - 0.01 * max(0.0, (gdp - 70_000) / 70_000) + cycle
        e.cols["gdp"][r] = max(500.0, gdp * (1.0 + growth))
        e.cols["population"][r] *= 1.0 + rng.normal(0.004, 0.003)
        old = float(e.cols["league_rep"][r])
        target, strength, _abroad = targets.get(aid, (old, float(e.cols["strength"][r]), old))
        gain = reputation.LEAGUE_RATE * (target - old)
        e.cols["league_rep"][r] = old + gain
        e.cols["strength"][r] = strength
        export = min(float(exports.get(str(aid), 0.0)) / max(float(e.cols["market"][r]), 1e6), 1.0)
        interest = float(e.cols["interest"][r])
        # success draws people in; without it interest sinks back slowly towards what the country started with
        e.cols["interest"][r] = float(np.clip(interest + 0.006 * gain + 0.012 * export - 0.02 * (interest - float(e.cols["interest0"][r]))
                                              + rng.normal(0, 0.008), 0.1, 1.3))
        e.cols["investment"][r] = float(np.clip(0.95 * e.cols["investment"][r] + 0.05 * (0.5 + gdp / 50_000.0) + 0.08 * export
                                                + 0.002 * gain + 0.3 * cycle + rng.normal(0, 0.02), 0.3, 2.0))
        money = float(e.cols["investment"][r])
        # pitches and grounds wear out; public money and clubs' own building keep them up
        e.cols["infrastructure"][r] = float(np.clip(0.975 * e.cols["infrastructure"][r] + 0.025 * (0.2 + 0.8 * money * float(e.cols["interest"][r]) / 0.65)
                                                    + 0.004 * built.get(str(aid), 0), 0.15, 1.7))
        coach_target = 0.25 + 0.35 * money + 0.35 * float(e.cols["interest"][r]) + 0.15 * export
        e.cols["coaching"][r] = float(np.clip(e.cols["coaching"][r] + 0.06 * (coach_target - e.cols["coaching"][r]) + rng.normal(0, 0.012), 0.15, 1.7))
        e.cols["market"][r] = _market(e, r)
    h = w.tables["econ_hist"]
    h.append(w.ids.allocate_many(Kind.RECORD, e.n), year=np.full(e.n, w.calendar.date.year),
             **{k: e.col(k) for k in ("assoc_id", "population", "gdp", "interest", "infrastructure", "investment", "appeal",
                                      "league_rep", "market", "coaching", "cycle", "strength", "interest0", "infra0", "coaching0")})


def ensure_country_base(w) -> None:
    """Remember what each country started with: development is measured against it (also for older saves, from today)."""
    e = w.tables["economy"]
    new = np.nonzero(e.col("coaching0") == 0)[0]
    for r in new.tolist():
        interest, money = float(e.cols["interest"][r]), float(e.cols["investment"][r])
        e.cols["coaching"][r] = e.cols["coaching0"][r] = float(np.clip(0.25 + 0.35 * money + 0.35 * interest, 0.15, 1.7))
        e.cols["interest0"][r], e.cols["infra0"][r] = interest, float(e.cols["infrastructure"][r])


def country_of(w) -> dict:
    return {int(a): r for r, a in enumerate(w.tables["economy"].col("assoc_id").tolist())}


# ---------------------------------------------------------------------------------------------------------------- clubs
def price_level(w, club_rows: np.ndarray) -> np.ndarray:
    ct, e = w.tables["clubs"], w.tables["economy"]
    gdp = dict(zip(e.col("assoc_id").tolist(), e.col("gdp").tolist()))
    return np.array([gdp.get(int(a), 8000.0) for a in ct.cols["assoc_id"][club_rows]], dtype=np.float64)


def forecast(w) -> None:
    """Share every country's football market between its clubs and estimate each club's season income."""
    if economy2.active(w):
        return economy2.forecast(w)
    ct, e = w.tables["clubs"], w.tables["economy"]
    rows = business_clubs(w)
    if not len(rows) or not e.n:
        return
    tiers = _club_tiers(w)[rows]
    weight = (ct.cols["reputation"][rows].astype(float).clip(1, 100) / 100.0) ** 3 * _TIER[tiers]
    where = country_of(w)
    idx = np.array([where.get(int(a), -1) for a in ct.cols["assoc_id"][rows]], dtype=np.int64)
    market = np.where(idx >= 0, e.cols["market"][np.maximum(idx, 0)], 0.0)
    total = np.zeros(e.n + 1)
    np.add.at(total, np.where(idx >= 0, idx, e.n), weight)
    count = np.bincount(np.where(idx >= 0, idx, e.n), minlength=e.n + 1)
    key = np.where(idx >= 0, idx, e.n)
    share = weight / np.maximum(total[key], 1e-12)
    # broadcasting is shared more equally than commercial income; a tiny country's whole market is not one club's
    cap = np.minimum(1.0, count[key] / 8.0)
    ct.cols["tv"][rows] = market * TV * (0.5 * share + 0.5 * np.where(tiers > 0, share ** 0.6, share) /
                                         np.maximum(np.bincount(key, weights=share ** 0.6, minlength=e.n + 1)[key], 1e-12)) * cap
    ct.cols["sponsor"][rows] = market * SPONSOR * share * cap
    ct.cols["merch"][rows] = market * MERCH * share * cap
    price = np.clip(2.0 + price_level(w, rows) / 2200.0 * (ct.cols["reputation"][rows] / 70.0), 1.0, 90.0)
    ct.cols["ticket"][rows] = price
    gate = ct.cols["capacity"][rows] * 0.55 * price * np.where(tiers > 0, 19, 0)
    commercial = ct.cols["tv"][rows] + ct.cols["sponsor"][rows] + ct.cols["merch"][rows]
    ct.cols["revenue"][rows] = commercial * 1.12 + gate             # about an eighth more arrives as prize money


def budgets(w) -> None:
    """Wage and transfer budgets from the forecast, the owner's strategy and the state of the books."""
    if economy2.active(w):
        return economy2.budgets(w)
    ct = w.tables["clubs"]
    rows = business_clubs(w)
    if not len(rows):
        return
    revenue = ct.cols["revenue"][rows].astype(float)
    cut = np.array([1.0, 0.93, 0.8, 0.65])[ct.cols["crisis"][rows]] * np.where(ct.cols["amateur"][rows] == 1, 0.3, 1.0)
    ct.cols["wage_budget"][rows] = revenue * owners.column(w, "wage", rows) * cut
    spare = np.clip(ct.cols["balance"][rows] - 0.08 * revenue, 0, None)
    nerve = 0.7 + 0.6 * owners.trait(w, "risk", rows) / 20.0
    plan = (spare + 0.06 * revenue) * owners.column(w, "spend", rows) * nerve
    ct.cols["transfer_budget"][rows] = np.where(ct.cols["crisis"][rows] >= 2, 0.0, np.minimum(plan, np.clip(ct.cols["balance"][rows], 0, None) + 0.1 * revenue))


def ensure(w: World) -> None:
    """Opening state of countries, stadiums, owners and cash for clubs that have none."""
    if not enabled(w):
        return
    from . import academy
    academy.ensure_clubs(w)
    _init_countries(w)
    from . import reputation
    reputation.ensure(w)
    ct = w.tables["clubs"]
    new = business_clubs(w)
    new = new[ct.cols["owner"][new] == 0]
    if not len(new):
        return
    rng = w.rng.get("economy")
    rep = ct.cols["reputation"][new].astype(float)
    if not (ct.col("owner") > 0).any():
        w.meta.setdefault("economy_model", 2)                     # a new world; saved worlds already have owners
    guess = np.clip(np.rint(700 * np.exp(rep / 23.0) * np.exp(rng.normal(0, 0.3, len(new)))), 300, 95_000)
    known = ct.cols["capacity"][new] > 0                          # a stadium the data names (db/stadiums.py)
    ct.cols["capacity"][new] = np.where(known, ct.cols["capacity"][new], guess)
    ct.cols["balance"][new] = 0                                   # older worlds held a placeholder number here
    ct.cols["booked"][new] = 0
    if economy2.active(w):
        if not (ct.col("owner") > 0).any():
            w.meta["opening_free_agents"] = economy2.open_free_agents(w, business_clubs(w))
        economy2.start_following(w, business_clubs(w))
    forecast(w)
    revenue = ct.cols["revenue"][new].astype(float)
    owners.appoint(w, new, revenue, "world start")
    cash = 0.16 if economy2.active(w) else 0.12
    post(w, new, "opening balance", revenue * np.exp(rng.normal(np.log(cash), 0.5, len(new))))
    budgets(w)


def match_income(w: World, match_rows: np.ndarray) -> None:
    """Attendance and gate money of the senior matches just played; travel and international fees."""
    if not enabled(w) or not len(match_rows):
        return
    mt, ct, co = w.tables["matches"], w.tables["clubs"], w.tables["comps"]
    home, away, comp = mt.cols["home"][match_rows], mt.cols["away"][match_rows], mt.cols["comp_id"][match_rows]
    rng = w.rng.get("economy")
    noise = rng.normal(1.0, 0.08, len(match_rows))
    hosts, takings, att_rows, travel_rows, travel, cont_rows, cont = [], [], [], [], [], [], []
    e, where = w.tables["economy"], country_of(w)
    boxes = []
    second = economy2.active(w)
    confed = dict(zip(w.tables["confeds"].ids().tolist(), w.tables["confeds"].str_cols["code"])) if second else {}
    for k, (h, a, c) in enumerate(zip(home.tolist(), away.tolist(), comp.tolist())):
        if not (ct.has(h) and ct.has(a)):
            continue                                             # national teams: federations are not clubs
        hr, ar = ct.row(h), ct.row(a)
        if ct.cols["team_type"][hr] != 0 or not ct.cols["owner"][hr]:
            continue
        cr = co.row(c)
        kind = int(co.cols["kind"][cr])
        e_row = where.get(int(ct.cols["assoc_id"][hr]))
        interest = float(e.cols["interest"][e_row]) if e_row is not None else 0.6
        form = ct.cols["form"][hr] / 100.0
        pull = (int(ct.cols["reputation"][ar]) - int(ct.cols["reputation"][hr])) / 250.0
        level = 1.15 if kind == 2 else 0.8 if kind in (1, 4) else 1.0
        fill = float(np.clip((0.30 + 0.35 * interest + 0.25 * (form - 0.5) + pull) * level * noise[k], 0.03, 1.0))
        crowd = int(ct.cols["capacity"][hr] * fill)
        hosts.append(hr)
        takings.append(crowd * float(ct.cols["ticket"][hr]))
        boxes.append(crowd * float(ct.cols["ticket"][hr]) * float(ct.cols["hospitality"][hr]))
        att_rows.append((hr, crowd))
        if ct.cols["owner"][ar]:
            abroad = ct.cols["assoc_id"][ar] != ct.cols["assoc_id"][hr]
            travel_rows.append(ar)
            travel.append(float(ct.cols["revenue"][ar]) * (0.0022 if abroad else 0.0005))
        if kind == 2:                                            # participation money from the confederation's pool
            for r in (hr, ar):
                if ct.cols["owner"][r]:
                    er = where.get(int(ct.cols["assoc_id"][r]))
                    cont_rows.append(r)
                    if second:
                        code = confed.get(int(co.cols["confed_id"][cr]), "FIFA")
                        cont.append(economy2.continental_fee(w, r, code, int(co.cols["tier"][cr])))
                    else:
                        cont.append(float(e.cols["market"][er]) * CONT / 40.0 if er is not None else 0.0)
    if hosts:
        rows = np.array(hosts)
        post(w, rows, "match tickets", takings)
        if second:
            post(w, rows, "hospitality", boxes)
        post(w, rows, "matchday costs", -0.12 * (np.array(takings) + (np.array(boxes) if second else 0.0)))
        for r, crowd in att_rows:
            ct.cols["att_sum"][r] += crowd
            ct.cols["att_n"][r] += 1
    post(w, travel_rows, "travel", -np.array(travel))
    post(w, cont_rows, "international competitions", cont)
    from . import reputation
    reputation.on_matches(w, np.asarray(match_rows, dtype=np.int64))
    # recent form drives attendance
    for h, a, hg, ag in zip(home.tolist(), away.tolist(), mt.cols["hg"][match_rows].tolist(), mt.cols["ag"][match_rows].tolist()):
        if ct.has(h) and ct.has(a):
            for r, f, g in ((ct.row(h), hg, ag), (ct.row(a), ag, hg)):
                ct.cols["form"][r] = int(0.85 * ct.cols["form"][r] + 0.15 * (100 if f > g else 45 if f == g else 0))


def season_prizes(w: World, assoc_id: int, orders: dict) -> None:
    """League prize money at season close, from the country's market; better places get more."""
    if not enabled(w):
        return
    ct, co, e = w.tables["clubs"], w.tables["comps"], w.tables["economy"]
    r = country_of(w).get(assoc_id)
    if r is None:
        return
    pool = float(e.cols["market"][r]) * PRIZE * (economy2.PRIZE_SHARE * 1.5 if economy2.active(w) else 1.0)
    share = {cid: _TIER[min(int(co.cols["tier"][co.row(cid)]), len(_TIER) - 1)] for cid in orders}
    total = sum(share.values()) or 1.0
    for cid, clubs in orders.items():
        rows = np.array([ct.row(c) for c in clubs if ct.has(c) and ct.cols["owner"][ct.row(c)]], dtype=np.int64)
        n = len(rows)
        if not n:
            continue
        weight = np.arange(n, 0, -1, dtype=float) + n * 0.5
        post(w, rows, "league prize money", pool * share[cid] / total * weight / weight.sum() * min(1.0, n / 8.0), ref=cid)
        ct.cols["last_pos"][rows] = np.rint(100.0 * np.arange(n) / max(n - 1, 1))
        if int(co.cols["tier"][co.row(cid)]) == 1:
            from . import reputation
            reputation.champion(w, int(rows[0]))
        rep = ct.cols["reputation"][rows].astype(float)
        # reputation follows results slowly: finishing above your standing raises it
        expected = np.argsort(np.argsort(-rep, kind="stable")).astype(float)
        move = np.clip((expected - np.arange(n)) / max(n - 1, 1) * 4.0, -2, 2)
        rng = w.rng.get("economy")
        ct.cols["reputation"][rows] = np.clip(np.floor(rep + move + rng.random(n)), 1, 100)


def cup_prize(w: World, assoc_id: int, winner: int, runner: int) -> None:
    if not enabled(w):
        return
    ct, e = w.tables["clubs"], w.tables["economy"]
    r = country_of(w).get(assoc_id)
    if r is None:
        return
    pool = float(e.cols["market"][r]) * CUP_PRIZE
    for club, share in ((winner, 0.6), (runner, 0.3)):
        if ct.has(club) and ct.cols["owner"][ct.row(club)]:
            post(w, ct.row(club), "cup prize money", pool * share)


# -------------------------------------------------------------------------------------------------------------- monthly
def _monthly(w: World) -> None:
    ct = w.tables["clubs"]
    rows = business_clubs(w)
    rows = rows[ct.cols["owner"][rows] > 0]
    if not len(rows):
        return
    revenue = ct.cols["revenue"][rows].astype(float)
    post(w, rows, "broadcasting", ct.cols["tv"][rows] / 12.0)
    post(w, rows, "sponsorship", ct.cols["sponsor"][rows] / 12.0)
    post(w, rows, "merchandising", ct.cols["merch"][rows] / 12.0)
    second = economy2.active(w)
    post(w, rows, "staff wages", -revenue * (economy2.STAFF if second else 0.10) / 12.0)
    post(w, rows, "stadium upkeep", -revenue * (economy2.UPKEEP if second else 0.04) / 12.0)
    if second:
        post(w, rows, "administration", -revenue * economy2.ADMIN / 12.0)
    post(w, rows, "training ground", -revenue * 0.004 * ct.cols["facilities"][rows] / 12.0)
    post(w, rows, "academy", -revenue * 0.003 * ct.cols["youth_facilities"][rows] / 12.0)
    post(w, rows, "scouting", -revenue * 0.0015 * ct.cols["scouting"][rows] / 12.0)
    from . import distress
    debt = ct.cols["debt"][rows].astype(float)
    post(w, rows, "debt interest", -debt * distress.rate(distress.burden(w, rows)) / 12.0)
    distress.monthly(w, rows)
    _projects_progress(w)


def _projects_progress(w: World) -> None:
    pj, ct = w.tables["projects"], w.tables["clubs"]
    if not pj.n:
        return
    today = w.calendar.today
    open_ = np.nonzero(pj.col("done") == 0)[0]
    for i in open_.tolist():
        r = ct.row(int(pj.cols["club_id"][i]))
        left = int(pj.cols["cost"][i] - pj.cols["paid"][i])
        pay = min(left, int(pj.cols["monthly"][i]))
        post(w, r, "infrastructure", -pay)
        pj.cols["paid"][i] += pay
        if today >= pj.cols["end"][i] and pj.cols["paid"][i] >= pj.cols["cost"][i]:
            pj.cols["done"][i] = 1
            kind = int(pj.cols["kind"][i])
            if kind == 0:
                ct.cols["capacity"][r] = int(ct.cols["capacity"][r] * 1.2) + 200
            else:
                col = "facilities" if kind == 1 else "youth_facilities"
                ct.cols[col][r] = min(20, ct.cols[col][r] + 2)
            built = w.meta.setdefault("built", {})
            key = str(int(ct.cols["assoc_id"][r]))
            built[key] = built.get(key, 0) + 1
            w.log_event("InfrastructureCompleted", {"club_id": int(ct.id[r]), "kind": PROJECTS[kind]})


def _start_projects(w: World, rows: np.ndarray) -> None:
    """Yearly: owners with money and the will to build start a project that takes one to three years."""
    ct, pj = w.tables["clubs"], w.tables["projects"]
    rng = w.rng.get("economy")
    busy = set(pj.col("club_id")[pj.col("done") == 0].tolist()) if pj.n else set()
    ground, youth = owners.column(w, "ground", rows), owners.column(w, "youth", rows)
    cash, revenue = ct.cols["balance"][rows].astype(float), ct.cols["revenue"][rows].astype(float)
    go = (ct.cols["crisis"][rows] == 0) & (cash > 0.12 * revenue) & (revenue > 0) & (rng.random(len(rows)) < 0.05 + 0.2 * np.maximum(ground, youth))
    for j in np.nonzero(go)[0].tolist():
        r = int(rows[j])
        if int(ct.id[r]) in busy:
            continue
        crowd = ct.cols["att_sum"][r] / max(int(ct.cols["att_n"][r]), 1)
        if youth[j] >= ground[j] and ct.cols["youth_facilities"][r] < 19:
            kind = 2
        elif crowd > 0.85 * ct.cols["capacity"][r]:
            kind = 0
        elif ct.cols["facilities"][r] < 19:
            kind = 1
        else:
            continue
        cost = int(revenue[j] * (0.35 if kind == 0 else 0.12))
        years = 3 if kind == 0 else int(rng.integers(1, 3))
        pj.append(w.ids.allocate_many(Kind.RECORD, 1), club_id=int(ct.id[r]), kind=kind, start=w.calendar.today,
                  end=w.calendar.today + 365 * years - 20, cost=cost, monthly=cost // (12 * years) + 1)
        w.log_event("InfrastructureStarted", {"club_id": int(ct.id[r]), "kind": PROJECTS[kind], "cost": cost, "years": years})


def _yearly(w: World) -> None:
    """1 July: the books of the year are closed, countries move, the next season is forecast."""
    ct = w.tables["clubs"]
    rows = business_clubs(w)
    rows = rows[ct.cols["owner"][rows] > 0]
    _countries_year(w)
    _club_year(w, rows)
    _compact_ledger(w)


def _world_year(w: World, month: int) -> None:
    """Second model, first of a month: countries, audiences and broadcasting deals move in July; each club closes its own
    year before its own season, in January for calendar-year leagues and in July for the others."""
    ct, at = w.tables["clubs"], w.tables["assocs"]
    rows = business_clubs(w)
    rows = rows[ct.cols["owner"][rows] > 0]
    if month == 7:
        _countries_year(w)
        economy2.update_following(w, rows)
        economy2.renegotiate_tv(w, rows)
    fiscal = {int(i): economy2.fiscal_month(int(m)) for i, m in zip(at.ids().tolist(), at.col("start_month").tolist())}
    mine = rows[np.array([fiscal.get(int(a), 7) == month for a in ct.cols["assoc_id"][rows]], dtype=bool)]
    if len(mine):
        economy2.sponsor_bonuses(w, mine)
        _club_year(w, mine)
    if month == 7:
        _compact_ledger(w)


def _club_year(w: World, rows: np.ndarray) -> None:
    """The yearly business of these clubs: owners judge, the next year is forecast, money moves between club and owner,
    building starts, season tickets are sold and budgets are set."""
    ct = w.tables["clubs"]
    expected = np.zeros(len(rows))
    # owners compare the league finish with the club's standing in its division
    for comp in np.unique(ct.cols["comp_id"][rows]).tolist():
        sel = np.nonzero(ct.cols["comp_id"][rows] == comp)[0]
        order = np.argsort(-ct.cols["reputation"][rows[sel]], kind="stable")
        expected[sel[order]] = np.arange(len(sel)) / max(len(sel) - 1, 1)
    owners.yearly(w, rows, expected, ct.cols["last_pos"][rows] / 100.0, ct.cols["revenue"][rows].astype(float))
    forecast(w)
    ct.cols["amateur"][rows[(ct.cols["amateur"][rows] == 1) & (ct.cols["crisis"][rows] <= 1)]] = 0      # solvent again: status regained
    # rich owners with ambition add money; cash far above need leaves the club as dividends
    rng = w.rng.get("owners")
    ow = w.tables["owners"]
    o = ct.cols["owner"][rows] - 1
    revenue = ct.cols["revenue"][rows].astype(float)
    paid, repay = owners.invest(w, rows)
    post(w, rows, "owner investment", paid)
    clear = np.floor(np.minimum(repay, np.maximum(ct.cols["debt"][rows].astype(float), 0.0)))      # recovery money goes to lenders
    ct.cols["debt"][rows] -= clear.astype(ct.cols["debt"].dtype)
    post(w, rows, "loan repayment", -clear)
    keep, out = (0.22, 0.7) if economy2.active(w) else (0.4, 0.6)
    excess = np.clip(ct.cols["balance"][rows] - keep * revenue, 0, None) * out
    excess[(ct.cols["debt"][rows] > 0) | (ct.cols["overdue"][rows] > 0)] = 0.0       # who owes money pays no dividend
    ow.cols["wealth"][o] += excess
    post(w, rows, "dividends", -excess)
    ow.cols["wealth"][o] *= np.exp(rng.normal(0.02, 0.1, len(rows)))
    _start_projects(w, rows)
    # season tickets are sold before the season, to the spectators the club can expect
    sold = ct.cols["capacity"][rows] * np.clip(0.05 + 0.2 * ct.cols["form"][rows] / 100.0, 0, 0.3)
    post(w, rows, "season tickets", sold * ct.cols["ticket"][rows] * 12 * (ct.cols["comp_id"][rows] != 0))
    if economy2.active(w):
        economy2.budgets(w, rows)
    else:
        budgets(w)
    ct.cols["att_sum"][rows] = 0
    ct.cols["att_n"][rows] = 0


def _compact_ledger(w: World) -> None:
    lg = w.tables["ledger"]
    cutoff = w.calendar.today - 365 * LEDGER_YEARS
    old = lg.col("day") < cutoff
    if old.any():
        days = lg.col("day")[old]
        archive.add(w, "ledger", int(days.min()), int(days.max()), {"id": lg.ids()[old], **{k: lg.col(k)[old] for k in lg.cols}})
        archive._drop(lg, old)


def ledger_of(w: World, club_id: int):
    """All ledger lines of one club, archived years included."""
    return archive.view(w, "ledger", where=lambda c: c["club_id"] == club_id)


def check(w: World) -> list:
    """Every balance is explained by the ledger and no debt is negative."""
    ct = w.tables["clubs"]
    out = []
    if not enabled(w) or not ct.n:
        return out
    rows = np.nonzero(ct.col("owner") > 0)[0]
    if np.any(ct.col("balance")[rows] != ct.col("booked")[rows]):
        out.append("finance: balance differs from the booked ledger total")
    if np.any(ct.col("debt") < 0):
        out.append("finance: negative debt")
    from . import distress
    out += distress.check(w)
    return out


def sys_finance(w: World) -> None:
    if not enabled(w):
        return
    ensure(w)
    d = w.calendar.date
    if d.day != 1 or w.calendar.today == w.calendar.start_day:
        return
    if economy2.active(w):
        _world_year(w, d.month)
    elif d.month == 7:
        _yearly(w)
    _monthly(w)
