"""Public views of the football business: published accounts, contracts, transfers, owners, country economies and news.

Visibility: nobody in the browser is inside a club. Yearly accounts by category, cash and debt are treated as published
and rounded. Budgets and wages are NOT published: they appear only as estimates with a persistent error. Release clauses,
owners' wealth and character, scouting opinions and talks in progress never leave the engine."""
from __future__ import annotations

import numpy as np

from .. import archive, contracts, director, dna, finance, market, news, owners
from .. import knowledge
from ..calendar import day_to_date, format_day
from ..state import ACTIVE, ROLE_PLAYER

CRISIS = ("stable", "running a deficit", "financial difficulties", "in administration")
NOTE = "All money figures are SIMULATED estimates, not real accounts."
# money that is not the running of the club: players bought and sold, capital and loans
TRANSFERS = ("transfer income", "transfer fees paid")
FINANCING = ("owner investment", "loan", "loan repayment", "dividends", "unpaid obligations", "arrears paid", "liquidation settlement")
INVESTMENT = ("infrastructure",)
SPONSOR_NAMES = ("shirt sponsor", "kit supplier", "stadium partner", "other partners")


def _round(x: float) -> int:
    x = float(x)
    if abs(x) < 100:
        return int(round(x))
    step = 10 ** (int(np.floor(np.log10(abs(x)))) - 1)
    return int(round(x / step) * step)


def _estimate(w, x: float, key: int) -> int:
    """A rounded outside guess of a private figure; the same figure is always guessed the same way."""
    u = dna._uniform(w.seed ^ 0xE57, np.array([key], dtype=np.int64), 2)
    return _round(x * float(np.exp(0.18 * dna._normal(u[:, 0], u[:, 1])[0])))


def _club_row(w, cid: int) -> int:
    ct = w.tables["clubs"]
    if not ct.has(cid):
        raise KeyError("club")
    return ct.row(cid)


def _org(w, cid: int) -> int:
    ct = w.tables["clubs"]
    r = _club_row(w, cid)
    return int(ct.cols["org_id"][r]) or cid


def _season_of(days: np.ndarray) -> np.ndarray:
    """Financial year July-June, named by its first year."""
    return np.array([d.year if d.month >= 7 else d.year - 1 for d in (day_to_date(int(x)) for x in days)], dtype=np.int64)


def club_finance(w, cid: int) -> dict:
    cid = _org(w, cid)
    ct = w.tables["clubs"]
    r = ct.row(cid)
    if not ct.cols["owner"][r]:
        return {"available": False, "note": "No accounts yet: they open when the simulation advances."}
    lg = finance.ledger_of(w, cid)
    years = []
    if lg.n:
        uniq, inv = np.unique(lg.col("day"), return_inverse=True)
        season = _season_of(uniq)[inv]
        for y in sorted(set(season.tolist()), reverse=True):
            sel = season == y
            sums = np.bincount(lg.col("cat")[sel], weights=lg.col("amount")[sel], minlength=len(finance.CATEGORIES))
            sums[finance.C["opening balance"]] = 0
            income = [{"name": finance.CATEGORIES[i], "amount": _round(v)} for i, v in enumerate(sums) if v > 0]
            spend = [{"name": finance.CATEGORIES[i], "amount": _round(-v)} for i, v in enumerate(sums) if v < 0]
            part = lambda names: float(sum(sums[finance.C[n]] for n in names))  # noqa: E731
            outside = {finance.C[n] for n in TRANSFERS + FINANCING + INVESTMENT}
            running = np.array([v for i, v in enumerate(sums) if i not in outside])
            years.append({"operating_income": _round(running[running > 0].sum()), "operating_expenses": _round(-running[running < 0].sum()),
                          "operating_result": _round(running.sum()), "net_transfers": _round(part(TRANSFERS)),
                          "financing": _round(part(FINANCING)), "investment": _round(part(INVESTMENT)),
                          "season": int(y), "label": f"{y}/{(y + 1) % 100:02d}", "income": _round(sums[sums > 0].sum()),
                          "expenses": _round(-sums[sums < 0].sum()), "result": _round(sums.sum()),
                          "income_lines": sorted(income, key=lambda x: -x["amount"]),
                          "expense_lines": sorted(spend, key=lambda x: -x["amount"])})
    pj = w.tables["projects"]
    projects = [{"kind": finance.PROJECTS[int(pj.cols["kind"][i])], "start": format_day(int(pj.cols["start"][i])),
                 "due": format_day(int(pj.cols["end"][i])), "cost": _round(pj.cols["cost"][i]), "done": bool(pj.cols["done"][i])}
                for i in np.nonzero(pj.col("club_id") == cid)[0].tolist()]
    ow = w.tables["owners"]
    history = [{"since": format_day(int(ow.cols["since"][i])), "until": format_day(int(ow.cols["until"][i])) if ow.cols["until"][i] else None,
                "approach": owners.STRATEGIES[int(ow.cols["strategy"][i])]["name"]}
               for i in np.nonzero(ow.col("club_id") == cid)[0].tolist()]
    att = int(ct.cols["att_sum"][r] / ct.cols["att_n"][r]) if ct.cols["att_n"][r] else None
    return {"available": True, "note": NOTE, "club_id": cid, "cash": _round(ct.cols["balance"][r]), "debt": _round(ct.cols["debt"][r]),
            "status": CRISIS[int(ct.cols["crisis"][r])], "expected_income": _estimate(w, ct.cols["revenue"][r], cid),
            "wage_budget_estimate": _estimate(w, ct.cols["wage_budget"][r], cid + 1),
            "transfer_budget_estimate": _estimate(w, ct.cols["transfer_budget"][r], cid + 2),
            "stadium_capacity": int(ct.cols["capacity"][r]), "average_attendance": att, "ticket_price": round(float(ct.cols["ticket"][r]), 1),
            "facilities": {"training ground": int(ct.cols["facilities"][r]), "academy": int(ct.cols["youth_facilities"][r])},
            "projects": projects, "owners": history[::-1], "years": years, **_finance_detail(w, cid, r)}


def _finance_detail(w, cid: int, r: int) -> dict:
    """What the club page shows besides the yearly accounts. Its own director sees the exact figures; everybody else sees
    rounded outside estimates. Owners' wealth is never included."""
    ct = w.tables["clubs"]
    own = cid == director.user_club_id(w)
    show = (lambda x, key: _round(x)) if own else (lambda x, key: _estimate(w, x, key))
    ob = w.tables["obligations"]
    open_ = ob.col("paid") == 0 if ob.n else np.zeros(0, dtype=bool)
    owed = {"to_pay": _round(ob.col("amount")[open_ & (ob.col("payer") == cid)].sum()) if ob.n else 0,
            "to_receive": _round(ob.col("amount")[open_ & (ob.col("payee") == cid)].sum()) if ob.n else 0,
            "overdue": _round(ct.cols["overdue"][r])}
    sp = w.tables["sponsors"]
    deals = [{"kind": SPONSOR_NAMES[int(sp.cols["category"][i])], "yearly": show(int(sp.cols["value"][i]), int(sp.id[i]) & 0x7FFFFFFF),
              "until": format_day(int(sp.cols["end"][i]))}
             for i in (np.nonzero((sp.col("club_id") == cid) & (sp.col("state") == 0))[0].tolist() if sp.n else [])]
    co = w.tables["contracts"]
    bill = float(co.col("wage")[(co.col("state") == contracts.ACTIVE_C) & (co.col("club_id") == cid)].sum()) if co.n else 0.0
    parts = {"broadcasting": float(ct.cols["tv"][r]), "sponsorship": float(ct.cols["sponsor"][r]), "commercial and merchandising": float(ct.cols["merch"][r])}
    parts["match days and competitions"] = max(0.0, float(ct.cols["revenue"][r]) - sum(parts.values()))
    reported = w.meta.get("finance_reports", {}).get(str(cid))
    snap = (w.meta.get("transfermarkt_live") or {}).get("snapshot")
    at = w.tables["assocs"]
    code = at.str_cols["code"][at.row(int(ct.cols["assoc_id"][r]))]
    updated = (w.meta.get("season_update") or {}).get("updated", {}).get(code)
    real = w.meta.get("data_origin") in ("real", "hybrid")
    return {"own_club": own, "model": 2 if w.meta.get("economy_model") == 2 else 1,
            "forecast": [{"name": k, "amount": show(v, cid + 10 + i)} for i, (k, v) in enumerate(parts.items())],
            "wage_bill": show(bill, cid + 3),
            "budgets": {"wage": _round(ct.cols["wage_budget"][r]), "transfer": _round(ct.cols["transfer_budget"][r])} if own else None,
            "obligations": owed, "sponsors": deals,
            "stadium_name": w.meta.get("stadiums", {}).get(str(cid)),
            "reported": reported,
            "data": {"origin": w.meta.get("data_origin") or "synthetic",
                     "squads_as_of": snap["created"][:10] if isinstance(snap, dict) else None,
                     "division_season": updated["season"] if updated else None,
                     "division_note": ("participant list of the start season" if updated else
                                       "latest completed season in the data" if real else "invented world")}}


def _person_name(w, pid: int) -> str:
    pt = w.tables["persons"]
    return pt.str_cols["name"][pt.row(pid)]


def _name(w, club: int):
    from .queries import _club_name
    return _club_name(w, club) if club else None


def _contract_view(w, co, i: int) -> dict:
    wage = int(co.cols["wage"][i])
    state = ("current", "expired", "terminated", "replaced", "agreed, starts later")[int(co.cols["state"][i])]
    return {"club_id": int(co.cols["club_id"][i]), "club": _name(w, int(co.cols["club_id"][i])),
            "start": format_day(int(co.cols["start"][i])), "end": format_day(int(co.cols["end"][i])), "state": state,
            "type": {1: "youth", 2: "professional", 3: "staff"}.get(int(co.cols["kind"][i]), ""),
            "role": contracts.ROLES.get(int(co.cols["role"][i]), "-"),
            # a director knows what his own club pays; everybody else's wage is an outsider's estimate
            "wage_estimate": wage if int(co.cols["club_id"][i]) == director.user_club_id(w) else _estimate(w, wage, int(co.id[i])),
            "origin": "estimated at world start or on assignment" if co.cols["origin"][i] == 0 else "agreed in the simulation",
            "on_loan_at": _name(w, int(co.cols["loan_to"][i]))}


def _transfer_view(w, tr, i: int) -> dict:
    a, b, pid = int(tr.cols["from_club"][i]), int(tr.cols["to_club"][i]), int(tr.cols["person_id"][i])
    return {"id": int(tr.id[i]), "date": format_day(int(tr.cols["day"][i])), "person_id": pid, "person": _person_name(w, pid),
            "from_id": a or None, "from": _name(w, a), "to_id": b or None, "to": _name(w, b),
            "kind": market.KIND_NAMES[int(tr.cols["kind"][i])], "fee": int(tr.cols["fee"][i]) or None}


def person_business(w, pid: int) -> dict:
    pt, tr = w.tables["persons"], w.tables["transfers"]
    if not pt.has(pid):
        raise KeyError("person")
    p = pt.row(pid)
    co = contracts.history(w, pid)
    value = None
    if pt.cols["status"][p] == ACTIVE and pt.cols["role"][p] == ROLE_PLAYER and w.tables["contracts"].n:
        from .queries import perceived_rating                         # the same public opinion the squad and search lists price him by
        rows = np.array([p])
        seen = perceived_rating(w, rows).astype(float) * 10.0 + 5.0
        value = _round(market.market_value(w, rows, seen)[0])
    return {"market_value": value, "loan_from_id": int(pt.cols["loan_from"][p]) or None,
            "loan_from": _name(w, int(pt.cols["loan_from"][p])),
            "contracts": [_contract_view(w, co, i) for i in range(co.n)][::-1],
            "transfers": [_transfer_view(w, tr, i) for i in np.nonzero(tr.col("person_id") == pid)[0].tolist()][::-1]}


def club_contracts(w, cid: int) -> dict:
    _club_row(w, cid)
    co, pt = w.tables["contracts"], w.tables["persons"]
    act = np.nonzero((co.col("club_id") == _org(w, cid)) & np.isin(co.col("state"), (0, 4)))[0]
    rows = []
    for i in act.tolist():
        pid = int(co.cols["person_id"][i])
        d = _contract_view(w, co, i)
        d.update(person_id=pid, person=_person_name(w, pid), age=int((w.calendar.today - pt.cols["birth_day"][pt.row(pid)]) / 365.25))
        rows.append(d)
    return {"note": "Wages are outside estimates.", "rows": sorted(rows, key=lambda d: (d["end"], d["person"]))}


def club_transfers(w, cid: int) -> dict:
    org = _org(w, cid)
    tr = w.tables["transfers"]
    sel = np.nonzero((tr.col("from_club") == org) | (tr.col("to_club") == org))[0][::-1][:300]
    return {"rows": [_transfer_view(w, tr, i) for i in sel.tolist()]}


def _page(total: int, page: int, size: int) -> slice:
    size = max(1, min(size, 100))
    return slice((max(page, 1) - 1) * size, max(page, 1) * size)


def transfers(w, page: int = 1, size: int = 25, assoc: int = 0, kind: str = "", sort: str = "date") -> dict:
    tr, ct = w.tables["transfers"], w.tables["clubs"]
    mask = np.ones(tr.n, dtype=bool)
    if kind in market.KIND_NAMES:
        mask &= tr.col("kind") == market.KIND_NAMES.index(kind)
    if assoc:
        clubs = ct.ids()[ct.col("assoc_id") == assoc]
        mask &= np.isin(tr.col("from_club"), clubs) | np.isin(tr.col("to_club"), clubs)
    idx = np.nonzero(mask)[0][::-1]
    if sort == "fee":
        idx = idx[np.argsort(-tr.col("fee")[idx], kind="stable")]
    return {"total": int(len(idx)), "kinds": list(market.KIND_NAMES),
            "rows": [_transfer_view(w, tr, i) for i in idx[_page(len(idx), page, size)].tolist()]}


def _player_line(w, p: int) -> dict:
    from .queries import _player_rows
    return _player_rows(w, np.array([p]))[0]


def free_agents(w, page: int = 1, size: int = 25, position: str = "") -> dict:
    from .. import academy, labour
    from ..state import POSITIONS
    pt = w.tables["persons"]
    rows = np.nonzero(academy.free_agent_mask(w))[0]
    if position in POSITIONS[:4]:
        rows = rows[pt.cols["position"][rows] == POSITIONS.index(position)]
    if len(rows):
        rows = rows[np.argsort(-knowledge.public(w, rows)[0], kind="stable")]
    out = []
    for p in rows[_page(len(rows), page, size)].tolist():
        out.append(dict(_player_line(w, p), since=format_day(int(pt.cols["released_day"][p])),
                        path=labour.SCOPE_NAMES[int(pt.cols["scope"][p])]))
    return {"total": int(len(rows)), "rows": out}


def expiring(w, page: int = 1, size: int = 25, months: int = 6) -> dict:
    co, pt = w.tables["contracts"], w.tables["persons"]
    today = w.calendar.today
    sel = np.nonzero((co.col("state") == 0) & (co.col("kind") != contracts.STAFF) & (co.col("end") >= today)
                     & (co.col("end") <= today + 31 * max(1, min(months, 24))))[0]
    rows = np.array([pt.row(int(i)) for i in co.col("person_id")[sel]], dtype=np.int64)
    if len(rows):
        order = np.argsort(-knowledge.public(w, rows)[0], kind="stable")
        sel, rows = sel[order], rows[order]
    cut = _page(len(rows), page, size)
    return {"total": int(len(rows)), "rows": [dict(_player_line(w, p), ends=format_day(int(co.cols["end"][i])))
                                              for i, p in zip(sel[cut].tolist(), rows[cut].tolist())]}


def _by_country(w) -> dict:
    """Income, average player wage, transfer spending of the last twelve months and broadcasting money per association."""
    ct, co, tr = w.tables["clubs"], w.tables["contracts"], w.tables["transfers"]
    rows = finance.business_clubs(w)
    if not len(rows):
        return {}
    size = ct.n
    row_assoc = ct.col("assoc_id")
    wage_sum, wage_n, spend = np.zeros(size), np.zeros(size), np.zeros(size)
    if co.n:
        act = np.nonzero((co.col("state") == contracts.ACTIVE_C) & (co.col("kind") == contracts.PRO))[0]
        club = contracts.rows_of_clubs(w, co.col("club_id")[act])
        np.add.at(wage_sum, club[club >= 0], co.col("wage")[act][club >= 0])
        np.add.at(wage_n, club[club >= 0], 1)
    if tr.n:
        sel = np.nonzero((tr.col("day") > w.calendar.today - 365) & (tr.col("fee") > 0))[0]
        buyer = contracts.rows_of_clubs(w, tr.col("to_club")[sel])
        np.add.at(spend, buyer[buyer >= 0], tr.col("fee")[sel][buyer >= 0])
    out = {}
    for aid in np.unique(row_assoc[rows]).tolist():
        m = rows[row_assoc[rows] == aid]
        n = float(wage_n[m].sum())
        out[int(aid)] = {"club_income": _round(ct.cols["revenue"][m].sum()), "average_wage": _round(wage_sum[m].sum() / n) if n else 0,
                         "transfer_spend": _round(spend[m].sum()), "broadcasting": _round(ct.cols["tv"][m].sum())}
    return out


def countries(w) -> dict:
    e, at = w.tables["economy"], w.tables["assocs"]
    business = _by_country(w)
    rows = []
    for r in range(e.n):
        aid = int(e.cols["assoc_id"][r])
        rows.append({**business.get(aid, {"club_income": 0, "average_wage": 0, "transfer_spend": 0, "broadcasting": 0}), "id": aid, "name": at.str_cols["name"][at.row(aid)], "population_m": round(float(e.cols["population"][r]), 1),
                     "income_per_head": _round(e.cols["gdp"][r]), "interest": round(float(e.cols["interest"][r]), 2),
                     "league_reputation": round(float(e.cols["league_rep"][r]), 1), "football_market": _round(e.cols["market"][r])})
    return {"note": "SIMULATED estimates; population and income per head are rounded general-knowledge inputs.",
            "rows": sorted(rows, key=lambda x: (-x["club_income"], -x["football_market"]))}


def country(w, aid: int) -> dict:
    e, at, h, ct = w.tables["economy"], w.tables["assocs"], w.tables["econ_hist"], w.tables["clubs"]
    where = finance.country_of(w)
    if aid not in where:
        raise KeyError("economy")
    r = where[aid]
    fields = ("population", "gdp", "interest", "infrastructure", "investment", "appeal", "league_rep", "market")
    now = {k: round(float(e.cols[k][r]), 3) for k in fields}
    years = [dict({k: round(float(h.cols[k][i]), 3) for k in fields}, year=int(h.cols["year"][i]))
             for i in np.nonzero(h.col("assoc_id") == aid)[0].tolist()]
    clubs = finance.business_clubs(w)
    clubs = clubs[(ct.cols["assoc_id"][clubs] == aid) & (ct.cols["comp_id"][clubs] != 0)]
    co = w.tables["comps"]
    leagues = []
    for comp in sorted(set(ct.cols["comp_id"][clubs].tolist()), key=lambda c: int(co.cols["tier"][co.row(c)])):
        m = clubs[ct.cols["comp_id"][clubs] == comp]
        played = int(ct.cols["att_n"][m].sum())
        leagues.append({"id": int(comp), "name": co.str_cols["name"][co.row(comp)], "tier": int(co.cols["tier"][co.row(comp)]),
                        "broadcasting": _round(ct.cols["tv"][m].sum()), "sponsorship": _round(ct.cols["sponsor"][m].sum()),
                        "club_income": _round(ct.cols["revenue"][m].sum()),
                        "average_attendance": int(ct.cols["att_sum"][m].sum() / played) if played else None,
                        "reputation": round(float(ct.cols["reputation"][m].mean()), 1)})
    deals = w.meta.get("tv_deals", {})
    for league in leagues:
        d = deals.get(f"{aid}:{league['tier']}")
        league["tv_deal"] = {"yearly": _round(d["pool"]), "status": d["status"], "until": d["until"]} if d else None
    business = _by_country(w).get(aid, {})
    return {**business, "id": aid, "name": at.str_cols["name"][at.row(aid)], "now": now, "years": years, "leagues": leagues,
            "prize_pool": _round(e.cols["market"][r] * finance.PRIZE)}


def youth_competitions(w) -> dict:
    ct, at = w.tables["comps"], w.tables["assocs"]
    sel = np.nonzero(np.isin(ct.col("kind"), (8, 9)) | ((ct.col("kind") == 1) & (ct.col("tier") == 8)))[0]
    rows = [{"id": int(ct.id[i]), "name": ct.str_cols["name"][i],
             "country": at.str_cols["name"][at.row(int(ct.cols["assoc_id"][i]))]} for i in sel.tolist()]
    return {"note": "Youth and reserve formats are SYNTHETIC game rules.", "rows": sorted(rows, key=lambda x: (x["country"], x["name"]))}


def _money(n: int) -> str:
    n = _round(n)
    return f"€{n / 1e6:g}m" if abs(n) >= 1_000_000 else f"€{n / 1e3:g}k" if abs(n) >= 1000 else f"€{n}"


def _sentence(w, etype: str, person, club, other, comp, number: int, note: str) -> str:
    ct = w.tables["comps"]
    cname = ct.str_cols["name"][ct.row(comp)] if comp else ""
    if etype == "PlayerTransferred":
        if note == "loan":
            return f"{club} take {person} on loan from {other}"
        fee = f" for {_money(number)}" if number else ""
        return f"{person} joins {club} from {other}{fee}" if other else f"{club} sign free agent {person}"
    return {"ContractRenewed": f"{person} signs a new contract with {club}",
            "PreContractSigned": f"{person} agrees to join {club} when the contract at {other} ends",
            "FinancialCrisis": f"{club} are in financial difficulty",
            "FinancialRecovery": f"{club} improve their financial position",
            "DebtRestructured": f"{club} agree a debt restructuring, {_money(number)} written off",
            "ClubBankrupt": f"{club} cannot meet their obligations and enter insolvency proceedings",
            "ClubLiquidated": f"{club} are wound up and their players are released",
            "SuccessorFounded": f"{club} are founded to take the place of {other}",
            "ProfessionalStatusLost": f"{club} give up professional status to cut costs",
            "StaffSacked": f"{club} sack {'manager' if number == 1 else 'director of football'} {person}",
            "StaffAppointed": f"{club} appoint {person} as {'manager' if number == 1 else 'director of football'}",
            "StaffResigned": f"{person} resigns as {'manager' if number == 1 else 'director of football'} of {club}",
            "StaffMoved": f"{person} leaves {other} to become {'manager' if number == 1 else 'director of football'} of {club}",
            "InfrastructureStarted": f"{club} start work on the {note}",
            "InfrastructureCompleted": f"{club} complete work on the {note}",
            "OwnerChanged": f"{club} have a new owner",
            "InvestmentStarted": f"The owner of {club} commits money to {note} over {number} years",
            "InvestmentEnded": f"The investment programme at {club} ends after {_money(number)}: {note}",
            "PlayerRetired": f"{person} ends their playing career",
            "YouthIntake": f"{club} welcome {number} players to the academy",
            "SeasonEnded": f"{club} are champions of {cname}",
            "CupWon": f"{club} win the {cname}",
            "YouthSeasonEnded": f"{club} win the {cname}"}[etype]


def news_text(w, i: int) -> str:
    """The headline of one news row, the same words the news page uses."""
    nw = w.tables["news"]
    pid, cid, oid, comp = (int(nw.cols[k][i]) for k in ("person_id", "club_id", "other_id", "comp_id"))
    notes = w.meta.get("news_notes", [""])
    return _sentence(w, news.TYPES[int(nw.cols["etype"][i])], _person_name(w, pid) if pid else "", _name(w, cid) or "",
                     _name(w, oid) or "", comp, int(nw.cols["number"][i]), notes[int(nw.cols["note"][i])])


def news_feed(w, page: int = 1, size: int = 30, category: str = "", club: int = 0) -> dict:
    nw = w.tables["news"]
    mask = np.ones(nw.n, dtype=bool)
    if category:
        codes = [i for i in range(len(news.TYPES)) if news.category(i) == category]
        mask &= np.isin(nw.col("etype"), codes)
    if club:
        mask &= (nw.col("club_id") == club) | (nw.col("other_id") == club)
    idx = np.nonzero(mask)[0][::-1]
    notes = w.meta.get("news_notes", [""])
    rows = []
    for i in idx[_page(len(idx), page, size)].tolist():
        pid, cid, oid, comp = (int(nw.cols[k][i]) for k in ("person_id", "club_id", "other_id", "comp_id"))
        etype = news.TYPES[int(nw.cols["etype"][i])]
        text = _sentence(w, etype, _person_name(w, pid) if pid else "", _name(w, cid) or "", _name(w, oid) or "", comp,
                         int(nw.cols["number"][i]), notes[int(nw.cols["note"][i])])
        rows.append({"id": int(nw.id[i]), "date": format_day(int(nw.cols["day"][i])), "category": news.category(int(nw.cols["etype"][i])),
                     "text": text, "person_id": pid or None, "club_id": cid or None, "competition_id": comp or None})
    return {"total": int(len(idx)), "rows": rows, "categories": sorted({news.category(i) for i in range(len(news.TYPES))})}
