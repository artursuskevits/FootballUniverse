"""Levels of detail: how closely a footballer is simulated, apart from how professional he is (v0.5).

ONE person, ONE id, one record for life. What changes with his situation is only how often the simulation looks at him:

- FULL: a player with a club, or a professional or semi-professional looking for one. Every daily system sees him.
- REGISTERED AMATEUR: an amateur without a club who still plays when asked. Still an ordinary active person (the monthly
  systems, the labour market of his country, trial days of the academies); no daily system works on him. This level is a view
  (``registered``), not a column: it follows from ``scope`` and ``club_id``.
- DORMANT: away from football for now. ``status`` = DORMANT: every system that works on active players leaves him alone (they
  filter on ACTIVE), so he costs nothing per day. His ability, attributes, history, citizenship and everything else stay
  exactly as they were; time away is applied once, when he comes back (``wake``). He is not retired: he can return by his own
  wish (``comeback_chance``), because a club that is short of players near him asks (``academy._recall``) or because his
  country is short of players. He retires, like anybody, by the age rule of the yearly retirement draw.

Moves between levels follow what happens to a person (a long time without a club, age, ambition, the football around him);
nothing here counts the population or aims at a number. The professional status (``scope``: professional / semi-professional
/ amateur) is a different thing and is not changed by a level.

SYNTHETIC: every probability below is a game rule, not a measurement of real careers."""
from __future__ import annotations

import numpy as np

from . import dna, labour
from .state import ACTIVE, DORMANT, ROLE_PLAYER, World

FULL, REGISTERED, AWAY = 0, 1, 2
LEVEL_NAMES = ("full", "registered amateur", "dormant")

MIN_AGE = 18.0                  # a boy waiting for a club stays in the youth trial pool; dormancy starts as an adult
MONTHS_BEFORE = 6.0             # an amateur is not written off in his first half year without a club
RETURN_AGE = 42.0               # nobody comes back from dormancy after this age
RUST_YOUNG, RUST_PRIME, RUST_OLD = 1.0, 2.0, 2.8   # ability points lost per year away (young / 24-30 / older, rising with age)


def registered(w: World) -> np.ndarray:
    """Rows of registered amateurs: active amateurs without a club."""
    pt = w.tables["persons"]
    return np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == 0)
                      & (pt.col("scope") == labour.AMATEUR))[0]


def dormant(w: World) -> np.ndarray:
    pt = w.tables["persons"]
    return np.nonzero((pt.col("status") == DORMANT) & (pt.col("role") == ROLE_PLAYER))[0]


def level_of(w: World, rows: np.ndarray) -> np.ndarray:
    """0 full, 1 registered amateur, 2 dormant, for each row (players)."""
    pt = w.tables["persons"]
    rows = np.asarray(rows, dtype=np.int64)
    free_amateur = (pt.cols["club_id"][rows] == 0) & (pt.cols["scope"][rows] == labour.AMATEUR)
    return np.where(pt.cols["status"][rows] == DORMANT, AWAY, np.where(free_amateur, REGISTERED, FULL))


def census(w: World) -> dict:
    """People by level: the numbers behind "fewer active players" must say how many went dormant instead."""
    pt = w.tables["persons"]
    player = pt.col("role") == ROLE_PLAYER
    act = (pt.col("status") == ACTIVE) & player
    free = act & (pt.col("club_id") == 0)
    reg = free & (pt.col("scope") == labour.AMATEUR)
    return {"full": int(act.sum() - reg.sum()), "registered_amateur": int(reg.sum()),
            "dormant": int(((pt.col("status") == DORMANT) & player).sum())}


def _shortage_by_country(w: World) -> dict:
    """Places short in the squads of the clubs that play (below 16 players), by association: what a country would take back."""
    from . import academy
    ct = w.tables["clubs"]
    _, squads = academy._club_players(w)
    playing = np.nonzero((ct.col("alive") == 1) & (ct.col("comp_id") != 0))[0]
    out: dict = {}
    for r in playing.tolist():
        n = len(squads.get(int(ct.id[r]), ()))
        if n < 16:
            a = int(ct.cols["assoc_id"][r])
            out[a] = out.get(a, 0) + 16 - n
    return out


def dormancy_chance(w: World, rows: np.ndarray, dom: dict, world_floor: float) -> np.ndarray:
    """Monthly chance that an amateur without a club stops looking for one: the longer without a club, the older, the less
    ambitious and the further below what clubs of his country look for, the likelier."""
    pt = w.tables["persons"]
    months = (w.calendar.today - pt.cols["released_day"][rows]) / 30.4
    age = (w.calendar.today - pt.cols["birth_day"][rows]) / 365.25
    ambition = dna.hidden_traits(w, pt.id[rows])[:, dna.HIDDEN.index("ambition")]
    gap = labour.prospects(w, rows, dom, world_floor)
    p = np.clip(0.006 * (months - MONTHS_BEFORE) / 6.0, 0.0, 0.04)
    p *= np.clip(0.6 + (age - 18.0) / 20.0, 0.5, 1.6) * np.clip(1.4 - ambition / 20.0, 0.5, 1.5) * np.clip(1.0 - gap / 40.0, 0.6, 2.0)
    return np.where((age >= MIN_AGE) & (months >= MONTHS_BEFORE), p, 0.0)


def comeback_chance(w: World, rows: np.ndarray, dom: dict, world_floor: float, shortage: dict) -> np.ndarray:
    """Monthly chance that a dormant person wants to play again: his own wish (ambition, age, how good he was against what
    the clubs of his country look for, how long he has been away) and the football around him (a country short of players
    makes it easy to find a team)."""
    pt = w.tables["persons"]
    today = w.calendar.today
    age = (today - pt.cols["birth_day"][rows]) / 365.25
    away = (today - pt.cols["dormant_since"][rows]) / 365.25
    ambition = dna.hidden_traits(w, pt.id[rows])[:, dna.HIDDEN.index("ambition")]
    gap = labour.prospects(w, rows, dom, world_floor)
    own = 0.004 * np.clip(ambition / 12.0, 0.3, 1.6) * np.where(gap > 0, 1.8, 1.0) * np.where(away > 5.0, 0.5, 1.0)
    pull = 1.0 + np.minimum(3.0, np.array([shortage.get(int(a), 0) for a in pt.cols["nation_assoc"][rows]]) / 15.0)
    return np.clip(own * pull * np.clip((RETURN_AGE - age) / 12.0, 0.0, 1.0), 0.0, 0.2)


def monthly(w: World) -> None:
    """Once a month: amateurs without a club who have given up looking become dormant; dormant people may come back."""
    pt = w.tables["persons"]
    rng = w.rng.get("levels")
    dom, world_floor = labour.floors(w)
    reg = registered(w)
    reg = reg[(pt.cols["released_day"][reg] > 0) & (pt.cols["contract"][reg] == 0) & (pt.cols["loan_from"][reg] == 0)]
    if len(reg):
        go = reg[rng.random(len(reg)) < dormancy_chance(w, reg, dom, world_floor)]
        if len(go):
            pt.cols["status"][go] = DORMANT
            pt.cols["dormant_since"][go] = w.calendar.today
            pt.cols["squad"][go] = 0
            labour.note(w, "went_dormant", len(go))
            w.log_event("PlayersWentDormant", {"person_ids": pt.id[go]})
            w.version += 1
    away = dormant(w)
    if len(away):
        back = away[rng.random(len(away)) < comeback_chance(w, away, dom, world_floor, _shortage_by_country(w))]
        if len(back):
            wake(w, back, "own")


def wake(w: World, rows: np.ndarray, why: str) -> None:
    """A dormant person plays again. Time away is applied now, once: ability lost by rust (more with age, little for the
    young), the physical side of the attributes with it, fitness back to a rested start, old injuries healed. The person is an
    amateur without a club again (a club that asked signs him next). Identity, history and contracts of the past stay as they
    were; the true ability is never shown."""
    from . import development
    pt = w.tables["persons"]
    rows = np.asarray(rows, dtype=np.int64)
    rows = rows[pt.cols["status"][rows] == DORMANT]
    if not len(rows):
        return
    today = w.calendar.today
    years = np.maximum((today - pt.cols["dormant_since"][rows]) / 365.25, 0.0)
    age = (today - pt.cols["birth_day"][rows]) / 365.25
    rate = np.where(age < 24, RUST_YOUNG, np.where(age < 30, RUST_PRIME, RUST_OLD + 0.12 * np.clip(age - 30, 0, None)))
    ability = pt.cols["ability"][rows].astype(float)
    loss = np.minimum(years * rate, 0.3 * ability)
    pt.cols["ability"][rows] = np.maximum(10, np.rint(ability - loss)).astype(pt.cols["ability"].dtype)
    shape = -(loss / 2.0)[:, None] * development._PHYS_SPEED[None, :]
    pt.cols["attr_d"][rows] = np.clip(pt.cols["attr_d"][rows] + np.rint(shape * 100), -900, 900)
    pt.cols["status"][rows] = ACTIVE
    pt.cols["dormant_since"][rows] = 0
    pt.cols["released_day"][rows] = today
    pt.cols["fatigue"][rows] = 0
    pt.cols["inj_until"][rows] = np.minimum(pt.cols["inj_until"][rows], today)
    pt.cols["inj_days"][rows] = pt.cols["inj_days"][rows] // 2
    pt.cols["exposure"][rows] = np.minimum(pt.cols["exposure"][rows], 25)
    pt.cols["momentum"][rows] = 0
    labour.note(w, f"woke_{why}", len(rows))
    w.log_event("PlayersReturnedToFootball", {"person_ids": pt.id[rows], "why": why, "years_away": [round(float(y), 2) for y in years[:50]]})
    w.version += 1
