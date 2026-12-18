"""The user's transfers and contracts. Every action goes through the same deals table, contracts and ledger the autonomous directors
use (market.py): the seller answers by the same rules, the player weighs money, role, prospects and country as any player does, other
clubs can win him first. Nothing here creates a buyer, money or a yes.

Deal states for the user (``deals.user``): 1 his bid is with the world, 2 an offer for his player waits for him, 3 a counter-offer
waits for him, 4 the player's terms wait for him (after the clubs agreed, or for a free agent)."""
from __future__ import annotations

import numpy as np

from . import contracts, director as D, finance, market, registration
from . import knowledge, negotiation as N
from .calendar import format_day
from .market import BID, DONE, FAILED, KIND_NAMES, LOAN, REASONS, TERMS, TRANSFER, FREE
from .market import U_BUY, U_COUNTER, U_NONE, U_OFFER, U_TERMS
from .state import ACTIVE, ROLE_PLAYER, World

ROLES = {1: "key player", 2: "important player", 3: "rotation", 4: "backup", 5: "prospect"}


def _club(w):
    cid = D.user_club_id(w)
    if not cid:
        raise D.DirectorError("you have no club")
    return cid, w.tables["clubs"].row(cid)


def _player_row(w, pid: int) -> int:
    pt = w.tables["persons"]
    if not pt.has(pid):
        raise D.DirectorError("no such player")
    r = pt.row(pid)
    if pt.cols["role"][r] != ROLE_PLAYER or pt.cols["status"][r] != ACTIVE:
        raise D.DirectorError("he is not an active player")
    return r


def _live(w, pid: int, side_col: str, cid: int) -> bool:
    deals = w.tables["deals"]
    if not deals.n:
        return False
    return bool(((deals.col("person_id") == pid) & (deals.col(side_col) == cid) & (deals.col("stage") <= TERMS)).any())


def _deal_row(w, deal_id: int) -> int:
    deals = w.tables["deals"]
    hit = np.nonzero(deals.ids() == deal_id)[0] if deals.n else []
    if not len(hit):
        raise D.DirectorError("no such negotiation")
    return int(hit[0])


def _mine(w, d: int, cid: int) -> bool:
    deals = w.tables["deals"]
    return int(deals.cols["buyer"][d]) == cid or int(deals.cols["seller"][d]) == cid


def _typical_wage(w, p: int, club_row: int) -> float:
    """What a club like yours pays a player the market sees like this one (public estimate)."""
    from .api import queries as Q
    pt = w.tables["persons"]
    perc = float(Q.perceived_rating(w, np.array([p]))[0]) * 10.0 + 5.0
    base = float(contracts.market_wage(w, np.array([perc]), np.array([club_row]))[0])
    c = int(pt.cols["contract"][p]) - 1
    paid = float(w.tables["contracts"].cols["wage"][c]) if c >= 0 else 0.0          # his current pay is public: few ask for less than they earn
    age = (w.calendar.today - int(pt.cols["birth_day"][p])) / 365.25
    return max(base, paid * (1.04 if age < 24 else 1.0))


def _public_value(w, p: int) -> float:
    """The same public value every screen and every club starts from (from the finer public estimate, not the rounded
    1-20 rating, which would move a price by up to half)."""
    return float(market.market_value(w, np.array([p]))[0])


# ------------------------------------------------------------------------------------------------------------------ buying
def availability(w: World, pid: int) -> dict:
    """Ask a club whether a player can be had. The answer gives a price band; it commits nobody."""
    cid, crow = _club(w)
    p = _player_row(w, pid)
    pt, ct = w.tables["persons"], w.tables["clubs"]
    seller = contracts.rows_of_clubs(w, pt.cols["club_id"][p:p + 1])[0]
    if seller >= 0 and int(ct.id[seller]) == cid:
        raise D.DirectorError("he is your player")
    value = _public_value(w, p)
    if seller < 0:
        return {"status": "free agent", "message": "He is without a club: talk to him directly.", "fee": 0, "wage_hint": int(_typical_wage(w, p, crow)),
                "value": int(value), "wage_room": _wage_room(w, cid, crow)}
    _, squads = _squads(w)
    asking = market.asking_price(w, p, seller, squads, value)
    c = contracts.current(w, p)
    left = (int(w.tables["contracts"].cols["end"][c]) - w.calendar.today) / 30.4 if c >= 0 else 0
    clause = int(w.tables["contracts"].cols["clause"][c]) if c >= 0 else 0
    rng = w.rng.get("market")
    noise = float(rng.uniform(0.92, 1.08))                       # clubs do not name an exact figure when asked
    owner_open = market.owners.of(w, seller)["plan"]["sell"]
    team = D.squad_rows(w, int(ct.id[seller]))
    seen = knowledge.perceived(w, int(ct.id[seller]), np.append(team, p))         # the seller's own judgement, never the truth
    better = int((seen[:-1] > seen[-1]).sum())
    if better < 3 and owner_open < 0.35:
        status, msg = "not for sale", "The club regards him as untouchable."
    elif asking > 4 * max(float(ct.cols["transfer_budget"][crow]), 1.0) and not clause:
        status, msg = "open to offers", "They would listen, but only to a very large offer."
    else:
        status, msg = "open to offers", "They will consider a serious offer."
    out = {"status": status, "message": msg, "fee": int(asking * noise), "value": int(value), "months_left": int(left),
           "wage_hint": int(_typical_wage(w, p, crow)), "wage_room": _wage_room(w, cid, crow), "clause": clause or None}
    D.post(w, "negotiation", f"{pt.str_cols['name'][p]}: {status}", msg, {"type": "person", "id": pid}, key=f"avail{pid}{w.calendar.today}")
    return out


def _wage_room(w: World, cid: int, crow: int) -> int:
    """What the club can still add to its wage bill under the budget (the same rule the contract step enforces)."""
    ct, co = w.tables["clubs"], w.tables["contracts"]
    act = (co.col("state") == contracts.ACTIVE_C) & (co.col("club_id") == cid)
    bill = float(co.cols["wage"][np.nonzero(act)[0]].sum())
    return int(float(ct.cols["wage_budget"][crow]) * 1.05 - bill)


def _squads(w):
    from . import academy
    return academy._club_players(w)


def make_offer(w: World, pid: int, terms: dict) -> dict:
    """A bid for a player of another club: transfer or loan, with instalments, bonuses, sell-on share, a swap, buy option or
    obligation. The club answers in a few days. For a free agent use ``free_terms``."""
    cid, crow = _club(w)
    p = _player_row(w, pid)
    pt, ct, deals = w.tables["persons"], w.tables["clubs"], w.tables["deals"]
    seller = contracts.rows_of_clubs(w, pt.cols["club_id"][p:p + 1])[0]
    if seller < 0:
        raise D.DirectorError("he has no club: open talks with him instead")
    if int(ct.id[seller]) == cid:
        raise D.DirectorError("he is your player")
    kind = {"transfer": TRANSFER, "loan": LOAN}.get(str(terms.get("kind", "transfer")))
    if kind is None:
        raise D.DirectorError("kind must be transfer or loan")
    if _live(w, pid, "buyer", cid):
        raise D.DirectorError("you are already talking about this player")
    if N.has_future_contract(w, pid):
        raise D.DirectorError("he has already agreed to join another club")
    if pt.cols["loan_from"][p]:
        raise D.DirectorError("he is on loan: his parent club must be approached")
    if int(ct.cols["org_id"][seller]) or ct.cols["owner"][seller] == 0:
        raise D.DirectorError("that team does not sell players")
    fee = max(0, int(terms.get("fee", 0)))
    parts = int(np.clip(int(terms.get("installments", 1)), 1, 3))
    addon = max(0, int(terms.get("addon", 0)))
    sellon = int(np.clip(int(terms.get("sellon", 0)), 0, 30))
    budget = float(ct.cols["transfer_budget"][crow])
    if (fee / parts) > budget:
        raise D.DirectorError(f"the first payment ({fee // parts:,}) exceeds your transfer budget ({int(budget):,})")
    base = dict(person_id=pid, buyer=cid, seller=int(ct.id[seller]), day=w.calendar.today, value=int(_public_value(w, p)), stage=BID,
                kind=kind, user=U_BUY, role=int(np.clip(int(terms.get("role", 3)), 1, 5)), wage=0)
    rng = w.rng.get("market")
    value = _public_value(w, p)
    _, squads = _squads(w)
    asking = market.asking_price(w, p, seller, squads, value)
    if kind == LOAN:
        base.update(asking=int(value * 0.06), offer=fee, share=int(np.clip(int(terms.get("share", 100)), 0, 100)),
                    option=max(0, int(terms.get("option", 0))), obligation=int(bool(terms.get("obligation"))))
        if base["obligation"] and base["option"] > budget:
            raise D.DirectorError("an obligation to buy is a commitment: the fee must fit your transfer budget")
    else:
        c = contracts.current(w, p)
        clause = int(w.tables["contracts"].cols["clause"][c]) if c >= 0 else 0
        if terms.get("clause_used"):
            if not clause:
                raise D.DirectorError("his contract has no release clause")
            if clause / parts > budget:
                raise D.DirectorError("the release clause exceeds your transfer budget")
            base.update(stage=TERMS, asking=clause, offer=clause, clause_used=1, user=U_TERMS, exp=w.calendar.today + 10)
        else:
            base.update(asking=int(asking), offer=fee, installments=parts if parts > 1 else 0, addon=addon, sellon=sellon)
            swap = terms.get("swap")
            if swap:
                s = _player_row(w, int(swap))
                if int(pt.cols["club_id"][s]) != cid:
                    raise D.DirectorError("the player you offer in exchange is not yours")
                base.update(swap=int(swap))
    if not market.may_register(w, p, crow, squads):
        raise D.DirectorError("he could not be registered by your club under the rules in force")
    base["next_day"] = w.calendar.today + int(rng.integers(2, 6))
    row = _append(w, base)
    message = "Offer sent. The club will answer in a few days."
    if not D.window_state(w, cid):
        message = f"Offer sent. If it is agreed, he joins when your window opens on {format_day(D.window_opens(w, cid))}."
    return {"deal_id": int(deals.id[row]), "message": message}


def _append(w, base: dict) -> int:
    from .ids import Kind
    deals = w.tables["deals"]
    deals.append(w.ids.allocate_many(Kind.RECORD, 1), **base)
    return deals.n - 1


def free_terms(w: World, pid: int, terms: dict) -> dict:
    """Open talks with a player who has no club (or whose contract runs out within six months: a pre-contract)."""
    cid, crow = _club(w)
    p = _player_row(w, pid)
    pt, ct, deals = w.tables["persons"], w.tables["clubs"], w.tables["deals"]
    club = contracts.rows_of_clubs(w, pt.cols["club_id"][p:p + 1])[0]
    base = dict(person_id=pid, buyer=cid, day=w.calendar.today, value=int(_public_value(w, p)), user=U_TERMS, exp=w.calendar.today + 10,
                next_day=w.calendar.today + 1, wage=0, role=3)
    if _live(w, pid, "buyer", cid):
        raise D.DirectorError("you are already talking about this player")
    if N.has_future_contract(w, pid):
        raise D.DirectorError("he has already agreed to join another club")
    if club < 0:
        base.update(kind=FREE, stage=TERMS)
    else:
        c = contracts.current(w, p)
        left = int(w.tables["contracts"].cols["end"][c]) - w.calendar.today if c >= 0 else 0
        if not (0 < left < 183):
            raise D.DirectorError("his contract has more than six months left: approach his club")
        if int(ct.id[club]) == cid:
            raise D.DirectorError("he is your player")
        base.update(kind=market.PRE_CONTRACT, stage=TERMS, seller=int(ct.id[club]))
    _, squads = _squads(w)
    if not market.may_register(w, p, crow, squads):
        raise D.DirectorError("he could not be registered by your club under the rules in force")
    row = _append(w, base)
    return {"deal_id": int(deals.id[row]), "message": "He is willing to talk. Make him an offer."}


def respond_counter(w: World, deal_id: int, action: str, fee: int | None = None) -> dict:
    """The seller named a price (state 3): accept it, offer something else, or walk away."""
    cid, crow = _club(w)
    deals, ct = w.tables["deals"], w.tables["clubs"]
    d = _deal_row(w, deal_id)
    if int(deals.cols["user"][d]) != U_COUNTER or deals.cols["stage"][d] > TERMS or int(deals.cols["buyer"][d]) != cid:
        raise D.DirectorError("this negotiation does not wait for your answer")
    rng = w.rng.get("market")
    today = w.calendar.today
    if action == "reject":
        return withdraw(w, deal_id)
    if action == "accept":
        fee = int(deals.cols["asking"][d])
    elif action != "revise" or fee is None:
        raise D.DirectorError("action must be accept, revise or reject")
    parts = max(1, int(deals.cols["installments"][d]))
    if fee / parts > float(ct.cols["transfer_budget"][crow]):
        raise D.DirectorError("that exceeds your transfer budget")
    deals.cols["offer"][d] = int(fee)
    deals.cols["user"][d] = U_BUY
    deals.cols["next_day"][d] = today + int(rng.integers(1, 4))
    D.resolve(w, "negotiation", "deal", deal_id)
    return {"message": "Your answer is with the club."}


def player_terms(w: World, deal_id: int, terms: dict) -> dict:
    """The contract offered to the player (state 4): wage, length, status, signing and appearance bonuses, release clause, option."""
    cid, crow = _club(w)
    deals, ct = w.tables["deals"], w.tables["clubs"]
    d = _deal_row(w, deal_id)
    if int(deals.cols["user"][d]) != U_TERMS or deals.cols["stage"][d] != TERMS or int(deals.cols["buyer"][d]) != cid:
        raise D.DirectorError("this negotiation does not wait for your terms")
    pid = int(deals.cols["person_id"][d])
    p = _player_row(w, pid)
    wage = max(0, int(terms.get("wage", 0)))
    years = int(np.clip(int(terms.get("years", 3)), 1, 5))
    signing = max(0, int(terms.get("signing", 0)))
    bonus = max(0, int(terms.get("appearance_bonus", 0)))
    clause = max(0, int(terms.get("clause", 0)))
    role = int(np.clip(int(terms.get("role", 3)), 1, 5))
    if wage < 1000:
        raise D.DirectorError("name a wage")
    co = w.tables["contracts"]
    act = (co.col("state") == contracts.ACTIVE_C) & (co.col("club_id") == cid)
    bill = float(co.cols["wage"][np.nonzero(act)[0]].sum())
    budget = float(ct.cols["wage_budget"][crow])
    if bill + wage > budget * 1.05:
        raise D.DirectorError(f"this wage takes the wage bill to {int(bill + wage):,}, above your wage budget of {int(budget):,}. Ask the owner for room or release someone")
    if (signing > float(ct.cols["balance"][crow]) * 1.0 + float(ct.cols["revenue"][crow]) * 0.1):
        raise D.DirectorError("the club cannot afford that signing bonus")
    deals.cols["wage"][d], deals.cols["years"][d], deals.cols["signing"][d] = wage, years, signing
    deals.cols["bonus"][d], deals.cols["clause"][d], deals.cols["role"][d] = bonus, clause, role
    deals.cols["opt"][d] = 1 if terms.get("option") else 0
    promises = [str(x) for x in terms.get("promises", [])]
    if any(x not in N.PROMISES for x in promises):
        raise D.DirectorError("unknown promise")
    D.career(w).setdefault("deal_promises", {})[str(deal_id)] = promises
    deals.cols["user"][d] = U_BUY
    deals.cols["next_day"][d] = w.calendar.today + int(w.rng.get("market").integers(1, 4))
    deals.cols["wage_ask"][d] = 0
    D.resolve(w, "negotiation", "deal", deal_id)
    doubted = [x for x in promises if not N.credible(w, p, crow, x)]
    return {"message": "Your offer is with the player.", "doubted": doubted,
            "cost": N.deal_cost(int(deals.cols["offer"][d]), int(deals.cols["installments"][d]), int(deals.cols["addon"][d]),
                                int(deals.cols["sellon"][d]), wage, years, signing, bonus)}


def withdraw(w: World, deal_id: int) -> dict:
    cid, _ = _club(w)
    deals = w.tables["deals"]
    d = _deal_row(w, deal_id)
    if not _mine(w, d, cid) or deals.cols["stage"][d] > TERMS:
        raise D.DirectorError("nothing to withdraw")
    market._fail(w, d, "withdrawn")
    D.resolve(w, "negotiation", "deal", deal_id)
    D.resolve(w, "transfer_offer", "deal", deal_id)
    return {"message": "You walked away."}


# ------------------------------------------------------------------------------------------------------------------ selling
def respond_offer(w: World, deal_id: int, action: str, price: int | None = None) -> dict:
    """An offer for one of your players (state 2): accept, reject, or name your price."""
    cid, crow = _club(w)
    deals, ct = w.tables["deals"], w.tables["clubs"]
    d = _deal_row(w, deal_id)
    if int(deals.cols["user"][d]) != U_OFFER or deals.cols["stage"][d] != BID or int(deals.cols["seller"][d]) != cid:
        raise D.DirectorError("this offer does not wait for your answer")
    today = w.calendar.today
    rng = w.rng.get("market")
    if action == "counter" and price and 0 < int(price) < int(deals.cols["offer"][d]):
        # asking less than the buyer already offers can only be a slip of the hand (a price typed in millions, not euros)
        raise D.DirectorError("your price is below their offer; accept the offer instead, or name a higher price")
    D.resolve(w, "transfer_offer", "deal", deal_id)
    if action == "reject":
        if int(deals.cols["offer"][d]) >= 1.2 * float(deals.cols["value"][d]):
            D.career(w).setdefault("refused_moves", {})[str(int(deals.cols["person_id"][d]))] = w.calendar.today
        market._fail(w, d, "seller refused")
        return {"message": "Offer rejected."}
    if action == "accept":
        deals.cols["user"][d] = U_NONE
        deals.cols["stage"][d], deals.cols["next_day"][d] = TERMS, today + int(rng.integers(1, 4))
        return {"message": "Accepted. The player will now talk to the buying club."}
    if action == "counter":
        if not price or int(price) <= 0:
            raise D.DirectorError("name a price")
        deals.cols["asking"][d] = int(price)
        deals.cols["user"][d] = U_NONE
        deals.cols["next_day"][d] = today + int(rng.integers(1, 4))
        deals.cols["rounds"][d] += 1
        return {"message": "Your price has gone to the buying club."}
    raise D.DirectorError("action must be accept, reject or counter")


def list_player(w: World, pid: int, price: int = 0, loan: bool = False, off: bool = False) -> dict:
    """Put a player on the transfer list (price 0 = what the market asks) or the loan list; clubs that need him will notice."""
    cid, _ = _club(w)
    pt = w.tables["persons"]
    p = _player_row(w, pid)
    if int(pt.cols["club_id"][p]) != cid and int(pt.cols["loan_from"][p]) != cid:
        raise D.DirectorError("he is not your player")
    c = D.career(w)
    key = "loan_listed" if loan else "listed"
    if off:
        c.setdefault(key, {}).pop(str(pid), None)
    else:
        c.setdefault(key, {})[str(pid)] = max(0, int(price))
    return {"ok": True}


def shop_player(w: World, pid: int, club_id: int, price: int) -> dict:
    """Offer a player to a particular club. It answers from its own need, strategy and money: no answer is guaranteed."""
    cid, crow = _club(w)
    pt, ct, deals = w.tables["persons"], w.tables["clubs"], w.tables["deals"]
    p = _player_row(w, pid)
    if int(pt.cols["club_id"][p]) != cid:
        raise D.DirectorError("he is not your player")
    if not ct.has(club_id) or club_id == cid:
        raise D.DirectorError("no such club")
    brow = ct.row(club_id)
    if ct.cols["alive"][brow] != 1 or ct.cols["owner"][brow] == 0 or int(ct.cols["org_id"][brow]):
        raise D.DirectorError("that club cannot buy players")
    if _live(w, pid, "seller", cid):
        raise D.DirectorError("he is already being negotiated for")
    price = int(price)
    if price <= 0:
        raise D.DirectorError("name a price")
    _, squads = _squads(w)
    rows = squads.get(club_id, np.zeros(0, dtype=np.int64))
    rows = rows[(w.calendar.today - pt.cols["birth_day"][rows]) >= 19 * 365]
    needs = market.squad_needs(w, brow, rows)
    pos = int(pt.cols["position"][p])
    want = [n for n in needs if n[1] == pos]
    seen = float(knowledge.perceived(w, club_id, np.array([p]))[0])
    budget = float(ct.cols["transfer_budget"][brow])
    value = _public_value(w, p)
    if not want or seen < want[0][2] - 2:
        return {"interested": False, "message": f"{ct.str_cols['name'][brow]} do not need a player like him."}
    if budget < price * 0.7 or price > value * 2.2:
        return {"interested": False, "message": f"{ct.str_cols['name'][brow]} cannot or will not pay that."}
    if not market.may_register(w, p, brow, squads):
        return {"interested": False, "message": f"{ct.str_cols['name'][brow]} could not register him."}
    wage = float(contracts.demand(w, np.array([p]), np.array([brow]))[0])
    offer = min(budget, price * float(w.rng.get("market").uniform(0.8, 1.0)))
    row = _append(w, dict(person_id=pid, buyer=club_id, seller=cid, day=w.calendar.today, next_day=w.calendar.today + 2, wage=int(wage),
                          role=int(np.clip(round(2.5 - (seen - float(ct.cols["level_anchor"][brow])) / 10.0), 1, 4)), value=int(value),
                          stage=BID, kind=TRANSFER, asking=price, offer=int(offer), user=U_NONE))
    return {"interested": True, "deal_id": int(deals.id[row]), "message": f"{ct.str_cols['name'][brow]} will consider it."}


# ------------------------------------------------------------------------------------------------------------------ renewals
def renew(w: World, pid: int, terms: dict) -> dict:
    """Offer one of your players a new contract. He answers at once (the talks are short); a refusal closes the door for a month."""
    cid, crow = _club(w)
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    p = _player_row(w, pid)
    if int(pt.cols["club_id"][p]) != cid or pt.cols["loan_from"][p]:
        raise D.DirectorError("he is not your player")
    c = D.career(w)
    block = c.setdefault("renew_block", {})
    if block.get(str(pid), 0) > w.calendar.today:
        raise D.DirectorError("he will not talk again before " + format_day(block[str(pid)]))
    wage = max(0, int(terms.get("wage", 0)))
    years = int(np.clip(int(terms.get("years", 3)), 1, 5))
    signing = max(0, int(terms.get("signing", 0)))
    bonus = max(0, int(terms.get("appearance_bonus", 0)))
    clause = max(0, int(terms.get("clause", 0)))
    role = int(np.clip(int(terms.get("role", 3)), 1, 5))
    cur = contracts.current(w, p)
    old = float(co.cols["wage"][cur]) if cur >= 0 else 0.0
    act = (co.col("state") == contracts.ACTIVE_C) & (co.col("club_id") == cid)
    bill = float(co.cols["wage"][np.nonzero(act)[0]].sum()) - old
    if wage < 1000:
        raise D.DirectorError("name a wage")
    if bill + wage > float(ct.cols["wage_budget"][crow]) * 1.05:
        raise D.DirectorError("that takes the wage bill above your wage budget; ask the owner for room")
    ask = float(contracts.demand(w, np.array([p]), np.array([crow]))[0])
    package = wage + signing / years + 10.0 * bonus
    rng = w.rng.get("contracts")
    attraction = market._attraction(w, p, crow, role) * 0.5
    score = package / max(ask, 1.0) - 1.0 + attraction + float(rng.normal(0, 0.1))
    name = pt.str_cols["name"][p]
    if score < -0.08:
        block[str(pid)] = w.calendar.today + 30
        D.post(w, "contract", f"{name} turned down a new contract", f"He wanted about {int(ask * 1.03):,} a year.", {"type": "person", "id": pid})
        return {"accepted": False, "wanted": int(ask * 1.03), "message": f"{name} refused. He wanted about {int(ask * 1.03):,} a year."}
    if signing:
        finance.post(w, np.array([crow]), "signing bonuses and compensation", -float(signing), ref=pid)
    rows = contracts.sign(w, [p], [crow], float(wage), years, role, signing=float(signing), clause=clause,
                          option=1 if terms.get("option") else 0)
    co.cols["appearance_bonus"][rows] = bonus
    D.post(w, "contract", f"{name} signed a new contract", f"{years} years, {wage:,} a year.", {"type": "person", "id": pid})
    w.log_event("ContractRenewed", {"person_id": pid, "club_id": cid, "wage": int(wage)})
    return {"accepted": True, "message": f"{name} signed until {format_day(int(co.cols['end'][rows[0]]))}."}


def release(w: World, pid: int) -> dict:
    """Terminate a contract by mutual agreement: the club pays the remaining wages up to a year, the player becomes a free agent."""
    cid, crow = _club(w)
    pt, co = w.tables["persons"], w.tables["contracts"]
    p = _player_row(w, pid)
    if int(pt.cols["club_id"][p]) != cid or pt.cols["loan_from"][p]:
        raise D.DirectorError("he is not your player")
    c = contracts.current(w, p)
    if c < 0:
        raise D.DirectorError("he has no contract")
    left = max(int(co.cols["end"][c]) - w.calendar.today, 0) / 365.25
    cost = float(co.cols["wage"][c]) * min(left, 1.0)
    finance.post(w, np.array([crow]), "signing bonuses and compensation", -cost, ref=pid)
    contracts.end(w, np.array([c]), contracts.TERMINATED)
    from . import academy
    academy.release(w, np.array([p], dtype=np.int64))
    D.post(w, "contract", f"{pt.str_cols['name'][p]} released", f"Compensation paid: {int(cost):,}.", {"type": "person", "id": pid})
    return {"cost": int(cost), "message": f"Released. Compensation {int(cost):,}."}


# ------------------------------------------------------------------------------------------------------------------ views
STATE_TEXT = {U_BUY: "waiting for the other side", U_OFFER: "their offer waits for your answer", U_COUNTER: "the seller's price waits for your answer",
              U_TERMS: "the player's terms wait for you", U_NONE: "in progress"}


def negotiation(w: World, deal_id: int) -> dict:
    cid, crow = _club(w)
    deals, pt, ct = w.tables["deals"], w.tables["persons"], w.tables["clubs"]
    d = _deal_row(w, deal_id)
    if not _mine(w, d, cid):
        raise D.DirectorError("not your negotiation")
    pid = int(deals.cols["person_id"][d])
    p = pt.row(pid)
    from .api import queries as Q
    buying = int(deals.cols["buyer"][d]) == cid
    stage = int(deals.cols["stage"][d])
    user = int(deals.cols["user"][d])
    other = int(deals.cols["seller"][d] if buying else deals.cols["buyer"][d])
    out = {"id": deal_id, "player": {"id": pid, "name": pt.str_cols["name"][p], "age": int((w.calendar.today - pt.cols["birth_day"][p]) / 365.25),
                                      "position": Q.POSITIONS[int(pt.cols["position"][p])], "perceived": int(Q.perceived_rating(w, np.array([p]))[0]),
                                      "club": Q._club_name(w, int(pt.cols["club_id"][p])), "club_id": int(pt.cols["club_id"][p]) or None},
           "side": "buying" if buying else "selling", "kind": KIND_NAMES[int(deals.cols["kind"][d])], "other_club": Q._club_name(w, other) if other else None,
           "other_club_id": other or None, "closed": stage >= DONE, "done": stage == DONE, "reason": REASONS[int(deals.cols["reason"][d])] if stage == FAILED else "",
           "waiting": STATE_TEXT.get(user, "") if stage <= TERMS else "", "expires": format_day(int(deals.cols["exp"][d])) if deals.cols["exp"][d] and stage <= TERMS else None,
           "needs": ("answer_offer" if user == U_OFFER else "answer_counter" if user == U_COUNTER else "terms" if user == U_TERMS else None) if stage <= TERMS else None,
           "club_terms": {"offer": int(deals.cols["offer"][d]), "asking": int(deals.cols["asking"][d]) if user in (U_COUNTER, U_OFFER) or not buying else None,
                          "installments": max(1, int(deals.cols["installments"][d])), "addon": int(deals.cols["addon"][d]), "sellon": int(deals.cols["sellon"][d]),
                          "swap": int(deals.cols["swap"][d]) or None, "share": int(deals.cols["share"][d]), "option": int(deals.cols["option"][d]),
                          "obligation": bool(deals.cols["obligation"][d]), "clause_used": bool(deals.cols["clause_used"][d])},
           "player_terms": {"wage": int(deals.cols["wage"][d]), "years": int(deals.cols["years"][d]), "role": int(deals.cols["role"][d]),
                            "signing": int(deals.cols["signing"][d]), "appearance_bonus": int(deals.cols["bonus"][d]), "clause": int(deals.cols["clause"][d]),
                            "option": bool(deals.cols["opt"][d]), "wanted_wage": int(deals.cols["wage_ask"][d]) or None},
           "hints": {"value": int(_public_value(w, p)), "typical_wage": int(_typical_wage(w, p, crow))}, "roles": ROLES}
    buyer = int(deals.cols["buyer"][d])
    if stage <= TERMS and user in (U_NONE, U_BUY) and buyer and int(deals.cols["kind"][d]) not in (market.FREE, market.PRE_CONTRACT) \
            and not D.window_state(w, buyer):
        # talks that began while the buyer's window was shut wait for it (market._wait_for_window): say so, not "waiting for the other side"
        out["waiting"], out["window_opens"] = "waiting for the transfer window to open", format_day(D.window_opens(w, buyer))
    return out


def negotiations(w: World, closed: bool = False) -> list:
    if not D.user_club_id(w):
        return []                                                      # unemployed: no talks of his own
    cid, _ = _club(w)
    deals, pt = w.tables["deals"], w.tables["persons"]
    out = []
    if not deals.n:
        return out
    sel = (deals.col("buyer") == cid) | (deals.col("seller") == cid)
    sel &= (deals.col("user") > 0) | (deals.col("stage") <= TERMS) | closed
    sel &= (deals.col("stage") >= DONE) if closed else (deals.col("stage") <= TERMS)
    for d in np.nonzero(sel)[0][::-1][:60].tolist():
        pid = int(deals.cols["person_id"][d])
        stage = int(deals.cols["stage"][d])
        out.append({"id": int(deals.id[d]), "player_id": pid, "player": pt.str_cols["name"][pt.row(pid)] if pt.has(pid) else "",
                    "side": "buying" if int(deals.cols["buyer"][d]) == cid else "selling", "kind": KIND_NAMES[int(deals.cols["kind"][d])],
                    "fee": int(deals.cols["offer"][d]), "state": "done" if stage == DONE else REASONS[int(deals.cols["reason"][d])] if stage == FAILED else
                    STATE_TEXT.get(int(deals.cols["user"][d]), ""), "needs": int(deals.cols["user"][d]) in market.WAITING_FOR_USER and stage <= TERMS,
                    "date": format_day(int(deals.cols["day"][d]))})
    return out
