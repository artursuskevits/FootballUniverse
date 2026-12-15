"""The career cycle: academies, youth intakes by national calendar, new generations of every association, careers ending,
squads kept at a workable size, moves between the teams of one organisation and the yearly attribute record.

Everything about a country or an academy is a GAME VALUE (labelled synthetic): no source describes them. Population is an
approximate input (``data/nation_population_v1.json``). No national ceiling exists: every association has a non-zero chance
of a world-class player each year.

A FREE AGENT is an ordinary active footballer without a club (``club_id`` 0, ``released_day`` = since when). He belongs to
the world's players and to no squad, may stay without a club for seasons, loses sharpness meanwhile (``development``) and
ends his career by the same retirement draw as everybody, made likelier by age and time out of work (``_retire``).

TEMPORARY, until a transfer market exists: surplus players are released and clubs with room sign free agents of their own
country (``sign_free_agents``); no fees, contracts or negotiations (the hooks are ``release`` and ``_sign``).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import archive, contracts, development, dna, finance, labour, orgs, owners
from .ids import Kind
from .state import ACTIVE, DORMANT, RETIRED, ROLE_FORMER_PLAYER, ROLE_PLAYER, World

YOUTH_OFFSET = 1.0             # mean potential of an average academy over the club's level (calibrated: no inflation)
STAR_RATE = 0.0006             # chance of an exceptional talent per intake player, before country and academy
MIN_SQUAD, MAX_TARGET = 18, 34
_POSITION_SHARE = np.array([0.10, 0.34, 0.36, 0.20])
_CLUB_COLS = ("facilities", "coaching", "youth_facilities", "youth_coaching", "scouting")


@lru_cache(maxsize=1)
def _population() -> dict:
    return json.loads((Path(__file__).with_name("data") / "nation_population_v1.json").read_text(encoding="utf-8"))["millions"]


def nation_traits(w, assoc_row: int) -> dict:
    """What a country brings to its young players: population (more of them, rarer talent found more often), football
    culture (fixed, drawn for the world) and the current state of its youth work (changes over decades)."""
    at = w.tables["assocs"]
    pop = _population().get(at.str_cols["code"][assoc_row], 8.0) if "code" in at.str_cols else 8.0
    u = dna._uniform(w.seed ^ 0xC0DE, at.id[assoc_row:assoc_row + 1], 2)
    culture = float(dna._normal(u[:, 0], u[:, 1])[0] * 2.0)
    return {"population": pop, "culture": culture, "shift": float(np.clip(2.2 * np.log10(pop / 8.0), -3.0, 4.5)) + culture + float(at.cols["youth_index"][assoc_row]) + float(at.cols["cohort"][assoc_row]),
            "star": float(np.clip(np.sqrt(pop / 8.0), 0.4, 3.0))}


def _club_players(w) -> tuple:
    """(rows of active club players sorted by club, {club id: slice})."""
    pt = w.tables["persons"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0))[0]
    rows = rows[np.argsort(pt.col("club_id")[rows], kind="stable")]
    club = pt.col("club_id")[rows]
    uniq, start = np.unique(club, return_index=True)
    return rows, {int(c): rows[s:e] for c, s, e in zip(uniq, start, np.append(start[1:], len(club)))}


def ensure_clubs(w: World) -> None:
    """Give clubs without academy data theirs: from reputation and the squad they start with."""
    ct, pt = w.tables["clubs"], w.tables["persons"]
    todo = np.nonzero(ct.col("facilities") == 0)[0]
    if not len(todo):
        return
    _, squads = _club_players(w)
    rng = w.rng.get("academy")
    rep = ct.cols["reputation"][todo].astype(float)
    for name in _CLUB_COLS:
        ct.cols[name][todo] = np.clip(np.rint(rep / 5.5 + 1 + rng.normal(0, 2.3, len(todo))), 1, 20)
    ct.cols["reach"][todo] = np.select([rep >= 75, rep >= 52], [2, 1], 0)
    for r in todo.tolist():
        rows = squads.get(int(ct.id[r]))
        if rows is not None and len(rows):
            best = np.sort(pt.cols["ability"][rows])[::-1][:16]
            ct.cols["level_anchor"][r] = best.mean()
            ct.cols["squad_target"][r] = int(np.clip(len(rows), MIN_SQUAD, MAX_TARGET))
        else:
            ct.cols["level_anchor"][r] = float(ct.cols["reputation"][r]) * 1.3 + 20
            ct.cols["squad_target"][r] = 24


def _names(rng, n: int) -> list:
    from .db.generator import _names as names
    return names(rng, n, ())


def youth_intake(w: World, club_row: int, assoc_row: int | None, n: int, ages: tuple = (15, 18), have=None, why: str = "intake") -> np.ndarray:
    """``n`` new players of the club's academy: level, potential, position and nationality; the rest of the person (build,
    character, style) follows from the new id in the DNA engine, so nobody is a copy of anybody."""
    if n <= 0:
        return np.zeros(0, dtype=np.int64)
    ct, pt, at = w.tables["clubs"], w.tables["persons"], w.tables["assocs"]
    labour.note(w, f"created_{why}", n)
    rng = w.rng.get("youth")
    today = w.calendar.today
    traits = nation_traits(w, assoc_row) if assoc_row is not None else {"shift": 0.0, "star": 1.0}
    quality = float(ct.cols["youth_facilities"][club_row] + ct.cols["youth_coaching"][club_row] + ct.cols["scouting"][club_row]) / 3.0         + 0.4 * float(ct.cols["st_youth"][club_row]) + 0.2 * float(ct.cols["st_scout"][club_row])
    anchor = float(ct.cols["level_anchor"][club_row])
    age = rng.integers(ages[0], ages[1], n)
    birth = today - (age * 365.25).astype(np.int64) - rng.integers(0, 365, n)
    potential = anchor + YOUTH_OFFSET + 1.1 * (quality - 10.0) + traits["shift"] + rng.normal(0, 13.0, n)
    star = rng.random(n) < STAR_RATE * traits["star"] * (0.4 + quality / 16.0)
    potential = np.where(star, np.maximum(potential + 20, rng.uniform(155, 198, n)), potential)
    potential = np.clip(np.rint(potential), 25, 199)
    ability = anchor - 40.0 + 0.45 * (potential - anchor) + (age - 15) * 7.0 + rng.normal(0, 6.0, n)
    ability = np.clip(np.rint(ability), 10, potential)
    # positions: what the club is short of is searched for a little more
    share = _POSITION_SHARE.copy()
    if have is not None and len(have):
        got = np.bincount(np.clip(pt.cols["position"][have], 0, 3), minlength=4) / len(have)
        share = np.clip(share + 0.5 * (share - got), 0.03, None)
        share /= share.sum()
    position = rng.choice(4, n, p=share)
    nation = np.full(n, int(ct.cols["assoc_id"][club_row]), dtype=np.int64)
    if ct.cols["reach"][club_row] == 2 and assoc_row is not None:
        near = at.ids()[at.col("confed_id") == at.cols["confed_id"][assoc_row]]
        abroad = rng.random(n) < 0.12
        nation[abroad] = rng.choice(near, int(abroad.sum()))
    ids = w.ids.allocate_many(Kind.PERSON, n)
    cid = int(ct.id[club_row])
    org = int(ct.cols["org_id"][club_row]) or cid                          # one academy per organisation
    pt.append(ids, birth_day=birth, ability=ability, potential=potential, club_id=cid, status=ACTIVE, created_day=today,
              retired_day=0, nation_assoc=nation, role=ROLE_PLAYER, position=position, academy=org, squad=(age < 18).astype(np.int8),
              name=_names(rng, n))
    w.log_event("YouthIntake", {"club_id": cid, "person_ids": ids})
    return ids


INTAKE_TIER = np.array([0.3, 1.0, 0.85, 0.65, 0.5, 0.4, 0.3, 0.25, 0.2])


def intake_scale(w: World, club_rows: np.ndarray) -> np.ndarray:
    """How big a club's yearly academy intake is relative to a top club's: the division it can afford to run an academy
    in, its owner's priority for youth and its money (SYNTHETIC rule; a small club does not keep a full academy)."""
    ct = w.tables["clubs"]
    tier = finance._club_tiers(w)[club_rows] if finance.enabled(w) else np.ones(len(club_rows), dtype=np.int64)
    base = INTAKE_TIER[np.clip(tier, 0, len(INTAKE_TIER) - 1)]
    youth = owners.column(w, "youth", club_rows) if finance.enabled(w) and w.tables["owners"].n else np.full(len(club_rows), 0.4)
    poor = np.where(ct.cols["crisis"][club_rows] >= 2, 0.5, 1.0)
    return base * (0.55 + 0.9 * youth) * poor


def _labour_pressure(w: World) -> float:
    """Academies take on fewer boys when many trained players cannot find a club (parents, agents and clubs all see the queue):
    1 up to about 5% of the players without a club, falling to a quarter. A feedback on supply, not a cap."""
    pt = w.tables["persons"]
    act = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
    n = int(act.sum())
    if not n:
        return 1.0
    share = float((act & (pt.col("club_id") == 0) & (pt.col("scope") < 2)).sum()) / n
    return float(np.clip(1.0 - 6.0 * (share - 0.05), 0.25, 1.0))


def queue_pressure(w: World) -> float:
    """How much the academies take on for their youth sides. Youth football has its own supply: what matters is the boys of
    youth age (under 20) who are waiting without a club, not the adult labour market (which has its own throttle,
    ``_labour_pressure``). With few boys waiting the academies recruit for their youth sides in full, with more the trials
    (``youth.recruit_trialists``) take them first and intake falls (from 15% of the boys without a club down to nothing at
    40%). A feedback on supply, not a cap and not a retirement."""
    pt = w.tables["persons"]
    age = (w.calendar.today - pt.col("birth_day")) / 365.25
    boys = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (age < 20.0)
    n = int(boys.sum())
    if not n:
        return 1.0
    share = float((boys & (pt.col("club_id") == 0)).sum()) / n
    return float(np.clip(1.0 - 4.0 * (share - 0.15), 0.0, 1.0))


def upkeep_intake(rng, pool: np.ndarray, capable: np.ndarray, queue: float, span: float = 4.5, target: int = 14) -> np.ndarray:
    """Boys a capable academy takes on, over its normal intake, to keep a youth side going: what is missing from the pool of
    ``target`` eligible players spread over the years a boy stays eligible, scaled by the queue. Zero for a small academy."""
    gap = np.clip(target - pool, 0, None) / span
    return np.where(capable, np.minimum(rng.poisson(gap * queue), 4), 0)


def free_agent_mask(w: World) -> np.ndarray:
    pt = w.tables["persons"]
    return ((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == 0) & (pt.col("released_day") > 0)
            & (pt.col("scope") < 2))


def _unemployment_hazard(w: World, rows: np.ndarray, age: np.ndarray) -> np.ndarray:
    """Extra yearly chance that a player without a club gives up. Grows with the time out and with age, shrinks with ambition
    and level. Young players rarely give up here; those without prospects move down or become amateurs (labour.py)."""
    pt = w.tables["persons"]
    # an amateur without a club has a life outside the game and nothing to give up: age alone decides when he stops
    free = (pt.cols["club_id"][rows] == 0) & (pt.cols["released_day"][rows] > 0) & (pt.cols["scope"][rows] < 2)
    years = np.where(free, (w.calendar.today - pt.cols["released_day"][rows]) / 365.25, 0.0)
    ambition = dna.hidden_traits(w, pt.id[rows])[:, dna.HIDDEN.index("ambition")]
    young = np.clip(0.07 * (years - 1.5), 0.0, 0.25)
    adult = np.clip(0.06 + 0.12 * years, 0.0, 0.6) + 0.035 * np.clip(age - 28, 0, None)
    share = np.clip((age - 21.0) / 6.0, 0.0, 1.0)                           # between 21 and 27 the two blend
    p = (1.0 - share) * young + share * adult
    p *= np.clip(1.5 - ambition / 22.0, 0.55, 1.45)
    p *= np.clip(1.0 - (pt.cols["ability"][rows] - 90.0) / 160.0, 0.5, 1.3)
    p *= 1.0 + np.minimum(pt.cols["inj_days"][rows], 900) / 1200.0
    return np.where(free & (years >= 0.5), np.clip(p, 0.0, 0.85), 0.0)


def sign_free_agents(w: World, club_rows: np.ndarray, emergency: bool = False) -> None:
    """The stand-in for a transfer market. A club first covers a shortage (goalkeepers, squad size) with whoever is best;
    with room left (``emergency`` False) it may add one free agent who is good enough for its squad."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    market = np.nonzero(free_agent_mask(w))[0]
    if not len(market) or not len(club_rows):
        return
    value = _keep_score(w, market)
    pools: dict = {}
    for i in np.argsort(-value, kind="stable").tolist():
        pools.setdefault(int(pt.cols["nation_assoc"][market[i]]), []).append((int(market[i]), float(value[i])))
    _, squads = _club_players(w)
    rng = w.rng.get("academy")
    for r in club_rows[np.argsort(-ct.cols["reputation"][club_rows], kind="stable")].tolist():
        pool = pools.get(int(ct.cols["assoc_id"][r]))
        if not pool:
            continue
        rows = squads.get(int(ct.id[r]), np.zeros(0, dtype=np.int64))
        target = int(ct.cols["squad_target"][r]) or 24
        keepers = int((pt.cols["position"][rows] == 0).sum())
        take = [p for p, _ in pool if pt.cols["position"][p] == 0][:max(0, 2 - keepers)]
        floor = max(MIN_SQUAD, target - 2)
        for p, _ in pool:
            if len(rows) + len(take) >= floor:
                break
            if p not in take:
                take.append(p)
        if not emergency and len(rows) + len(take) < target + 2 and len(rows) and rng.random() < 0.5:
            bar = np.sort(_keep_score(w, rows, int(ct.id[r])))[::-1][min(15, len(rows) - 1)]
            take += [p for p, v in pool if v >= bar - 4 and p not in take][:1]
        if take:
            _sign(w, r, np.array(take, dtype=np.int64))
            taken = set(take)
            pools[int(ct.cols["assoc_id"][r])] = [x for x in pool if x[0] not in taken]


def _retire(w: World, rows: np.ndarray, anchor_of: np.ndarray) -> np.ndarray:
    """Who stops playing this summer. No fixed age: age against a personal horizon moved by position, level relative to the
    club, football played, injuries and character, and for a free agent the time without a club."""
    pt = w.tables["persons"]
    if not len(rows):
        return rows
    rng = w.rng.get("retirement")
    age = (w.calendar.today - pt.cols["birth_day"][rows]) / 365.25
    _, resist, _ = development.personal(w, pt.id[rows])
    professional = dna.hidden_traits(w, pt.id[rows])[:, dna.HIDDEN.index("professionalism")]
    ability = pt.cols["ability"][rows].astype(float)
    horizon = (35.0 + 0.8 * resist + 2.5 * (pt.cols["position"][rows] == 0) + np.clip((ability - anchor_of) / 18.0, -2.0, 2.0)
               + (pt.cols["exposure"][rows] - 50.0) / 55.0 - np.minimum(pt.cols["inj_days"][rows], 900) / 420.0
               + (professional - 11.0) / 12.0)
    p = np.where(age >= 27, 1.0 / (1.0 + np.exp(-(age - horizon) / 1.15)), 0.0)
    p = np.where((age >= 23) & (pt.cols["inj_days"][rows] > 650), np.maximum(p, 0.06), p)
    p = 1.0 - (1.0 - p) * (1.0 - _unemployment_hazard(w, rows, age))
    gone = rows[rng.random(len(rows)) < p]
    _leave_game(w, gone, "age")
    return gone


def _leave_game(w: World, rows: np.ndarray, reason: str) -> None:
    """The playing career ends; identity and history stay."""
    pt = w.tables["persons"]
    for r in rows.tolist():
        pt.cols["status"][r] = RETIRED
        pt.cols["role"][r] = ROLE_FORMER_PLAYER
        pt.cols["club_id"][r] = 0
        pt.cols["retired_day"][r] = w.calendar.today
        w.log_event("PlayerRetired", {"person_id": int(pt.id[r]), "reason": reason})


def release(w: World, rows: np.ndarray, compensate: bool = True) -> None:
    pt = w.tables["persons"]
    if len(rows) and compensate:
        contracts.compensation(w, rows)                       # a contract still running is bought out
    pt.cols["loan_from"][rows] = 0
    pt.cols["club_id"][rows] = 0
    pt.cols["released_day"][rows] = w.calendar.today
    pt.cols["squad"][rows] = 0
    if len(rows):
        w.log_event("PlayersReleased", {"person_ids": pt.id[rows]})


def _sign(w: World, club_row: int, rows: np.ndarray) -> None:
    pt, ct = w.tables["persons"], w.tables["clubs"]
    if len(rows) and (pt.cols["status"][rows] == DORMANT).any():
        from . import levels
        levels.wake(w, rows[pt.cols["status"][rows] == DORMANT], "club")        # a club asked: the time away counts first
    pt.cols["club_id"][rows] = ct.id[club_row]
    pt.cols["released_day"][rows] = 0
    if len(rows):
        w.log_event("FreeAgentsSigned", {"club_id": int(ct.id[club_row]), "person_ids": pt.id[rows]})


def _keep_score(w: World, rows: np.ndarray, club_id: int = 0) -> np.ndarray:
    """How the club's staff value a player: the level they believe and, for the young, what they think he may become. It is
    the one knowledge model of the game (``knowledge``) the transfer market and the user's reports use: a club sees its own
    players through its training view and everybody else through the public numbers and what it has scouted. Until v0.5 this
    read the true ability and potential and added noise. With no club (``club_id`` 0: the whole free market) the public
    estimate and the age curve stand in for what a scout would say."""
    from . import knowledge
    rows = np.asarray(rows, dtype=np.int64)
    age = (w.calendar.today - w.tables["persons"].cols["birth_day"][rows]) / 365.25
    if club_id:
        est = knowledge.estimate(w, club_id, rows)
        level, guess = est["mu"], est["pot"]
    else:
        level = knowledge.public(w, rows)[0]
        guess = level + np.clip(24.0 - age, 0.0, 8.0) * 4.0
    promise = np.clip(guess - level, 0, None) * np.clip((24.0 - age) / 7.0, 0, 1) * 0.45
    return level + promise - 0.7 * np.clip(age - 31, 0, None)


def fill_squad(w: World, club_row: int, assoc_row: int | None, rows: np.ndarray, floor: int, site: str = "yearly") -> None:
    """A team that plays must be able to: what it still lacks comes up from the academy of its organisation."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    keepers = max(0, 2 - int((pt.cols["position"][rows] == 0).sum()))
    short = floor - len(rows)
    if keepers <= 0 and short <= 0:
        return
    # people who already exist come first: a new boy is made only for a place nobody in the country can take
    labour.note(w, "squad_cover_calls")
    labour.note(w, f"cover_calls_{site}_type{int(ct.cols['team_type'][club_row])}")
    labour.note(w, "cover_missing_keepers", keepers)
    labour.note(w, "cover_missing_places", max(short, 0))
    back = _recall(w, club_row, assoc_row, keepers, max(short, keepers))
    labour.note(w, "recalled", len(back))
    if len(back):
        rows = np.concatenate([rows, back])
        keepers -= int((pt.cols["position"][back] == 0).sum())
        keepers = max(keepers, 0)
        short -= len(back)
    labour.note(w, f"cover_still_short_{site}_type{int(ct.cols['team_type'][club_row])}", max(short, 0) + keepers)
    if keepers:
        ids = youth_intake(w, club_row, assoc_row, keepers, ages=(17, 20), why="squad_cover")
        pt.cols["position"][[pt.row(int(i)) for i in ids]] = 0
        short -= keepers
    if short > 0:
        youth_intake(w, club_row, assoc_row, short, ages=(17, 20), have=rows, why="squad_cover")


RECALL_AGE = 33.0


def _recall(w: World, club_row: int, assoc_row: int | None, keepers: int, short: int) -> np.ndarray:
    """Unattached players of the club's country who answer a call, amateurs included: a goalkeeper for every keeper place,
    then whoever is best. An amateur who answers is a semi-professional again. Returns their rows."""
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    none = np.zeros(0, dtype=np.int64)
    if assoc_row is None or short <= 0:
        return none
    # active free players and dormant people of the country (a person who stopped playing may be asked by a club short of players)
    pool = np.nonzero(((pt.col("status") == ACTIVE) | (pt.col("status") == DORMANT)) & (pt.col("role") == ROLE_PLAYER)
                      & (pt.col("club_id") == 0) & ((pt.col("released_day") > 0) | (pt.col("status") == DORMANT))
                      & (pt.col("nation_assoc") == at.id[assoc_row]))[0]
    if not len(pool):
        labour.note(w, "recall_country_pool_empty")
    else:
        pool = pool[(w.calendar.today - pt.cols["birth_day"][pool]) / 365.25 < RECALL_AGE]
        if not len(pool):
            labour.note(w, "recall_pool_all_too_old")
    if not len(pool):
        return none
    seen = _keep_score(w, pool, int(ct.id[club_row]))
    pool = pool[np.argsort(-seen, kind="stable")]
    # a club cannot call someone far above its own level back to play for it (as the club sees the level)
    from . import knowledge
    pool = pool[knowledge.estimate(w, int(ct.id[club_row]), pool)["mu"] <= float(ct.cols["level_anchor"][club_row]) + 15.0]
    if not len(pool):
        labour.note(w, "recall_pool_all_too_good")
    goal = pool[pt.cols["position"][pool] == 0][:keepers]
    rest = pool[(pt.cols["position"][pool] != 0)][:max(short - len(goal), 0)]
    back = np.concatenate([goal, rest])
    if len(back):
        pt.cols["scope"][back] = np.minimum(pt.cols["scope"][back], 1)
        _sign(w, club_row, back)
    return back


def squad_moves(w: World) -> None:
    """Monthly, by the coaches: who trains with the first team, who with the youth squad, and who goes up or down between
    the first and the reserve team of an organisation (one person, one record)."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    _, squads = _club_players(w)
    today = w.calendar.today
    for cid, rows in squads.items():
        r = ct.row(cid)
        age = (today - pt.cols["birth_day"][rows]) / 365.25
        order = np.argsort(-pt.cols["ability"][rows], kind="stable")
        rank = np.empty(len(rows), dtype=np.int64)
        rank[order] = np.arange(len(rows))
        pt.cols["squad"][rows] = ((age < 20) & (rank >= MIN_SQUAD) & (ct.cols["team_type"][r] == orgs.FIRST)).astype(np.int8)
    for t in np.nonzero((ct.col("org_id") != 0) & (ct.col("alive") == 1) & (ct.col("borrowed") == 0))[0].tolist():
        team, first = int(ct.id[t]), int(ct.cols["org_id"][t])
        senior, second = squads.get(first), squads.get(team)
        if team == first or senior is None or len(senior) <= MIN_SQUAD:
            continue
        bar = np.sort(pt.cols["ability"][senior])[::-1][min(15, len(senior) - 1)]
        if second is not None:
            for p in second[pt.cols["ability"][second] > bar + 3][:2].tolist():
                orgs.move_player(w, int(pt.id[p]), first)
        age = (today - pt.cols["birth_day"][senior]) / 365.25
        down = senior[(age < 22) & (pt.cols["ability"][senior] < bar - 8) & (pt.cols["exposure"][senior] < 35)
                      & (pt.cols["loan_from"][senior] == 0)]
        room = max(0, 26 - (len(second) if second is not None else 0))
        for p in down[:min(2, room, len(senior) - MIN_SQUAD)].tolist():
            orgs.move_player(w, int(pt.id[p]), team)


def record_attributes(w: World, rows: np.ndarray) -> None:
    """The yearly record behind the attribute history of the browser (true values, never shown directly)."""
    if not len(rows):
        return
    pt = w.tables["persons"]
    today = w.calendar.today
    archive.add(w, "attrs", today, today, {"person_id": pt.id[rows], "ability": pt.cols["ability"][rows],
                                           "club_id": pt.cols["club_id"][rows],
                                           "shape": np.clip(np.rint(pt.cols["attr_d"][rows] / 10.0), -127, 127).astype(np.int8)})


def yearly(w: World, month: int) -> None:
    """The summer (or winter) of every association whose season starts this month."""
    pt, ct, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    here = [r for r in range(at.n) if (int(at.cols["start_month"][r]) or 7) == month]
    assoc_ids = at.ids()[here]
    row_of = {int(at.id[r]): r for r in here}
    alive = ct.col("alive") == 1
    mine = np.isin(ct.col("assoc_id"), assoc_ids) & alive
    if month == 7:
        mine |= (ct.col("assoc_id") == 0) & alive                    # minimal worlds without associations
    club_rows = np.nonzero(mine & (ct.col("borrowed") == 0))[0]
    player = (pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER)
    nations_here = np.isin(pt.col("nation_assoc"), assoc_ids)
    if month == 7:
        nations_here |= ~np.isin(pt.col("nation_assoc"), at.ids())          # nobody falls outside the calendar
    free = player & (pt.col("club_id") == 0) & nations_here
    in_club = player & np.isin(pt.col("club_id"), ct.ids()[club_rows])
    people = np.nonzero(in_club | free)[0]
    if not len(club_rows) and not len(people):
        return
    w.version += 1
    rng = w.rng.get("academy")
    record_attributes(w, people)

    # --- countries and academies change slowly
    _nations_year(w, here, rng)
    means = _means(w, club_rows)
    for name in _CLUB_COLS:
        home = means
        step = rng.random(len(club_rows))
        towards = np.sign(home - ct.cols[name][club_rows]) * (step < 0.12)
        noise = np.where(step > 0.93, 1, 0) - np.where((step > 0.86) & (step <= 0.93), 1, 0)
        ct.cols[name][club_rows] = np.clip(ct.cols[name][club_rows] + towards + noise, 1, 20)

    # --- careers end
    anchors = np.full(len(people), 90.0)
    if ct.n:
        order = np.argsort(ct.ids(), kind="stable")
        keys = ct.ids()[order]
        at_ix = np.minimum(np.searchsorted(keys, pt.cols["club_id"][people]), len(keys) - 1)
        known = keys[at_ix] == pt.cols["club_id"][people]
        anchors = np.where(known, ct.col("level_anchor")[order[at_ix]], pt.cols["ability"][people])
    # dormant people of these countries are still people: the age rule applies to them too (the unemployment rule does not)
    asleep = np.nonzero((pt.col("status") == DORMANT) & nations_here)[0]
    if len(asleep):
        people = np.concatenate([people, asleep])
        anchors = np.concatenate([anchors, pt.cols["ability"][asleep].astype(float)])
    _retire(w, people, anchors)

    # --- the national youth reservoir (reservoir.py). Order of the youth year: ages and contracts were settled earlier today (the
    # market's expiry and renewals, then development); here the boys who already exist are placed first (trials), then the
    # country's yearly draw is placed by need, then the youth competitions are formed (competitions run after this system)
    from . import reservoir, youth
    nothing = np.zeros(0, dtype=np.int64)
    firsts = club_rows[ct.cols["team_type"][club_rows] == orgs.FIRST]
    assoc_ids = [int(a) for a in assoc_ids]
    youth_on = w.meta.get("youth") is not False
    if youth_on:
        for ar in sorted({row_of[int(ct.cols["assoc_id"][r])] for r in firsts.tolist() if int(ct.cols["assoc_id"][r]) in row_of}):
            youth.recruit_trialists(w, ar, youth.category(w, ar)[0])
        youth.note_stage(w, "trials", assoc_ids)
    _, squads = _club_players(w)
    base = intake_scale(w, firsts)
    queue = queue_pressure(w)
    pools_by = {}
    if youth_on:
        for ar in {row_of[int(ct.cols["assoc_id"][r])] for r in firsts.tolist() if int(ct.cols["assoc_id"][r]) in row_of}:
            pools_by[ar] = youth._pools(w, ar, youth.category(w, ar)[0])
    got = reservoir.intake(w, firsts, row_of, base * (0.5 + 0.5 * queue), squads, pools_by, rng, youth.CAPACITY)
    capable_of = dict(zip(firsts.tolist(), (base >= youth.CAPACITY).tolist()))
    teams_in = dict(zip(*np.unique(ct.cols["assoc_id"][firsts], return_counts=True)))    # a youth league needs four teams
    for r in firsts.tolist():
        assoc_row = row_of.get(int(ct.cols["assoc_id"][r]))
        n = got.get(r, 0)
        if youth_on and assoc_row is not None and capable_of[r] and teams_in.get(ct.cols["assoc_id"][r], 0) >= 4:
            extra = int(upkeep_intake(rng, np.array([pools_by[assoc_row].get(int(ct.id[r]), 0)]), np.array([True]), queue)[0])
            labour.note(w, "intake_for_youth_sides", extra)
            n += extra
        youth_intake(w, r, assoc_row, n, have=squads.get(int(ct.id[r]), nothing))
    if youth_on:
        youth.note_stage(w, "intake", assoc_ids)

    # --- every team (first, reserve, youth team in a league) back to a workable size
    development.ensure(w)
    _, squads = _club_players(w)
    for r in club_rows.tolist():
        rows = squads.get(int(ct.id[r]), nothing)
        extra = len(rows) - ((int(ct.cols["squad_target"][r]) or 24) + 2)
        if extra <= 0:
            continue
        score = _keep_score(w, rows, int(ct.id[r]))
        keepers = rows[pt.cols["position"][rows] == 0]
        young = (w.calendar.today - pt.cols["birth_day"][rows]) / 365.25 < 18
        safe = np.isin(rows, keepers[np.argsort(-_keep_score(w, keepers, int(ct.id[r])), kind="stable")][:3]) | young
        safe |= (pt.cols["loan_from"][rows] != 0) | (pt.cols["contract"][rows] > 0) & finance.enabled(w) & (extra <= 4)
        order = np.argsort(np.where(safe, 1e9, score), kind="stable")
        release(w, rows[order][:min(extra, int((~safe).sum()))])

    # free agents first; what a squad still lacks comes up from the academy
    # with a transfer market the clubs recruit there; this only covers a shortage
    sign_free_agents(w, club_rows, emergency=finance.enabled(w))
    _, squads = _club_players(w)
    for r in club_rows.tolist():
        rows = squads.get(int(ct.id[r]), nothing)
        floor = max(MIN_SQUAD, (int(ct.cols["squad_target"][r]) or 24) - 2)
        fill_squad(w, r, row_of.get(int(ct.cols["assoc_id"][r])), rows, floor, "yearly")
    development.ensure(w)


def _nations_year(w: World, here: list, rng) -> None:
    """How well each country whose season starts raises players: it drifts towards what its football has become (facilities,
    coaching and interest compared with where it started), with luck, and every year has its own vintage."""
    at, e = w.tables["assocs"], w.tables["economy"]
    where = {int(a): k for k, a in enumerate(e.col("assoc_id").tolist())} if e.n else {}
    for r in here:
        k = where.get(int(at.id[r]))
        target = 0.0
        if k is not None and e.cols["coaching0"][k] > 0:
            target = (12.0 * (e.cols["infrastructure"][k] - e.cols["infra0"][k]) + 10.0 * (e.cols["coaching"][k] - e.cols["coaching0"][k])
                      + 10.0 * (e.cols["interest"][k] - e.cols["interest0"][k]))
        yi = 0.9 * float(at.cols["youth_index"][r]) + 0.1 * float(target) + rng.normal(0, 1.2)
        at.cols["youth_index"][r] = float(np.clip(yi, -12, 14))
        # a generation: mostly ordinary, now and then far better or far worse than the country's work explains
        at.cols["cohort"][r] = float(np.clip(0.35 * at.cols["cohort"][r] + 1.6 * rng.standard_t(4), -10, 12))


def _means(w: World, club_rows: np.ndarray) -> np.ndarray:
    """The level (1-20) of facilities and staff a club's money keeps up: its place among the revenues of the world, on the
    scale of facilities the world has. A club that earns more can keep more; one that earns less lets things run down."""
    ct = w.tables["clubs"]
    revenue = ct.cols["revenue"][club_rows].astype(float)
    if not len(club_rows) or not (revenue > 0).any():
        return np.clip(ct.cols["reputation"][club_rows] / 5.5 + 1, 1, 20)
    scale = w.meta.get("facility_scale")
    if scale is None:
        everyone = np.nonzero((ct.col("alive") == 1) & (ct.col("revenue") > 0))[0]
        q = np.linspace(0, 1, 51)
        scale = w.meta["facility_scale"] = {
            "revenue": np.log(np.quantile(ct.cols["revenue"][everyone].astype(float), q)).round(4).tolist(),
            "level": np.quantile(np.clip(ct.cols["reputation"][everyone] / 5.5 + 1, 1, 20), q).round(3).tolist()}
    keep = np.interp(np.log(np.maximum(revenue, 1.0)), scale["revenue"], scale["level"])
    return np.clip(np.where(revenue > 0, keep, ct.cols["reputation"][club_rows] / 5.5 + 1), 1, 20)


def sys_careers(w: World) -> None:
    """First day of a month: squad moves, then the yearly cycle of the associations whose season starts now. Not on the
    world's first day (a new world is a snapshot of squads registered for the season about to start)."""
    ensure_clubs(w)
    if w.calendar.date.day != 1 or w.calendar.today == w.calendar.start_day:
        return
    yearly(w, w.calendar.date.month)
    squad_moves(w)
    labour.monthly(w)
    # every month: shortages left by moves or retirements elsewhere are covered
    ct, at = w.tables["clubs"], w.tables["assocs"]
    playing = np.nonzero((ct.col("alive") == 1) & (ct.col("comp_id") != 0))[0]
    sign_free_agents(w, playing, emergency=True)
    _, squads = _club_players(w)
    for r in playing.tolist():
        rows = squads.get(int(ct.id[r]), np.zeros(0, dtype=np.int64))
        if len(rows) < 16:
            a = int(ct.cols["assoc_id"][r])
            fill_squad(w, r, at.row(a) if a and at.has(a) else None, rows, MIN_SQUAD, "monthly")
    development.ensure(w)
    if finance.enabled(w) and w.tables["economy"].n:
        contracts.cover(w)
    w.version += 1
