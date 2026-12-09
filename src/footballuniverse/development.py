"""Player development, training and ageing. Monthly, vectorised over the whole world; the coaches decide, never the user.

State of a player: ``ability`` (the level), ``potential`` (what he could reach, not what he will) and ``attr_d`` (how his
attributes differ from his basic shape, 1/100 point). A month moves them by two processes (a free agent also loses sharpness):

* growth towards potential: age (with a personal timing: early and late developers), professionalism, ambition, football
  played and the level of it, training and coaching, injuries and a slowly changing form (bad spells and recoveries);
* ageing, by attribute family: physical first, technical later, mental rising and falling last.

Gains are spread unevenly over attributes (training focus, role, personal aptitude), so equal levels end as different
players. The role-weighted mean of the change is what ``ability`` moves by; the rest only reshapes the player.

All factors are game model values, not measurements.
"""
from __future__ import annotations

import numpy as np

from . import dna, tactics as T
from .state import ACTIVE, ROLE_PLAYER

N = len(dna.VISIBLE)
_IX = {a: i for i, a in enumerate(dna.VISIBLE)}
_SALT = 0xDE7E10
_GK_ATTR = np.array([a in dna.GOALKEEPING for a in dna.VISIBLE])
_PHYS = np.array([a in dna.PHYSICAL for a in dna.VISIBLE])
_MENT = np.array([a in dna.MENTAL for a in dna.VISIBLE])
_TECH = np.array([a in dna.TECHNICAL for a in dna.VISIBLE])

# training focus chosen by the coach
BALANCED, PHYSICAL, TECHNICAL, TACTICAL, ROLE, NEW_POSITION, RECOVERY = range(7)
FOCUS_NAMES = ("team training", "physical", "technical", "tactical", "role", "new position", "recovery")
_FOCUS = np.ones((7, N))
_FOCUS[PHYSICAL, _PHYS] = 2.2
_FOCUS[TECHNICAL, _TECH] = 2.2
_FOCUS[TACTICAL, _MENT] = 2.2

# personal timing: how fast each physical quality goes (1 = average)
_PHYS_SPEED = np.zeros(N)
for _a, _v in {"pace": 1.35, "acceleration": 1.35, "agility": 1.05, "stamina": 1.0, "jumping": 0.95, "balance": 0.6,
               "strength": 0.45}.items():
    _PHYS_SPEED[_IX[_a]] = _v

_AGES = np.array([15, 17, 19, 21, 23, 25, 27, 29, 31], dtype=float)
_CAPACITY = np.array([1.0, 1.0, 0.88, 0.66, 0.46, 0.29, 0.16, 0.06, 0.0])
GROWTH = 0.021                    # share of the gap to potential a month of ideal growth closes at full capacity


def _players(w) -> np.ndarray:
    pt = w.tables["persons"]
    return np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]


def personal(w, ids: np.ndarray) -> tuple:
    """(timing shift in years, ageing resistance in years, (n, attributes) aptitude): fixed for a person, hidden."""
    u = dna._uniform(w.seed ^ _SALT, ids, N + 4)
    shift = dna._normal(u[:, 0], u[:, 1]) * 1.6            # + = develops later
    resist = dna._normal(u[:, 2], u[:, 3]) * 1.4
    aptitude = 0.35 + 1.3 * u[:, 4:]
    return shift, resist, aptitude


def ensure(w) -> None:
    """Give players without a stored shape their starting one (age effects at today's age) and a form."""
    pt = w.tables["persons"]
    act = _players(w)
    todo = act[pt.cols["dev_on"][act] == 0]
    if not len(todo):
        return
    age = (w.calendar.today - pt.cols["birth_day"][todo]) / 365.25
    shape = dna.age_shape(age)
    wt = dna.role_weights()[dna.roles_of(w, todo)]
    shape -= (shape * wt).sum(1, keepdims=True)
    pt.cols["attr_d"][todo] = np.rint(shape * 100)
    pt.cols["exposure"][todo] = 50
    pt.cols["intensity"][todo] = 2
    pt.cols["dev_on"][todo] = 1


def injury_damage(w, rows: np.ndarray, days: np.ndarray) -> None:
    """A long injury costs part of the physical qualities, more with age; some of it comes back through training."""
    pt = w.tables["persons"]
    np.add.at(pt.cols["inj_days"], rows, np.minimum(days, 300).astype(np.int16))
    long = days >= 90
    if not long.any():
        return
    r, d = rows[long], days[long]
    age = (w.calendar.today - pt.cols["birth_day"][r]) / 365.25
    loss = (d / 270.0) * (0.35 + 0.08 * np.clip(age - 24, 0, None))
    loss *= w.rng.get("injury").uniform(0.3, 1.7, len(r))
    shape = -loss[:, None] * _PHYS_SPEED[None, :]
    pt.cols["attr_d"][r] = np.clip(pt.cols["attr_d"][r] + np.rint(shape * 100), -900, 900)
    pt.cols["ability"][r] = np.maximum(1, pt.cols["ability"][r] - np.rint(loss * 2.0).astype(np.int16))


def _coach_training(w, act: np.ndarray, age: np.ndarray, rng) -> None:
    """The coaching staff set focus and intensity for the next month: young players work on weaknesses and roles, veterans
    recover, a busy calendar lowers the load, and some versatile players learn a position the squad is short of."""
    pt = w.tables["persons"]
    n = len(act)
    minutes = pt.cols["min_month"][act]
    hurt = pt.cols["inj_until"][act] > w.calendar.today
    busy = minutes >= 450
    u = rng.random(n)
    focus = np.full(n, BALANCED)
    young = age < 23
    focus[young] = np.select([u[young] < .22, u[young] < .46, u[young] < .62, u[young] < .85],
                             [PHYSICAL, TECHNICAL, TACTICAL, ROLE], BALANCED)
    prime = (age >= 23) & (age < 30)
    focus[prime] = np.select([u[prime] < .12, u[prime] < .24, u[prime] < .38, u[prime] < .62],
                             [PHYSICAL, TECHNICAL, TACTICAL, ROLE], BALANCED)
    focus[(age >= 30) & (u < .55)] = TACTICAL
    focus[hurt | ((age >= 32) & busy) | (pt.cols["fatigue"][act] > 70)] = RECOVERY

    # new positions: a learner keeps at it; new learners are few, young enough, adaptable and not goalkeepers
    learning = (pt.cols["alt_role"][act] > 0) & (pt.cols["alt_fam"][act] < 100)
    focus[learning & ~hurt] = NEW_POSITION
    role = dna.roles_of(w, act)
    adapt = dna.hidden_traits(w, pt.id[act])[:, dna.HIDDEN.index("adaptability")]
    new = (pt.cols["alt_role"][act] == 0) & (age < 27) & (role != T.GK) & ~hurt & (rng.random(n) < 0.0016 * np.clip(adapt - 8, 0, None))
    if new.any():
        i = np.nonzero(new)[0]
        near = np.where((T.SUITABILITY[role[i]] >= 0.85) & (np.arange(8)[None, :] != role[i][:, None]), rng.random((len(i), 8)), -1.0)
        target = near.argmax(1)
        ok = near[np.arange(len(i)), target] > 0
        pt.cols["alt_role"][act[i[ok]]] = target[ok] + 1
        focus[i[ok]] = NEW_POSITION
    working = focus == NEW_POSITION
    pt.cols["alt_fam"][act[working]] = np.minimum(100, pt.cols["alt_fam"][act[working]] + np.rint(3 + adapt[working] / 3))

    intensity = np.full(n, 2)
    intensity[young & ~busy] = 3
    intensity[busy | (focus == RECOVERY) | (age >= 33)] = 1
    pt.cols["focus"][act] = focus
    pt.cols["intensity"][act] = intensity


def sys_development(w) -> None:
    """First day of the month: the month just played is turned into progress and decline, then the staff plan the next."""
    ensure(w)
    if w.calendar.date.day != 1 or w.calendar.today == w.calendar.start_day:
        return
    pt, ct = w.tables["persons"], w.tables["clubs"]
    act = _players(w)
    if not len(act):
        return
    w.version += 1
    rng = w.rng.get("development")
    n = len(act)
    today = w.calendar.today
    age = (today - pt.cols["birth_day"][act]) / 365.25
    ids = pt.id[act]
    ability = pt.cols["ability"][act].astype(np.float64)
    potential = pt.cols["potential"][act].astype(np.float64)
    shift, resist, aptitude = personal(w, ids)
    hidden = dna.hidden_traits(w, ids)
    professional = hidden[:, dna.HIDDEN.index("professionalism")]
    ambition = hidden[:, dna.HIDDEN.index("ambition")]
    role = dna.roles_of(w, act)
    weights = dna.role_weights()[role]

    # --- the club: training ground and staff
    club = pt.cols["club_id"][act]
    quality = np.full(n, 8.0)
    if ct.n:
        order = np.argsort(ct.ids(), kind="stable")
        keys = ct.ids()[order]
        at = np.minimum(np.searchsorted(keys, club), len(keys) - 1)
        crow = order[at]
        have = keys[at] == club
        youth = have & (age < 20)
        q = (ct.col("facilities")[crow] + ct.col("coaching")[crow]) / 2.0 + 0.25 * ct.col("st_coach")[crow]
        yq = (ct.col("youth_facilities")[crow] + ct.col("youth_coaching")[crow]) / 2.0 + 0.25 * ct.col("st_youth")[crow]
        quality = np.where(have & (q > 0), q, quality)
        quality = np.where(youth & (yq > 0), (yq + quality) / 2, quality)

    # --- football played this month: share of minutes, remembered over a few months (off-seasons do not count)
    minutes = pt.cols["min_month"][act].astype(np.float64)
    level = np.where(minutes > 0, pt.cols["lvl_month"][act] / np.maximum(minutes, 1), ability)
    _, club_of = np.unique(club, return_inverse=True)
    club_played = np.bincount(club_of, weights=minutes)[club_of] > 0
    youth_squad = pt.cols["squad"][act] == 1
    now = np.clip(minutes / 270.0, 0, 1) * 100
    entered = np.array([int(o) for t, e in w.meta.get("youth_teams", {}).items()
                        for o in (e[3] if len(e) > 3 else [int(ct.cols["org_id"][ct.row(int(t))])])], dtype=np.int64)
    unplayed = youth_squad & ~np.isin(club, entered)                        # SYNTHETIC: unmodelled local youth football
    now = np.where(unplayed, np.maximum(now, 30.0), now)
    exposure = pt.cols["exposure"][act].astype(np.float64)
    exposure = np.where(club_played, 0.7 * exposure + 0.3 * now, exposure)
    exposure = np.where(club == 0, 0.8 * exposure, exposure)
    level_factor = np.where(minutes > 0, np.clip(1.0 + (level - ability) / 60.0, 0.75, 1.3), 1.0)

    momentum = np.clip(0.88 * pt.cols["momentum"][act] + rng.normal(0, 8.0, n), -50, 50)
    injured = pt.cols["inj_until"][act] > today - 20
    focus = pt.cols["focus"][act]
    intensity = pt.cols["intensity"][act]

    # --- growth
    capacity = np.interp(age - shift, _AGES, _CAPACITY)
    mult = ((0.45 + professional / 20.0) * (0.8 + ambition / 55.0) * (0.72 + 0.028 * quality)
            * (0.5 + 0.85 * exposure / 100.0) * level_factor * np.clip(1.0 + momentum / 45.0, 0.05, 2.1)
            * np.where(injured, 0.25, 1.0) * np.array([1.0, 0.9, 1.0, 1.07])[np.clip(intensity, 0, 3)]
            * np.where(focus == RECOVERY, 0.8, 1.0))
    # free agents train alone: little growth, and sharpness goes the longer they are out
    released = pt.cols["released_day"][act]
    out = (club == 0) & (released > 0)
    months_out = np.where(out, np.clip((today - released) / 30.4, 0, 36), 0.0)
    mult = mult * np.where(out, 0.55, 1.0)
    gain = GROWTH * np.clip(potential - ability, 0, None) * capacity * mult
    # form swings: a young player can stall or leap, a bad spell can cost level
    gain += rng.normal(0, 0.55, n) * (0.15 + capacity) + np.clip(-momentum - 25, 0, None) * -0.012

    spread = aptitude * _FOCUS[focus] * np.where(weights > 0, 0.7 + weights * 12.0, 0.15)
    spread[:, _PHYS] *= np.interp(age, [16, 20, 24, 28], [1.7, 1.3, 0.7, 0.4])[:, None]
    spread[:, _MENT] *= np.interp(age, [16, 20, 24, 30], [0.6, 0.9, 1.2, 1.4])[:, None]
    spread[np.ix_(role != T.GK, _GK_ATTR)] *= 0.05
    spread[focus == ROLE] *= 1.0 + (weights[focus == ROLE] > 0.04)
    spread /= np.maximum((spread * weights).sum(1, keepdims=True), 1e-9)
    change = (gain / 10.0)[:, None] * spread                               # points; weighted mean = gain / 10

    # --- ageing by family
    late = age - resist
    wear = 1.0 + np.minimum(pt.cols["inj_days"][act], 700) / 900.0 + 0.15 * ((age > 31) & (exposure > 70))
    care = np.where(focus == RECOVERY, 0.85, 1.0) * (1.12 - quality / 85.0) * (1.25 - professional / 44.0)
    phys = np.clip(late - np.where(role == T.GK, 31.0, 28.0), 0, None) * 0.13 / 12.0 * wear * care
    change -= (phys * (1.0 + rng.normal(0, 0.5, n)))[:, None] * _PHYS_SPEED[None, :]
    tech = np.clip(late - 31.5, 0, None) * 0.055 / 12.0 * care
    change[:, _TECH] -= tech[:, None]
    keep = np.clip(late - 34.0, 0, None) * 0.07 / 12.0
    change[:, _MENT] -= keep[:, None]
    change[:, _GK_ATTR] -= np.where(role == T.GK, np.clip(late - 34.0, 0, None) * 0.08 / 12.0, 0.0)[:, None]
    rust = np.where(out, np.minimum(months_out, 12) / 12.0 * np.clip((age - 19.0) / 6.0, 0.15, 1.0), 0.0) / 12.0
    change[:, _PHYS] -= (0.55 * rust)[:, None]
    change[:, _TECH] -= (0.20 * rust)[:, None]
    change[:, _MENT] -= (0.10 * rust)[:, None]
    # experience: mental qualities rise until about thirty, paid from nothing but time on the pitch
    seasoning = np.where((age >= 21) & (age < 31), 0.22 / 12.0 * (exposure / 100.0), 0.0)
    shape_only = np.zeros((n, N))
    shape_only[:, _MENT] = seasoning[:, None]
    shape_only -= (shape_only * weights).sum(1, keepdims=True)

    move = (change * weights).sum(1)                                        # the part that changes the level, in points
    shape = change - move[:, None] + shape_only
    pt.cols["attr_d"][act] = np.clip(np.rint(pt.cols["attr_d"][act] + shape * 100 + (rng.random((n, N)) - 0.5)), -900, 900)

    total = ability + pt.cols["dev_carry"][act] + move * 10.0
    new = np.clip(np.floor(total + 0.5), 1, 200)
    pt.cols["dev_carry"][act] = np.clip(total - new, -0.5, 0.5)
    pt.cols["ability"][act] = new

    # --- potential is not fixed either: late bloomers raise it, neglect and time lower it
    bloom = (age >= 19) & (age <= 25) & (rng.random(n) < 0.0011 * (professional / 11.0) ** 2)
    potential = potential + np.where(bloom, rng.integers(6, 19, n), 0)
    waste = (age < 24) & (exposure < 25) & (rng.random(n) < 0.05 * np.clip(14 - professional, 0, None) / 8.0)
    potential = potential - np.where(waste, rng.integers(1, 5, n), 0)
    potential = potential - np.where((age > 25) & (rng.random(n) < 0.25), 1, 0)
    pt.cols["potential"][act] = np.clip(np.maximum(potential, new), 1, 200)

    pt.cols["exposure"][act] = np.rint(exposure)
    pt.cols["momentum"][act] = np.rint(momentum)
    _coach_training(w, act, age, rng)
    pt.cols["min_month"][:pt.n] = 0
    pt.cols["lvl_month"][:pt.n] = 0.0
