"""Club owners and their strategies (SYNTHETIC: no source describes real owners). A strategy is a set of numbers that the
finance, contract and transfer code actually reads; it is never only a label."""
from __future__ import annotations

import numpy as np

from .ids import Kind

# wage: share of expected revenue for player wages; spend: share of free cash for transfers; age: preferred signing ages;
# local: weight of home-country players; resale: weight of young players with a future value; youth / ground: priority of
# academy and stadium/training projects; sell: how easily the club lets a player go (lower asking price)
STRATEGIES = (
    dict(name="Moneyball", wage=0.52, spend=0.55, age=(22, 28), local=0.0, resale=0.5, youth=0.2, ground=0.1, sell=0.7),
    dict(name="Academy development", wage=0.48, spend=0.30, age=(17, 24), local=0.3, resale=0.3, youth=1.0, ground=0.3, sell=0.5),
    dict(name="Buy and resell talent", wage=0.54, spend=0.75, age=(17, 23), local=0.0, resale=1.0, youth=0.4, ground=0.1, sell=0.9),
    dict(name="Local players first", wage=0.52, spend=0.40, age=(19, 30), local=1.0, resale=0.2, youth=0.6, ground=0.3, sell=0.4),
    dict(name="Win now", wage=0.68, spend=0.90, age=(24, 31), local=0.0, resale=0.0, youth=0.1, ground=0.2, sell=0.2),
    dict(name="Financial stability", wage=0.46, spend=0.30, age=(21, 30), local=0.2, resale=0.3, youth=0.3, ground=0.2, sell=0.6),
    dict(name="Recovery", wage=0.42, spend=0.15, age=(19, 32), local=0.2, resale=0.3, youth=0.2, ground=0.0, sell=1.0),
    dict(name="Long-term infrastructure", wage=0.48, spend=0.35, age=(20, 28), local=0.2, resale=0.3, youth=0.6, ground=1.0, sell=0.5),
)
RECOVERY = 6
_WEIGHTS = np.array([0.10, 0.13, 0.10, 0.14, 0.16, 0.22, 0.0, 0.15])


def appoint(w, club_rows: np.ndarray, revenue: np.ndarray, reason: str, strategy: int | None = None) -> None:
    """A new owner for each club: means follow the club's size and the country's investment climate."""
    if not len(club_rows):
        return
    ct, ow, at = w.tables["clubs"], w.tables["owners"], w.tables["assocs"]
    rng = w.rng.get("owners")
    n = len(club_rows)
    old = np.isin(ow.col("club_id"), ct.ids()[club_rows]) & (ow.col("until") == 0)
    ow.cols["until"][:ow.n][old] = w.calendar.today
    invest = np.ones(n)
    econ = w.tables["economy"]
    if econ.n:
        lookup = dict(zip(econ.col("assoc_id").tolist(), econ.col("investment").tolist()))
        invest = np.array([lookup.get(int(a), 1.0) for a in ct.cols["assoc_id"][club_rows]])
    wealth = np.maximum(revenue, 50_000.0) * np.exp(rng.normal(-0.7, 1.1, n)) * invest
    trait = lambda: np.clip(np.rint(rng.normal(10.5, 4.0, n)), 1, 20)
    chosen = rng.choice(len(STRATEGIES), n, p=_WEIGHTS) if strategy is None else np.full(n, strategy)
    ow.append(w.ids.allocate_many(Kind.RECORD, n), club_id=ct.ids()[club_rows], since=np.full(n, w.calendar.today),
              wealth=wealth, ambition=trait(), patience=trait(), risk=trait(), generosity=trait(), strategy=chosen)
    ct.cols["owner"][club_rows] = np.arange(ow.n - n, ow.n) + 1
    if reason != "world start":
        for r, s in zip(club_rows.tolist(), chosen.tolist()):
            w.log_event("OwnerChanged", {"club_id": int(ct.id[r]), "strategy": STRATEGIES[s]["name"], "reason": reason})


def of(w, club_row: int) -> dict:
    """The current owner of a club (defaults when the club has none, e.g. youth entry teams)."""
    ow = w.tables["owners"]
    i = int(w.tables["clubs"].cols["owner"][club_row]) - 1
    if i < 0:
        return dict(row=-1, strategy=5, ambition=10, patience=10, risk=10, generosity=10, wealth=0.0, **{"plan": STRATEGIES[5]})
    out = {k: ow.cols[k][i].item() for k in ("strategy", "ambition", "patience", "risk", "generosity", "wealth")}
    return dict(out, row=i, plan=STRATEGIES[out["strategy"]])


def column(w, key: str, club_rows: np.ndarray) -> np.ndarray:
    """A strategy parameter for many clubs at once."""
    ct, ow = w.tables["clubs"], w.tables["owners"]
    values = np.array([s[key] for s in STRATEGIES], dtype=float)
    i = ct.cols["owner"][club_rows] - 1
    strategy = np.where(i >= 0, ow.cols["strategy"][np.maximum(i, 0)], 5)
    return values[strategy]


def trait(w, key: str, club_rows: np.ndarray) -> np.ndarray:
    """A personal trait (1-20) of the owners of many clubs; 10 without an owner."""
    ct, ow = w.tables["clubs"], w.tables["owners"]
    i = ct.cols["owner"][club_rows] - 1
    return np.where(i >= 0, ow.cols[key][np.maximum(i, 0)], 10).astype(float)


def yearly(w, club_rows: np.ndarray, expected: np.ndarray, actual: np.ndarray, revenue: np.ndarray) -> None:
    """Once a year: disappointed or tired owners sell; a club in trouble switches to recovery and back."""
    ct, ow = w.tables["clubs"], w.tables["owners"]
    if not len(club_rows):
        return
    rng = w.rng.get("owners")
    i = ct.cols["owner"][club_rows] - 1
    have = i >= 0
    miss = have & (actual > expected + 0.25)
    ow.cols["misses"][i[miss]] += 1
    ow.cols["misses"][i[have & ~miss]] = 0
    tired = have & (ow.cols["misses"][np.maximum(i, 0)].astype(int) * 4 > ow.cols["patience"][np.maximum(i, 0)].astype(int) + 6)
    sells = have & (tired | (rng.random(len(club_rows)) < 0.025))
    appoint(w, club_rows[sells], revenue[sells], "sale")
    for r in club_rows[~sells].tolist():
        o = int(ct.cols["owner"][r]) - 1
        if o < 0:
            continue
        if ct.cols["crisis"][r] >= 2 and ow.cols["strategy"][o] != RECOVERY:
            ow.cols["strategy"][o] = RECOVERY
            w.log_event("StrategyChanged", {"club_id": int(ct.id[r]), "strategy": "Recovery"})
        elif ct.cols["crisis"][r] == 0 and ow.cols["strategy"][o] == RECOVERY:
            ow.cols["strategy"][o] = 5
            w.log_event("StrategyChanged", {"club_id": int(ct.id[r]), "strategy": "Financial stability"})
