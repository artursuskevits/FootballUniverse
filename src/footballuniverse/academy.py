"""The career cycle: academies, youth intakes by national calendar, new generations of every association, careers ending,
squads kept at a workable size, moves between the teams of one organisation and the yearly attribute record.

Everything about a country or an academy is a GAME VALUE (labelled synthetic): no source describes them. Population is an
approximate input (``data/nation_population_v1.json``). No national ceiling exists: every association has a non-zero chance
of a world-class player each year.

Not a transfer market: surplus players are released, clubs short of players take released ones of their own country in the
same summer and the rest leave the professional game; no fees, contracts or negotiations (the hooks are ``release`` and ``_sign``).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import archive, development, dna, orgs
from .ids import Kind
from .state import ACTIVE, RETIRED, ROLE_FORMER_PLAYER, ROLE_PLAYER, World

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
    return {"population": pop, "shift": float(np.clip(2.2 * np.log10(pop / 8.0), -3.0, 4.5)) + culture + float(at.cols["youth_index"][assoc_row]),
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


def youth_intake(w: World, club_row: int, assoc_row: int | None, n: int, ages: tuple = (15, 18), have=None) -> np.ndarray:
    """``n`` new players of the club's academy: level, potential, position and nationality; the rest of the person (build,
    character, style) follows from the new id in the DNA engine, so nobody is a copy of anybody."""
    if n <= 0:
        return np.zeros(0, dtype=np.int64)
    ct, pt, at = w.tables["clubs"], w.tables["persons"], w.tables["assocs"]
    rng = w.rng.get("youth")
    today = w.calendar.today
    traits = nation_traits(w, assoc_row) if assoc_row is not None else {"shift": 0.0, "star": 1.0}
    quality = float(ct.cols["youth_facilities"][club_row] + ct.cols["youth_coaching"][club_row] + ct.cols["scouting"][club_row]) / 3.0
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
    pt.append(ids, birth_day=birth, ability=ability, potential=potential, club_id=cid, status=ACTIVE, created_day=today,
              retired_day=0, nation_assoc=nation, role=ROLE_PLAYER, position=position, academy=cid, squad=(age < 18).astype(np.int8),
              name=_names(rng, n))
    w.log_event("YouthIntake", {"club_id": cid, "person_ids": ids})
    return ids


def _retire(w: World, rows: np.ndarray, anchor_of: np.ndarray) -> np.ndarray:
    """Who stops playing this summer. No fixed age: age against a personal horizon moved by position, level relative to the
    club, football played, injuries and character."""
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


def release(w: World, rows: np.ndarray) -> None:
    pt = w.tables["persons"]
    pt.cols["club_id"][rows] = 0
    pt.cols["released_day"][rows] = w.calendar.today
    pt.cols["squad"][rows] = 0
    if len(rows):
        w.log_event("PlayersReleased", {"person_ids": pt.id[rows]})


def _sign(w: World, club_row: int, rows: np.ndarray) -> None:
    pt, ct = w.tables["persons"], w.tables["clubs"]
    pt.cols["club_id"][rows] = ct.id[club_row]
    pt.cols["released_day"][rows] = 0
    if len(rows):
        w.log_event("FreeAgentsSigned", {"club_id": int(ct.id[club_row]), "person_ids": pt.id[rows]})


def _keep_score(w: World, rows: np.ndarray) -> np.ndarray:
    """How the club's staff value a player: level now and, for the young, what they THINK he may become."""
    pt = w.tables["persons"]
    age = (w.calendar.today - pt.cols["birth_day"][rows]) / 365.25
    u = dna._uniform(w.seed ^ 0x5C07, pt.id[rows], 2)
    guess = pt.cols["potential"][rows] + 9.0 * dna._normal(u[:, 0], u[:, 1])          # scouts are often wrong
    promise = np.clip(guess - pt.cols["ability"][rows], 0, None) * np.clip((24.0 - age) / 7.0, 0, 1) * 0.45
    return pt.cols["ability"][rows] + promise - 0.7 * np.clip(age - 31, 0, None)


def _org_squads(w: World) -> dict:
    """First-team club row -> person rows of every team of the organisation."""
    ct = w.tables["clubs"]
    _, squads = _club_players(w)
    org = np.where(ct.col("org_id") != 0, ct.col("org_id"), ct.ids())
    out: dict = {}
    for cid, rows in squads.items():
        out.setdefault(int(org[ct.row(cid)]), []).append(rows)
    return {k: np.concatenate(v) for k, v in out.items()}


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
    for t in np.nonzero((ct.col("org_id") != 0) & (ct.col("alive") == 1))[0].tolist():
        team, first = int(ct.id[t]), int(ct.cols["org_id"][t])
        senior, second = squads.get(first), squads.get(team)
        if team == first or senior is None or len(senior) <= MIN_SQUAD:
            continue
        bar = np.sort(pt.cols["ability"][senior])[::-1][min(15, len(senior) - 1)]
        if second is not None:
            for p in second[pt.cols["ability"][second] > bar + 3][:2].tolist():
                orgs.move_player(w, int(pt.id[p]), first)
        age = (today - pt.cols["birth_day"][senior]) / 365.25
        down = senior[(age < 22) & (pt.cols["ability"][senior] < bar - 8) & (pt.cols["exposure"][senior] < 35)]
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
    club_rows = np.nonzero(mine)[0]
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
    for r in here:
        at.cols["youth_index"][r] = float(np.clip(0.93 * at.cols["youth_index"][r] + rng.normal(0, 1.3), -12, 12))
    for name in _CLUB_COLS:
        home = np.clip(ct.cols["reputation"][club_rows] / 5.5 + 1, 1, 20)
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
    _retire(w, people, anchors)

    # --- intakes
    squads = _org_squads(w)
    firsts = club_rows[ct.cols["team_type"][club_rows] == orgs.FIRST]
    for r in firsts.tolist():
        cid = int(ct.id[r])
        have = squads.get(cid, np.zeros(0, dtype=np.int64))
        assoc_row = row_of.get(int(ct.cols["assoc_id"][r]))
        n = int(np.clip(rng.poisson(0.5 + ct.cols["youth_facilities"][r] / 11.0), 0, 6))
        youth_intake(w, r, assoc_row, n, have=have)

    # --- squads back to a workable size
    development.ensure(w)
    squads = _org_squads(w)
    age_all = lambda rows: (w.calendar.today - pt.cols["birth_day"][rows]) / 365.25       # noqa: E731
    for r in firsts.tolist():
        rows = squads.get(int(ct.id[r]), np.zeros(0, dtype=np.int64))
        target = int(ct.cols["squad_target"][r]) or 24
        extra = len(rows) - (target + 2)
        if extra <= 0:
            continue
        score = _keep_score(w, rows)
        keepers = rows[pt.cols["position"][rows] == 0]
        safe = np.isin(rows, keepers[np.argsort(-_keep_score(w, keepers), kind="stable")][:3]) | (age_all(rows) < 18)
        order = np.argsort(np.where(safe, 1e9, score), kind="stable")
        release(w, rows[order][:min(extra, int((~safe).sum()))])

    # short squads take the best released players of their country; what is still missing comes up from the academy
    market = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == 0)
                        & (pt.col("released_day") > 0) & np.isin(pt.col("nation_assoc"), assoc_ids))[0]
    pools: dict = {}
    if len(market):
        for p in market[np.argsort(-_keep_score(w, market), kind="stable")].tolist():
            pools.setdefault(int(pt.cols["nation_assoc"][p]), []).append(p)
    squads = _org_squads(w)
    for r in firsts[np.argsort(-ct.cols["reputation"][firsts], kind="stable")].tolist():
        rows = squads.get(int(ct.id[r]), np.zeros(0, dtype=np.int64))
        target = max(MIN_SQUAD, (int(ct.cols["squad_target"][r]) or 24) - 2)
        keepers = int((pt.cols["position"][rows] == 0).sum())
        pool = pools.get(int(ct.cols["assoc_id"][r]), [])
        take = []
        if keepers < 2:
            take = [p for p in pool if pt.cols["position"][p] == 0][:2 - keepers]
        for p in pool:
            if len(rows) + len(take) >= target:
                break
            if p not in take:
                take.append(p)
        if take:
            _sign(w, r, np.array(take, dtype=np.int64))
            taken = set(take)
            pools[int(ct.cols["assoc_id"][r])] = [p for p in pool if p not in taken]
        short = target - len(rows) - len(take)
        missing_keepers = max(0, 2 - keepers - sum(int(pt.cols["position"][p] == 0) for p in take))
        assoc_row = row_of.get(int(ct.cols["assoc_id"][r]))
        if missing_keepers:
            ids = youth_intake(w, r, assoc_row, missing_keepers, ages=(17, 20))
            pt.cols["position"][[pt.row(int(i)) for i in ids]] = 0
            short -= missing_keepers
        if short > 0:
            youth_intake(w, r, assoc_row, short, ages=(17, 20), have=rows)
    # whoever was released and found no club this summer leaves the professional game (no free-agent pool until there is a
    # transfer market)
    unsigned = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") == 0)
                          & (pt.col("released_day") == w.calendar.today))[0]
    _leave_game(w, unsigned, "released")
    development.ensure(w)


def sys_careers(w: World) -> None:
    """First day of a month: squad moves, then the yearly cycle of the associations whose season starts now. Not on the
    world's first day (a new world is a snapshot of squads registered for the season about to start)."""
    ensure_clubs(w)
    if w.calendar.date.day != 1 or w.calendar.today == w.calendar.start_day:
        return
    yearly(w, w.calendar.date.month)
    squad_moves(w)
    w.version += 1
