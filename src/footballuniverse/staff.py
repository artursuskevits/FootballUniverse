"""Autonomous staff: managers, sporting directors, assistants, scouts, youth coaches and medical staff as characters with
their own skills, philosophy, ambitions and memory, who find, keep and lose jobs by local utility rules (no external model).

Everything here is SYNTHETIC (game rules, not measurements of real people). Nothing is scripted per person: a manager is
sacked because an owner with a given patience sees results below the club's standing, resigns because a bigger club has a
vacancy and he is ambitious, retires from the touchline when old, and a footballer who ends his career may come back as an
assistant or scout. Character moves slowly with experience; memory is a fixed set of small signed numbers per person (trust in
the owner and the director, success, conflict, promises kept or broken, sackings suffered), decayed every year: never a log.

Staff hold ``persons`` rows (stable ids, ``role`` = staff, ``staff_role``), a ``staff`` row for the character and
``staff_jobs`` rows for the career. The club-level numbers ``clubs.st_*`` are derived from who works there."""
from __future__ import annotations

import numpy as np

from . import dna
from .ids import Kind
from .state import (ACTIVE, RETIRED, ROLE_FORMER_PLAYER, ROLE_PLAYER, ROLE_STAFF, STAFF_ASSISTANT, STAFF_DIRECTOR,
                    STAFF_MANAGER, STAFF_MEDICAL, STAFF_SCOUT, STAFF_YOUTH_COACH, World)

ROLE_NAMES = {STAFF_MANAGER: "Manager", STAFF_DIRECTOR: "Director of football", STAFF_ASSISTANT: "Assistant manager",
              STAFF_SCOUT: "Scout", STAFF_YOUTH_COACH: "Youth coach", STAFF_MEDICAL: "Head of medical"}
# what a club of a division tier keeps (counts per role); SYNTHETIC: small clubs cannot afford a full staff
_FULL = {STAFF_MANAGER: 1, STAFF_DIRECTOR: 1, STAFF_ASSISTANT: 1, STAFF_SCOUT: 2, STAFF_YOUTH_COACH: 1, STAFF_MEDICAL: 1}
_MID = {STAFF_MANAGER: 1, STAFF_DIRECTOR: 1, STAFF_ASSISTANT: 1, STAFF_SCOUT: 1, STAFF_YOUTH_COACH: 1, STAFF_MEDICAL: 1}
_SMALL = {STAFF_MANAGER: 1, STAFF_ASSISTANT: 1, STAFF_SCOUT: 1}
_MINIMAL = {STAFF_MANAGER: 1}
# yearly wage as a share of club revenue
SHARE = {STAFF_MANAGER: 0.015, STAFF_DIRECTOR: 0.008, STAFF_ASSISTANT: 0.004, STAFF_SCOUT: 0.002, STAFF_YOUTH_COACH: 0.003,
         STAFF_MEDICAL: 0.003}
REASONS = ("", "sacked", "resigned", "left for another club", "retired", "club closed", "contract ended", "hired away")
(R_NONE, R_SACKED, R_RESIGNED, R_MOVED, R_RETIRED, R_CLOSED, R_ENDED, R_HIRED) = range(8)
GOALS = ("stability", "bigger clubs", "trophies", "money", "developing youth")
SKILL_OF = {STAFF_MANAGER: "coach", STAFF_DIRECTOR: "judge", STAFF_ASSISTANT: "coach", STAFF_SCOUT: "scout",
            STAFF_YOUTH_COACH: "youthc", STAFF_MEDICAL: "medic"}
MIN_TENURE = 150                                  # an owner does not sack within five months of an appointment
MEMORY = ("m_owner", "m_success", "m_conflict", "m_promise", "m_sacked", "m_director")


def enabled(w: World) -> bool:
    return w.meta.get("staff") is not False


def plan_for(tier: int) -> dict:
    return _FULL if tier <= 1 else _MID if tier == 2 else _SMALL if tier <= 4 else _MINIMAL


def _index(w: World) -> dict:
    """person id -> staff row: a derived cache. Rows are only ever added, so only the new ones are read: rebuilding it for
    each of the tens of thousands of people hired when a career starts took most of two minutes."""
    st = w.tables["staff"]
    cache = getattr(w, "_staff_index", None)
    if cache is None or cache[0] is not st or cache[1] > st.n or (cache[1] and int(st.col("person_id")[cache[1] - 1]) != cache[2]):
        cache = (st, 0, 0, {})
    done, index = cache[1], cache[3]
    if done != st.n:
        for i, p in enumerate(st.col("person_id")[done:].tolist(), done):
            index[int(p)] = i
        cache = (st, st.n, int(st.col("person_id")[st.n - 1]) if st.n else 0, index)
        w._staff_index = cache
    return index


def row_of(w: World, person_id: int) -> int:
    return _index(w).get(int(person_id), -1)


def rows_of(w: World, person_ids) -> np.ndarray:
    idx = _index(w)
    return np.array([idx.get(int(p), -1) for p in np.asarray(person_ids).tolist()], dtype=np.int64)


def _clip(x, lo=1, hi=20):
    return np.clip(np.rint(x), lo, hi).astype(np.int64)


# --------------------------------------------------------------------------------------------------------- characters
def create_characters(w: World, person_rows: np.ndarray) -> None:
    """A ``staff`` row for every staff person that has none. Former players bring what they were: level, professionalism,
    ambition; everybody else is drawn."""
    st, pt = w.tables["staff"], w.tables["persons"]
    idx = _index(w)
    todo = np.array([r for r in person_rows.tolist() if int(pt.id[r]) not in idx and int(pt.cols["staff_role"][r]) in ROLE_NAMES],
                    dtype=np.int64)
    if not len(todo):
        return
    rng = w.rng.get("staff")
    n = len(todo)
    ability = pt.cols["ability"][todo].astype(float)
    hidden = dna.hidden_traits(w, pt.id[todo])
    pro, amb = hidden[:, dna.HIDDEN.index("professionalism")], hidden[:, dna.HIDDEN.index("ambition")]
    loy, ada = hidden[:, dna.HIDDEN.index("loyalty")], hidden[:, dna.HIDDEN.index("adaptability")]
    base = 8.5 + (pro - 10.0) * 0.25 + np.clip((ability - 60.0) / 20.0, -1.0, 2.5)
    skill = lambda: _clip(base + rng.normal(0, 3.3, n))  # noqa: E731
    role = pt.cols["staff_role"][todo]
    reputation = np.clip(30.0 + (ability - 60.0) * 0.5 + rng.normal(0, 9, n), 5, 95)
    st.append(w.ids.allocate_many(Kind.RECORD, n), person_id=pt.id[todo], role=role, coach=skill(), judge=skill(), negot=skill(),
              youthc=skill(), medic=skill(), scout=skill(),
              ambition=_clip(0.5 * amb + 0.5 * rng.normal(10.5, 4.0, n)), patience=_clip(rng.normal(10.5, 4.0, n)),
              risk=_clip(rng.normal(10.5, 4.0, n)), loyalty=_clip(0.4 * loy + 0.6 * rng.normal(10.5, 4.0, n)),
              adapt=_clip(0.5 * ada + 0.5 * rng.normal(10.5, 4.0, n)), principle=_clip(rng.normal(10.5, 4.0, n)),
              money=_clip(rng.normal(10.5, 4.0, n)), youth_pref=_clip(rng.normal(10.5, 4.5, n)),
              formation=rng.integers(0, len(_forms()), n), style=_clip(rng.normal(10.5, 4.5, n)),
              goal=rng.choice(len(GOALS), n, p=[0.3, 0.25, 0.2, 0.1, 0.15]), reputation=reputation,
              since=np.full(n, w.calendar.today))
    w.version += 1


def _forms():
    from . import tactics
    return tactics.FORM_NAMES


def character(w: World, person_id: int) -> dict:
    """The raw character row of a staff person ({} when unknown)."""
    st = w.tables["staff"]
    r = row_of(w, person_id)
    return {} if r < 0 else {k: st.cols[k][r].item() for k in st.cols}


def manager_traits(w: World, coach_ids: np.ndarray) -> tuple:
    """(formation index or -1, youth preference, style) of coaches (zeros for people without a character)."""
    st = w.tables["staff"]
    if not st.n:
        n = len(coach_ids)
        return np.full(n, -1), np.full(n, 10.0), np.full(n, 10.0)
    r = rows_of(w, coach_ids)
    ok = r >= 0
    rr = np.maximum(r, 0)
    return (np.where(ok, st.cols["formation"][rr], -1), np.where(ok, st.cols["youth_pref"][rr], 10).astype(float),
            np.where(ok, st.cols["style"][rr], 10).astype(float))


def needs_of(formation: int) -> tuple:
    """(XI, NEED) per position group a manager of that formation wants: eleven by the shape and a bench behind it."""
    from . import tactics
    group = {tactics.GK: 0, tactics.FB: 1, tactics.CB: 1, tactics.DM: 2, tactics.CM: 2, tactics.AM: 2, tactics.W: 2, tactics.ST: 3}
    xi = np.zeros(4, dtype=np.int64)
    for role in tactics.FORM_SLOTS[formation].tolist():
        xi[group[role]] += 1
    return xi, xi + np.array([2, 4, 4, 3])


# ------------------------------------------------------------------------------------------------------------ memory
def remember(w: World, staff_rows, key: str, delta) -> None:
    """Move one memory number (-100..100) of some staff."""
    st = w.tables["staff"]
    rows = np.atleast_1d(np.asarray(staff_rows, dtype=np.int64))
    rows = rows[rows >= 0]
    if not len(rows):
        return
    col = st.cols[key]
    d = np.broadcast_to(np.asarray(delta, dtype=np.float64), (len(rows),)) if np.ndim(delta) else np.full(len(rows), float(delta))
    col[rows] = np.clip(col[rows].astype(np.float64) + d, -100, 100).astype(col.dtype)


def _year_end(w: World) -> None:
    """Memory fades; character shifts a little with what happened (success feeds ambition, sackings cost loyalty, age brings
    patience)."""
    st = w.tables["staff"]
    if not st.n:
        return
    for k in MEMORY:
        st.cols[k][:st.n] = (st.cols[k][:st.n] * 0.85).astype(st.cols[k].dtype)
    rng = w.rng.get("staff")
    n = st.n
    succ, sack = st.cols["m_success"][:n].astype(float), st.cols["m_sacked"][:n].astype(float)
    up = (rng.random(n) < np.clip(0.05 + succ / 400.0, 0, 0.3))
    st.cols["ambition"][:n] = np.clip(st.cols["ambition"][:n] + up - (rng.random(n) < np.clip(sack / 300.0, 0, 0.3)), 1, 20)
    st.cols["loyalty"][:n] = np.clip(st.cols["loyalty"][:n] - (rng.random(n) < np.clip(sack / 250.0, 0, 0.35)), 1, 20)
    st.cols["patience"][:n] = np.clip(st.cols["patience"][:n] + (rng.random(n) < 0.06), 1, 20)
    # skills grow with work while the person is young and slip at the end of a career
    pt = w.tables["persons"]
    prow = np.array([pt.row(int(p)) for p in st.col("person_id").tolist()], dtype=np.int64)
    age = (w.calendar.today - pt.cols["birth_day"][prow]) / 365.25
    for k in ("coach", "judge", "negot", "youthc", "medic", "scout"):
        move = np.where(age < 50, rng.random(n) < 0.12, 0) * 1 - np.where(age > 60, rng.random(n) < 0.2, 0) * 1
        st.cols[k][:n] = np.clip(st.cols[k][:n] + move, 1, 20)
    st.cols["reputation"][:n] = np.clip(st.cols["reputation"][:n] * 0.97 + 0.03 * 50 + succ * 0.04, 1, 100)


# -------------------------------------------------------------------------------------------------------------- jobs
def _is_user_club(w: World, club_row: int) -> bool:
    c = w.meta.get("career")
    return bool(c and c.get("active") and int(c.get("club_id", 0)) and int(w.tables["clubs"].id[club_row]) == int(c["club_id"]))


def _not_user(w: World, rows) -> np.ndarray:
    """The user's director is not run by the engine: he is excluded from reviews, moves, hiring and retirement."""
    c = w.meta.get("career")
    rows = np.asarray(rows, dtype=np.int64)
    if not (c and c.get("active")) or not len(rows):
        return rows
    return rows[w.tables["persons"].id[rows] != int(c["person_id"])]


def _open_job(w: World, person: int, club: int, role: int) -> None:
    w.tables["staff_jobs"].append(w.ids.allocate_many(Kind.RECORD, 1), person_id=person, club_id=club, role=role,
                                  start=w.calendar.today, end=0, reason=0, pos=0)


def _close_job(w: World, person: int, reason: int, club: int = 0) -> None:
    jb = w.tables["staff_jobs"]
    rows = np.nonzero((jb.col("person_id") == person) & (jb.col("end") == 0) & ((jb.col("club_id") == club) if club else True))[0]
    if len(rows):
        jb.cols["end"][rows[-1]] = w.calendar.today
        jb.cols["reason"][rows[-1]] = reason


def _tiers(w: World) -> np.ndarray:
    from . import finance
    return finance._club_tiers(w) if w.tables["economy"].n else _plain_tiers(w)


def _plain_tiers(w: World) -> np.ndarray:
    ct, co = w.tables["clubs"], w.tables["comps"]
    tier = dict(zip(co.ids().tolist(), co.col("tier").tolist()))
    return np.array([tier.get(int(c), 9) for c in ct.col("comp_id")], dtype=np.int64)


def _staffed_clubs(w: World) -> np.ndarray:
    ct = w.tables["clubs"]
    return np.nonzero((ct.col("alive") == 1) & (ct.col("borrowed") == 0) & (ct.col("team_type") == 0))[0]


def holders(w: World) -> dict:
    """{(club id, role): [person rows]} of employed staff."""
    pt = w.tables["persons"]
    rows = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("club_id") != 0)
                      & np.isin(pt.col("staff_role"), tuple(ROLE_NAMES)))[0]
    out: dict = {}
    for r in rows.tolist():
        out.setdefault((int(pt.cols["club_id"][r]), int(pt.cols["staff_role"][r])), []).append(r)
    return out


def vacancies(w: World) -> list:
    """[(club row, role)] the clubs lack, the biggest clubs first."""
    ct = w.tables["clubs"]
    have = holders(w)
    tier = _tiers(w)
    out = []
    for r in _staffed_clubs(w)[np.argsort(-ct.cols["reputation"][_staffed_clubs(w)], kind="stable")].tolist():
        for role, k in plan_for(int(tier[r])).items():
            miss = k - len(have.get((int(ct.id[r]), role), ()))
            out += [(r, role)] * max(miss, 0)
    return out


def _wage_budget_ok(w: World, club_row: int, role: int) -> bool:
    return True


def _new_person(w: World, club_id: int, club_row: int, role: int, rng) -> int:
    pt, ct = w.tables["persons"], w.tables["clubs"]
    pid = w.ids.allocate_many(Kind.PERSON, 1)
    age = float(np.clip(rng.normal(46, 7), 30, 64))
    label = ROLE_NAMES[role].split()[0]
    pt.append(pid, birth_day=int(w.calendar.today - age * 365.25), ability=60, potential=60, club_id=club_id, status=ACTIVE,
              created_day=w.calendar.today, retired_day=0, nation_assoc=int(ct.cols["assoc_id"][club_row]), role=ROLE_STAFF,
              position=4, staff_role=role, name=[f"{label} {int(pid[0]) & 0xFFFFFFFF}"])
    w.log_event("StaffCreated", {"person_id": int(pid[0]), "club_id": club_id, "staff_role": role})
    return pt.n - 1


def _seekers(w: World, role: int) -> np.ndarray:
    pt = w.tables["persons"]
    return _not_user(w, np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("club_id") == 0)
                                   & (pt.col("staff_role") == role))[0])


def _utility_for_candidate(w: World, cand: np.ndarray, club_row: int, role: int, idle: np.ndarray) -> np.ndarray:
    """How much each candidate wants this job: the club's standing against his own (ambition), the wage, what he has been
    through (a sacked man takes less), and how long he has been out of work."""
    st, ct = w.tables["staff"], w.tables["clubs"]
    r = rows_of(w, w.tables["persons"].id[cand])
    ok = r >= 0
    rr = np.maximum(r, 0)
    amb = np.where(ok, st.cols["ambition"][rr], 10).astype(float)
    rep = np.where(ok, st.cols["reputation"][rr], 40).astype(float)
    club = float(ct.cols["reputation"][club_row])
    humble = -np.where(ok, st.cols["m_sacked"][rr], 0) / 120.0
    return (club / 100.0 - rep / 120.0) * (0.6 + amb / 20.0) + humble + np.clip(idle / 12.0, 0, 1.2) - 0.35


def _quality_for_club(w: World, cand: np.ndarray, role: int, club_row: int) -> np.ndarray:
    """How much the club wants each candidate: the skill the job needs, reputation, fit with the owner's way (youth, risk)."""
    from . import owners
    st = w.tables["staff"]
    r = rows_of(w, w.tables["persons"].id[cand])
    ok = r >= 0
    rr = np.maximum(r, 0)
    skill = np.where(ok, st.cols[SKILL_OF[role]][rr], 8).astype(float)
    rep = np.where(ok, st.cols["reputation"][rr], 30).astype(float)
    youth = float(owners.column(w, "youth", np.array([club_row]))[0])
    fit = np.where(ok, (st.cols["youth_pref"][rr] - 10.0) * (youth - 0.4) * 0.15, 0.0)
    return skill + 0.06 * rep + fit


def fill(w: World, roles: tuple | None = None) -> int:
    """Vacancies are filled: from staff without a job (best fit that wants the job), from former players, otherwise a new
    person starts a coaching career. Returns the number of appointments."""
    if not enabled(w):
        return 0
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rng = w.rng.get("staff")
    done = 0
    today = w.calendar.today
    pools: dict = {}
    former = np.nonzero(pt.col("role") == ROLE_FORMER_PLAYER)[0]
    if len(former):
        former = former[(today - pt.cols["birth_day"][former]) / 365.25 >= 34]
    used_former: set = set()
    for club_row, role in vacancies(w):
        if roles is not None and role not in roles:
            continue
        if role != STAFF_MANAGER and _is_user_club(w, club_row):
            continue                                               # the user hires his own staff; only a caretaker coach is appointed for him
        club_id = int(ct.id[club_row])
        if role not in pools:
            pools[role] = list(_seekers(w, role))
        pool = [p for p in pools[role] if pt.cols["club_id"][p] == 0 and pt.cols["status"][p] == ACTIVE]
        person = -1
        if pool:
            cand = np.array(pool, dtype=np.int64)
            idle = (today - np.maximum(pt.cols["retired_day"][cand], pt.cols["moved_day"][cand])) / 30.4
            want = _utility_for_candidate(w, cand, club_row, role, idle) + rng.normal(0, 0.15, len(cand)) > 0
            if want.any():
                q = np.where(want, _quality_for_club(w, cand, role, club_row) + rng.normal(0, 0.8, len(cand)), -1e9)
                person = int(cand[int(np.argmax(q))])
                pools[role].remove(person)
        if person < 0 and len(former) and role != STAFF_MANAGER or (person < 0 and len(former) and rng.random() < 0.5):
            free = [r for r in former.tolist() if r not in used_former and int(pt.cols["nation_assoc"][r]) == int(ct.cols["assoc_id"][club_row])]
            if free:
                best = max(free, key=lambda r: int(pt.cols["ability"][r]) + rng.normal(0, 8))
                used_former.add(best)
                pt.cols["role"][best] = ROLE_STAFF
                pt.cols["staff_role"][best] = role
                pt.cols["retired_day"][best] = 0
                pt.cols["status"][best] = ACTIVE
                person = best
                w.log_event("FormerPlayerAppointed", {"person_id": int(pt.id[best]), "club_id": club_id, "staff_role": role})
        if person < 0:
            person = _new_person(w, club_id, club_row, role, rng)
        _clear_contract(w, person)
        pt.cols["club_id"][person] = club_id
        pt.cols["moved_day"][person] = today
        create_characters(w, np.array([person]))
        s = row_of(w, int(pt.id[person]))
        w.tables["staff"].cols["since"][s] = today
        w.tables["staff"].cols["promised"][s] = int(ct.cols["transfer_budget"][club_row])
        w.tables["staff"].cols["m_owner"][s] = 10
        _open_job(w, int(pt.id[person]), club_id, role)
        w.log_event("StaffAppointed", {"person_id": int(pt.id[person]), "club_id": club_id, "staff_role": role})
        done += 1
    if done:
        w.version += 1
    return done


def _clear_contract(w: World, person_row: int) -> None:
    """Whatever contract a person still holds from an earlier career (a footballer's) ends before a new post starts."""
    from . import contracts
    pt = w.tables["persons"]
    c = int(pt.cols["contract"][person_row]) - 1
    if c >= 0:
        contracts.end(w, np.array([c]), contracts.TERMINATED)
    pt.cols["contract"][person_row] = 0


def _leave(w: World, person_row: int, reason: int) -> None:
    """The person's job ends: contract closed, a free person looking for work (the club's loss is another's chance)."""
    from . import contracts
    pt, co = w.tables["persons"], w.tables["contracts"]
    c = int(pt.cols["contract"][person_row]) - 1
    club = int(pt.cols["club_id"][person_row])
    if c >= 0:
        if reason == R_SACKED and int(co.cols["state"][c]) == contracts.ACTIVE_C:
            from . import finance
            crow = w.tables["clubs"].row(club)
            left = max(int(co.cols["end"][c]) - w.calendar.today, 0) / 365.25
            finance.post(w, np.array([crow]), "signing bonuses and compensation", -min(co.cols["wage"][c] * left, co.cols["wage"][c]))
        contracts.end(w, np.array([c]), contracts.TERMINATED)
    pt.cols["club_id"][person_row] = 0
    pt.cols["contract"][person_row] = 0
    pt.cols["moved_day"][person_row] = w.calendar.today
    _close_job(w, int(pt.id[person_row]), reason, club)
    w.version += 1


def _expected_place(w: World, rows: np.ndarray) -> np.ndarray:
    """Where each club's standing says it should finish in its division: 0 = top, 1 = bottom."""
    ct = w.tables["clubs"]
    expected = np.zeros(len(rows))
    for comp in np.unique(ct.cols["comp_id"][rows]).tolist():
        sel = np.nonzero(ct.cols["comp_id"][rows] == comp)[0]
        peers = np.nonzero((ct.col("comp_id") == comp) & (ct.col("alive") == 1))[0]
        order = np.argsort(-ct.cols["reputation"][peers], kind="stable")
        rank = np.empty(len(peers))
        rank[order] = np.arange(len(peers)) / max(len(peers) - 1, 1)
        pos = {int(p): rank[i] for i, p in enumerate(peers)}
        expected[sel] = [pos[int(r)] for r in rows[sel]]
    return expected


def _expectation_gap(w: World, rows: np.ndarray) -> np.ndarray:
    """Finish below (positive) or above (negative) what the club's standing in its division promises, last season."""
    ct = w.tables["clubs"]
    expected = _expected_place(w, rows)
    # a division where nobody has a finishing place yet has not completed a season: there is nothing to judge by it
    played = {int(c): bool(ct.cols["last_pos"][np.nonzero((ct.col("comp_id") == c) & (ct.col("alive") == 1))[0]].any())
              for c in np.unique(ct.cols["comp_id"][rows]).tolist()}
    done = np.array([played[int(c)] for c in ct.cols["comp_id"][rows]], dtype=bool)
    return np.where(done, ct.cols["last_pos"][rows] / 100.0 - expected, 0.0)


def _form_shortfall(w: World, club: np.ndarray) -> np.ndarray:
    """How far recent results are below what the club's standing promises (positive = below). The form runs from 0 to 100
    (a win counts 100, a draw 45); the best side of a division is expected to hold about 68, the weakest about 28."""
    form = w.tables["clubs"].cols["form"][club].astype(float)
    expected = _expected_place(w, club)
    return np.where(form > 0, (68.0 - 40.0 * expected - form) / 100.0, 0.0)


def _severance(w: World, rows: np.ndarray, club: np.ndarray) -> np.ndarray:
    """True where paying off the rest of the contract would hurt the club's cash."""
    pt, ct, co = w.tables["persons"], w.tables["clubs"], w.tables["contracts"]
    c = pt.cols["contract"][rows] - 1
    if not co.n:
        return np.zeros(len(rows), dtype=bool)
    left = np.where(c >= 0, np.clip(co.cols["end"][np.maximum(c, 0)] - w.calendar.today, 0, 365), 0) / 365.0
    cost = np.where(c >= 0, co.cols["wage"][np.maximum(c, 0)], 0) * left
    return cost > 0.3 * np.clip(ct.cols["balance"][club], 0, None) + 0.02 * ct.cols["revenue"][club]


def review(w: World) -> None:
    """Monthly: owners judge their managers and directors; staff judge their owners. Sackings and resignations."""
    from . import finance, owners
    pt, ct, st = w.tables["persons"], w.tables["clubs"], w.tables["staff"]
    if not st.n:
        return
    rng = w.rng.get("staff")
    today = w.calendar.today
    for role in (STAFF_MANAGER, STAFF_DIRECTOR):
        rows = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("staff_role") == role)
                          & (pt.col("club_id") != 0))[0]
        rows = _not_user(w, rows)
        if not len(rows):
            continue
        club = contracts_rows(w, pt.cols["club_id"][rows])
        ok = club >= 0
        rows, club = rows[ok], club[ok]
        s = rows_of(w, pt.id[rows])
        ok = s >= 0
        rows, club, s = rows[ok], club[ok], s[ok]
        tenure = today - st.cols["since"][s]
        gap = _expectation_gap(w, club)
        shortfall = _form_shortfall(w, club)
        pat_o, amb_o = owners.trait(w, "patience", club), owners.trait(w, "ambition", club)
        crisis = (ct.cols["crisis"][club] >= 2) * 1.0
        trust, conflict = st.cols["m_owner"][s] / 100.0, st.cols["m_conflict"][s] / 100.0
        pressure = (1.0 * gap + 2.2 * shortfall) * (0.6 + amb_o / 20.0)
        u = 2.4 * pressure - 1.6 * (pat_o / 20.0) - 0.9 - 0.7 * trust + 0.9 * conflict + 0.35 * crisis \
            + (0.5 if role == STAFF_DIRECTOR else 0.0) - 0.7 * _severance(w, rows, club)
        # where football is a job the coach is judged hard; a club of part-time players rarely changes in mid-season
        job = ct.cols["wage_budget"][club] / 25.0 >= 0.5 * finance.price_level(w, club)
        hazard = np.where(job, 0.12, 0.05) * (0.6 if role == STAFF_DIRECTOR else 1.0)
        p = 1.0 / (1.0 + np.exp(-u)) * hazard * (tenure > MIN_TENURE)
        sacked = rng.random(len(rows)) < p
        for i in np.nonzero(sacked)[0].tolist():
            r, sr = int(rows[i]), int(s[i])
            remember(w, sr, "m_sacked", 30)
            remember(w, sr, "m_owner", -40)
            st.cols["reputation"][sr] = max(1.0, float(st.cols["reputation"][sr]) - 6.0)
            w.log_event("StaffSacked", {"person_id": int(pt.id[r]), "club_id": int(ct.id[club[i]]), "staff_role": role})
            _leave(w, r, R_SACKED)
        keep = ~sacked
        # the owner's promises: a transfer budget that has been cut to a half breaks the promise the manager joined on
        broken = keep & (st.cols["promised"][s] > 0) & (ct.cols["transfer_budget"][club] < 0.5 * st.cols["promised"][s])
        remember(w, s[broken], "m_promise", -30)
        remember(w, s[broken], "m_owner", -20)
        st.cols["promised"][s[broken]] = ct.cols["transfer_budget"][club[broken]]
        # results feed trust and success; a bad spell feeds conflict
        good = keep & (gap < -0.05)
        remember(w, s[good], "m_owner", 3)
        remember(w, s[good], "m_success", 3)
        remember(w, s[keep & (gap > 0.25)], "m_conflict", 4)
    _clash(w, rng)
    _resign(w, rng)


def contracts_rows(w: World, club_ids) -> np.ndarray:
    from . import contracts
    return contracts.rows_of_clubs(w, np.asarray(club_ids))


def _clash(w: World, rng) -> None:
    """Manager and director of one club who want different football (risk, principle) wear each other down."""
    h = holders(w)
    st, pt = w.tables["staff"], w.tables["persons"]
    for (club, role), mg in h.items():
        if role != STAFF_MANAGER:
            continue
        dr = h.get((club, STAFF_DIRECTOR))
        if not dr:
            continue
        a, b = row_of(w, int(pt.id[mg[0]])), row_of(w, int(pt.id[dr[0]]))
        if a < 0 or b < 0:
            continue
        mismatch = abs(int(st.cols["risk"][a]) - int(st.cols["risk"][b])) + abs(int(st.cols["principle"][a]) - int(st.cols["principle"][b]))
        if mismatch >= 14 and rng.random() < 0.3:
            remember(w, a, "m_conflict", 6)
            remember(w, b, "m_conflict", 6)
            remember(w, a, "m_director", -8)
        elif mismatch <= 6:
            remember(w, a, "m_director", 2)


def _resign(w: World, rng) -> None:
    """A manager or director who has lost faith in the owner or has a clearly better offer leaves; the offers are the
    vacancies of bigger clubs, taken by ``poach``."""
    pt, st = w.tables["persons"], w.tables["staff"]
    for role in (STAFF_MANAGER, STAFF_DIRECTOR):
        rows = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("staff_role") == role)
                          & (pt.col("club_id") != 0))[0]
        rows = _not_user(w, rows)
        s = rows_of(w, pt.id[rows]) if len(rows) else np.zeros(0, dtype=np.int64)
        ok = s >= 0
        rows, s = rows[ok], s[ok]
        if not len(rows):
            continue
        unhappy = (-st.cols["m_owner"][s] / 100.0) * 1.0 + st.cols["m_conflict"][s] / 150.0 - st.cols["loyalty"][s] / 40.0 + 0.2
        p = np.clip(unhappy * 0.04, 0.0, 0.08)
        for i in np.nonzero(rng.random(len(rows)) < p)[0].tolist():
            club = int(pt.cols["club_id"][rows[i]])
            w.log_event("StaffResigned", {"person_id": int(pt.id[rows[i]]), "club_id": club, "staff_role": role})
            _leave(w, int(rows[i]), R_RESIGNED)


ABROAD, OTHER_CONFEDERATION = 3.0, 3.0           # SYNTHETIC: skill points a coach must be better by to be fetched from abroad / another confederation


def _distance(w: World, club_row: int, from_rows: np.ndarray) -> np.ndarray:
    """What it costs a club to look for a coach where it knows nobody: 0 in its own association, ABROAD in another one,
    ABROAD + OTHER_CONFEDERATION in another confederation."""
    ct, at = w.tables["clubs"], w.tables["assocs"]
    home = int(ct.cols["assoc_id"][club_row])
    theirs = ct.cols["assoc_id"][from_rows]
    confed = dict(zip(at.ids().tolist(), at.col("confed_id").tolist()))
    mine = confed.get(home, 0)
    far = np.array([confed.get(int(a), mine) != mine for a in theirs.tolist()], dtype=bool)
    return np.where(theirs == home, 0.0, ABROAD) + np.where(far, OTHER_CONFEDERATION, 0.0)


def poach(w: World) -> None:
    """Employed managers and directors look up: a bigger club with an open post may take an ambitious, successful one."""
    from . import contracts
    pt, ct, st = w.tables["persons"], w.tables["clubs"], w.tables["staff"]
    rng = w.rng.get("staff")
    have = holders(w)
    tier = _tiers(w)
    for role in (STAFF_MANAGER, STAFF_DIRECTOR):
        open_posts = [(r, ro) for r, ro in vacancies(w) if ro == role]
        for club_row, _ in open_posts:
            rep = float(ct.cols["reputation"][club_row])
            comp = [r for (c, ro), rs in have.items() if ro == role for r in rs
                    if pt.cols["club_id"][r] != 0 and pt.cols["status"][r] == ACTIVE]
            comp = _not_user(w, comp).tolist()
            if not comp:
                continue
            cand = np.array(comp, dtype=np.int64)
            crow = contracts.rows_of_clubs(w, pt.cols["club_id"][cand])
            s = rows_of(w, pt.id[cand])
            ok = (crow >= 0) & (s >= 0) & (ct.cols["reputation"][np.maximum(crow, 0)] + 6.0 < rep)
            cand, crow, s = cand[ok], crow[ok], s[ok]
            if not len(cand):
                continue
            tenure = (w.calendar.today - st.cols["since"][s]) / 365.25
            pull = (rep - ct.cols["reputation"][crow]) / 40.0 * (0.4 + st.cols["ambition"][s] / 15.0) \
                - st.cols["loyalty"][s] / 30.0 - 0.15 + np.clip(tenure - 2, 0, 3) * 0.05 + 0.3 * (st.cols["goal"][s] == 1)
            score = st.cols[SKILL_OF[role]][s] + 0.06 * st.cols["reputation"][s] + rng.normal(0, 1.0, len(cand))
            score -= _distance(w, club_row, crow)                 # a club looks near home first (SYNTHETIC weights)
            score = np.where(pull > 0, score, -1e9)
            best = int(np.argmax(score))
            if score[best] < -1e8 or rng.random() > 0.35:
                continue
            person = int(cand[best])
            old = int(pt.cols["club_id"][person])
            w.log_event("StaffMoved", {"person_id": int(pt.id[person]), "from_club": old, "to_club": int(ct.id[club_row]), "staff_role": role})
            _leave(w, person, R_HIRED)
            pt.cols["club_id"][person] = int(ct.id[club_row])
            pt.cols["moved_day"][person] = w.calendar.today
            sr = row_of(w, int(pt.id[person]))
            st.cols["since"][sr] = w.calendar.today
            st.cols["promised"][sr] = int(ct.cols["transfer_budget"][club_row])
            remember(w, sr, "m_owner", 40 - int(st.cols["m_owner"][sr]) * 0.0)
            _open_job(w, int(pt.id[person]), int(ct.id[club_row]), role)
            have = holders(w)
            break


# ------------------------------------------------------------------------------------------------------ new careers
def new_careers(w: World) -> None:
    """Yearly: former players take up coaching, scouting or medical work (the better the player and the more professional,
    the likelier), unemployed staff who have waited too long give up and retire."""
    pt = w.tables["persons"]
    rng = w.rng.get("staff")
    today = w.calendar.today
    fp = np.nonzero(pt.col("role") == ROLE_FORMER_PLAYER)[0]
    if len(fp):
        age = (today - pt.cols["birth_day"][fp]) / 365.25
        fp = fp[(age >= 33) & (age <= 60)]
        pro = dna.hidden_traits(w, pt.id[fp])[:, dna.HIDDEN.index("professionalism")]
        p = np.clip((pt.cols["ability"][fp] - 55.0) / 160.0, 0.0, 0.35) * (0.5 + pro / 20.0)
        pick = fp[rng.random(len(fp)) < p]
        kinds = [STAFF_ASSISTANT, STAFF_YOUTH_COACH, STAFF_SCOUT, STAFF_MEDICAL, STAFF_MANAGER, STAFF_DIRECTOR]
        for r in pick.tolist():
            role = int(rng.choice(kinds, p=[0.3, 0.2, 0.2, 0.05, 0.15, 0.10]))
            _clear_contract(w, r)
            pt.cols["role"][r], pt.cols["staff_role"][r] = ROLE_STAFF, role
            pt.cols["club_id"][r] = 0
            pt.cols["moved_day"][r] = today
            pt.cols["status"][r], pt.cols["retired_day"][r] = ACTIVE, 0     # a footballer's retirement ends; he is now a job seeker
            create_characters(w, np.array([r]))
            w.log_event("NewCareerStarted", {"person_id": int(pt.id[r]), "staff_role": role})
    idle = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("club_id") == 0)
                      & np.isin(pt.col("staff_role"), tuple(ROLE_NAMES)))[0]
    idle = _not_user(w, idle)
    if len(idle):
        years = (today - np.maximum(pt.cols["moved_day"][idle], pt.cols["created_day"][idle])) / 365.25
        quit_ = idle[(years > 2.5) & (rng.random(len(idle)) < 0.3)]
        for r in quit_.tolist():
            pt.cols["status"][r] = RETIRED
            pt.cols["retired_day"][r] = today
            w.log_event("StaffRetired", {"person_id": int(pt.id[r])})
    w.version += 1


# -------------------------------------------------------------------------------------------------- club-level effects
def effects(w: World) -> None:
    """``clubs.st_*``: what the people working at a club add or take away, relative to an average staff (0)."""
    ct, pt, st = w.tables["clubs"], w.tables["persons"], w.tables["staff"]
    for k in ("st_coach", "st_scout", "st_youth", "st_medic", "st_judge", "st_negot"):
        ct.cols[k][:ct.n] = 0.0
    if not st.n:
        return
    rows = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("club_id") != 0))[0]
    s = rows_of(w, pt.id[rows])
    ok = s >= 0
    rows, s = rows[ok], s[ok]
    club = contracts_rows(w, pt.cols["club_id"][rows])
    ok = club >= 0
    rows, s, club = rows[ok], s[ok], club[ok]
    role = pt.cols["staff_role"][rows]

    def put(col: str, sel: np.ndarray, skill: str, weight: float = 1.0) -> None:
        n = np.bincount(club[sel], minlength=ct.n).astype(float)
        tot = np.bincount(club[sel], weights=(st.cols[skill][s[sel]].astype(float) - 10.0), minlength=ct.n)
        ct.cols[col][:ct.n] += weight * np.where(n > 0, tot / np.maximum(n, 1), 0.0)

    manager, assistant = role == STAFF_MANAGER, role == STAFF_ASSISTANT
    put("st_coach", manager, "coach", 0.6)
    put("st_coach", assistant, "coach", 0.4)
    put("st_scout", role == STAFF_SCOUT, "scout", 0.7)
    put("st_scout", role == STAFF_DIRECTOR, "judge", 0.3)
    put("st_youth", role == STAFF_YOUTH_COACH, "youthc", 1.0)
    put("st_medic", role == STAFF_MEDICAL, "medic", 1.0)
    put("st_judge", role == STAFF_DIRECTOR, "judge", 1.0)
    put("st_negot", role == STAFF_DIRECTOR, "negot", 1.0)
    # a team whose manager has lost faith in the owner or in the director trains worse
    ct.cols["st_form"][:ct.n] = 0
    ct.cols["st_form"][club[manager]] = st.cols["formation"][s[manager]] + 1
    mg = manager & (st.cols["m_conflict"][s] > 40)
    np.add.at(ct.cols["st_coach"], club[mg], -1.0)
    w.version += 1


def career(w: World, person_id: int) -> list:
    """The posts of a person, oldest first: (club id, role, start, end, how it ended)."""
    jb = w.tables["staff_jobs"]
    rows = np.nonzero(jb.col("person_id") == person_id)[0]
    return [(int(jb.cols["club_id"][r]), int(jb.cols["role"][r]), int(jb.cols["start"][r]), int(jb.cols["end"][r]),
             REASONS[int(jb.cols["reason"][r])]) for r in rows]


def close_retired(w: World) -> None:
    """Staff who retired (the season rollover) leave their posts; their jobs end with the reason ``retired``."""
    pt, jb = w.tables["persons"], w.tables["staff_jobs"]
    if not jb.n:
        return
    op = np.nonzero(jb.col("end") == 0)[0]
    if not len(op):
        return
    prow = np.array([pt.row(int(p)) for p in jb.cols["person_id"][op]], dtype=np.int64)
    gone = (pt.cols["status"][prow] != ACTIVE) | (pt.cols["club_id"][prow] == 0)
    jb.cols["end"][op[gone]] = w.calendar.today
    jb.cols["reason"][op[gone]] = np.where(pt.cols["status"][prow[gone]] != ACTIVE, R_RETIRED, R_CLOSED)


def bootstrap(w: World) -> None:
    """Existing managers (real data or created) get a character; vacancies are filled for the whole world."""
    pt = w.tables["persons"]
    have = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & np.isin(pt.col("staff_role"), tuple(ROLE_NAMES)))[0]
    create_characters(w, have)
    jb = w.tables["staff_jobs"]
    started = {int(p) for p in jb.col("person_id").tolist()}
    for r in have.tolist():
        if int(pt.cols["club_id"][r]) and int(pt.id[r]) not in started:
            _open_job(w, int(pt.id[r]), int(pt.cols["club_id"][r]), int(pt.cols["staff_role"][r]))
    fill(w)


def monthly(w: World) -> None:
    """The first of every month: reviews, moves, vacancies, effects."""
    if not enabled(w):
        return
    if w.tables["staff"].n == 0:
        bootstrap(w)
    review(w)
    poach(w)
    fill(w)
    effects(w)
    if w.calendar.date.month == 7:
        _year_end(w)
        new_careers(w)
        close_retired(w)


def check(w: World) -> list:
    """Consistency of the staff market: a person at a club has exactly one open post there, a person between jobs has none,
    nobody keeps a post at a club that is gone, memory stays in range."""
    if not enabled(w):
        return []
    v = []
    pt, jb, st, ct = w.tables["persons"], w.tables["staff_jobs"], w.tables["staff"], w.tables["clubs"]
    if not st.n:
        return v
    open_ = np.nonzero(jb.col("end") == 0)[0]
    who = jb.cols["person_id"][open_]
    if len(np.unique(who)) != len(who):
        v.append("staff: a person has two open posts")
    prow = np.array([pt.row(int(p)) for p in who], dtype=np.int64)
    if len(prow):
        if np.any(pt.cols["status"][prow] != ACTIVE):
            v.append("staff: open post of a retired person")
        if np.any(pt.cols["club_id"][prow] != jb.cols["club_id"][open_]):
            v.append("staff: open post at a club the person is not at")
    emp = np.nonzero((pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("club_id") != 0)
                     & np.isin(pt.col("staff_role"), tuple(ROLE_NAMES)))[0]
    if len(np.setdiff1d(pt.id[emp], who)):
        v.append("staff: employed person without an open post")
    for k in MEMORY:
        if np.any(np.abs(st.cols[k][:st.n].astype(int)) > 100):
            v.append(f"staff: memory {k} out of range")
    return v
