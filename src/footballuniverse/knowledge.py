"""What anybody can know about a player: one model for the public, the user's club and every autonomous club.

Layers
* truth: ``persons.ability`` / ``potential``; hidden, never returned by this module.
* public opinion: a Bayesian estimate from what everybody sees: the level of the player's club (prior) and a public signal whose
  error shrinks with the player's visibility (reputation of the club, minutes played, age, national team).
* club evidence: the ``know`` table, one row per (club, player, observer). An observer's reading carries a bias of its own that
  repeated views do not remove, a noise that they do, and a part shared by all observers (form fools everybody). Readings are
  snapshots: a player who develops afterwards makes the old reading wrong, and its weight falls with time.
* training ground: a club knows its own players far better, without any scouting.

Everything is vectorised and sparse: only players somebody has studied have rows.

Units: ability points (10..195, ten per point of the 1-20 scale). ``sd`` is the standard deviation of the estimate's error.
"""
from __future__ import annotations

import numpy as np

from . import dna
from .ids import Kind
from .state import ACTIVE, ROLE_PLAYER, World

PRIOR_SD = 17.0                 # spread of real levels around the level of a club
SIGNAL_SD = (60.0, 16.0)         # error of the public signal: invisible player .. world star
COMMON_SD = 4.0                 # the part of an error every observer shares
TRAINING_SD = 4.0               # a club about its own player
NOISE_SD = 18.0                 # noise of one full observation
MEMORY_DAYS = 540.0             # how fast old views lose weight
MAX_PER_CLUB = 400
FORGET_DAYS = 3 * 365
# what everybody knows about ages: teenagers are on average well below the rest of their squad
PRIOR_AGES = (19.0, 21.0, 34.0)
PRIOR_OFFSET = np.array([-13.0, -3.0, 1.0, -2.0])
_SEED_PUBLIC, _SEED_PAIR, _SEED_COMMON = 0x9B1C07, 0x5C0017, 0xC0FFEE


def _z(seed: int, keys: np.ndarray) -> np.ndarray:
    u = dna._uniform(seed & 0xFFFFFFFFFFFF, np.asarray(keys, dtype=np.int64), 2)
    return dna._normal(u[:, 0], u[:, 1])


def ages(w: World, rows: np.ndarray) -> np.ndarray:
    return (w.calendar.today - w.tables["persons"].cols["birth_day"][rows]) / 365.25


def club_rows(w: World, club_ids: np.ndarray) -> np.ndarray:
    from . import contracts
    return contracts.rows_of_clubs(w, club_ids)


# ------------------------------------------------------------------------------------------------------------ public opinion
def _cache(w: World) -> dict:
    c = getattr(w, "_knowledge", None)
    if c is None:
        c = w._knowledge = {}                                   # derived, never saved
    return c


def _exposure(w: World) -> tuple:
    """(sorted person ids, minutes of the last two seasons, national team member ids) of today."""
    cache = _cache(w)
    st = w.tables["pstats"]
    key = w.calendar.today
    if cache.get("exposure_key") != key:
        if st.n:
            season = st.col("season")
            recent = season >= season.max() - 1
            ids, inv = np.unique(st.col("person_id")[recent], return_inverse=True)
            minutes = np.bincount(inv, st.col("minutes")[recent].astype(np.float64))
        else:
            ids, minutes = np.zeros(0, dtype=np.int64), np.zeros(0)
        nt = w.tables["nt_squad"]
        capped = np.unique(nt.col("person_id")) if nt.n else np.zeros(0, dtype=np.int64)
        cache["exposure_key"], cache["exposure"] = key, (ids, minutes, capped)
    return cache["exposure"]


def visibility(w: World, rows: np.ndarray) -> np.ndarray:
    """0..1: how much the football public sees of a player."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    ids, minutes, capped = _exposure(w)
    pid = pt.id[rows]
    played = np.zeros(len(rows))
    if len(ids):
        at = np.minimum(np.searchsorted(ids, pid), len(ids) - 1)
        played = np.where(ids[at] == pid, minutes[at], 0.0)
    cr = club_rows(w, pt.cols["club_id"][rows])
    rep = np.where(cr >= 0, ct.cols["reputation"][np.maximum(cr, 0)], 10.0)
    national = np.isin(pid, capped)
    v = (0.45 * np.clip(rep / 100.0, 0, 1) + 0.30 * np.clip(played / 4000.0, 0, 1)
         + 0.10 * np.clip((ages(w, rows) - 17.0) / 8.0, 0, 1) + 0.15 * national)
    return np.clip(v, 0.0, 1.0)


def _squad_levels(w: World) -> tuple:
    """(level of every club row as the public sees it, level of players without a club): the mean public signal of the squad.
    Built from public signals only, so it needs no hidden club attribute."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    cache = _cache(w)
    key = (w.calendar.today, pt.n, ct.n)
    if cache.get("levels_key") != key:
        rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]
        signal = _signal(w, rows)[0]
        cr = club_rows(w, pt.cols["club_id"][rows])
        inside = cr >= 0
        total = np.bincount(cr[inside], signal[inside], minlength=ct.n)
        count = np.bincount(cr[inside], minlength=ct.n)
        free = float(signal[~inside].mean()) if (~inside).any() else 85.0
        cache["levels_key"], cache["levels"] = key, (np.where(count > 0, total / np.maximum(count, 1), free), free)
    return cache["levels"]


def _signal(w: World, rows: np.ndarray) -> tuple:
    """(the public signal, its error sd): what reports, numbers and reputation say about each player on their own."""
    pt = w.tables["persons"]
    so = SIGNAL_SD[0] + (SIGNAL_SD[1] - SIGNAL_SD[0]) * visibility(w, rows)
    return pt.cols["ability"][rows] + so * _z(w.seed ^ _SEED_PUBLIC, pt.id[rows]), so


def public(w: World, rows: np.ndarray) -> tuple:
    """(estimate, sd) of what is known to everybody."""
    pt = w.tables["persons"]
    rows = np.asarray(rows, dtype=np.int64)
    levels, free = _squad_levels(w)
    cr = club_rows(w, pt.cols["club_id"][rows])
    prior = np.where(cr >= 0, levels[np.maximum(cr, 0)], free) + PRIOR_OFFSET[np.searchsorted(PRIOR_AGES, ages(w, rows), "right")]
    signal, so = _signal(w, rows)
    k = PRIOR_SD ** 2 / (PRIOR_SD ** 2 + so ** 2)
    sd = np.sqrt(PRIOR_SD ** 2 * so ** 2 / (PRIOR_SD ** 2 + so ** 2))
    return np.clip(prior + k * (signal - prior), 10.0, 195.0), sd


def public_rating(w: World, rows: np.ndarray) -> np.ndarray:
    """The public rating 1-20 shown in lists."""
    return np.clip(np.rint(public(w, rows)[0] / 10.0), 1, 20).astype(np.int16)


# ------------------------------------------------------------------------------------------------------------ club evidence
def _index(w: World) -> dict:
    """{club id: {person id: [rows of the know table]}}."""
    cache = _cache(w)
    t = w.tables["know"]
    done, idx, stamp = cache.get("index") or (0, {}, None)
    if stamp != cache.get("generation", 0) or done > t.n:
        done, idx = 0, {}
    if done < t.n:
        clubs = t.cols["club_id"][done:t.n].tolist()
        persons = t.cols["person_id"][done:t.n].tolist()
        for i, (c, p) in enumerate(zip(clubs, persons), start=done):
            idx.setdefault(c, {}).setdefault(p, []).append(i)
    cache["index"] = (t.n, idx, cache.get("generation", 0))
    return idx


def studied(w: World, club_id: int) -> dict:
    """{person id: rows} of the players a club has observations of."""
    return _index(w).get(int(club_id), {})


def drift_per_year(age: np.ndarray) -> np.ndarray:
    """How quickly knowledge about a player of this age goes out of date (ability points per year)."""
    return np.select([age < 21, age < 24, age < 31], [14.0, 10.0, 5.0], 7.0)


def drift_per_year_array(age: np.ndarray) -> np.ndarray:
    return np.select([age < 21, age < 24, age < 31], [14.0, 10.0, 5.0], 7.0)


def evidence_var(w: World, rows_know: np.ndarray, age: np.ndarray) -> np.ndarray:
    """Variance of each observer's reading today (without the shared part)."""
    t = w.tables["know"]
    views = np.maximum(t.cols["views"][rows_know], 0.25)
    years = np.maximum(w.calendar.today - t.cols["last_day"][rows_know], 0) / 365.0
    return (t.cols["bias_sd"][rows_know] ** 2.0 + (NOISE_SD ** 2) * np.where(age < 19, 1.7, 1.0) / views
            + (drift_per_year(age) * years) ** 2)


def estimate(w: World, club_id: int, rows: np.ndarray) -> dict:
    """What a club believes about players: arrays ``mu, sd, pot, pot_sd, views`` in the order of ``rows``."""
    pt, t = w.tables["persons"], w.tables["know"]
    rows = np.asarray(rows, dtype=np.int64)
    n = len(rows)
    mu, sd = public(w, rows)
    precision = 1.0 / sd ** 2
    total = mu * precision
    age = ages(w, rows)
    pot_total, pot_precision, views = np.zeros(n), np.zeros(n), np.zeros(n)
    known = studied(w, club_id) if club_id else {}
    if known:
        at, ev = [], []
        for i, pid in enumerate(pt.id[rows].tolist()):
            for r in known.get(pid, ()):
                at.append(i)
                ev.append(r)
        if at:
            at, ev = np.array(at), np.array(ev)
            var = evidence_var(w, ev, age[at])
            np.add.at(precision, at, 1.0 / var)
            np.add.at(total, at, t.cols["level"][ev] / var)
            np.add.at(pot_total, at, t.cols["pot"][ev] / var)
            np.add.at(pot_precision, at, 1.0 / var)
            np.add.at(views, at, t.cols["views"][ev])
    mu = total / precision
    var = 1.0 / precision
    var = var + np.where(views > 0, COMMON_SD ** 2 * np.clip(views / 4.0, 0, 1) * 0.5, 0.0)
    own = (pt.cols["club_id"][rows] == club_id) & (club_id != 0)
    if own.any():
        o = np.nonzero(own)[0]
        mu[o] = pt.cols["ability"][rows[o]] + TRAINING_SD * _z(w.seed ^ _SEED_PAIR ^ int(club_id), pt.id[rows[o]])
        var[o] = TRAINING_SD ** 2
    sd = np.sqrt(var)
    # potential: the age curve as a prior, then what observers saw; it can never be below the level itself
    room = np.clip(24.0 - age, 0.0, 8.0) * 4.0
    pot_prior, pot_prior_sd = mu + room, 6.0 + np.clip(25.0 - age, 0, 9) * 2.5
    weight = 1.0 / pot_prior_sd ** 2
    pot = (pot_prior * weight + pot_total) / (weight + pot_precision)
    pot_var = 1.0 / (weight + pot_precision)
    if own.any():
        o = np.nonzero(own)[0]
        true_room = pt.cols["potential"][rows[o]] + 2.0 * TRAINING_SD * _z(w.seed ^ _SEED_COMMON ^ int(club_id), pt.id[rows[o]])
        w_club = 1.0 / (6.0 + np.clip(25.0 - age[o], 0, 9) * 1.5) ** 2
        pot[o] = (pot_prior[o] * weight[o] + true_room * w_club) / (weight[o] + w_club)
        pot_var[o] = 1.0 / (weight[o] + w_club)
    pot_sd = np.where(room > 0, np.sqrt(pot_var), sd)
    return {"mu": np.clip(mu, 10.0, 195.0), "sd": sd, "pot": np.clip(np.maximum(pot, mu), 10.0, 200.0),
            "pot_sd": pot_sd, "views": views}


def perceived(w: World, club_id: int, rows: np.ndarray) -> np.ndarray:
    return estimate(w, club_id, rows)["mu"]


def bias_sd(skill, familiarity, age) -> np.ndarray:
    """Systematic error of one observer: his skill (1-20), how well he knows the country (0.75 home .. 1.4 unknown) and the
    player's age (the young are harder to read)."""
    agef = np.select([age < 19, age < 23, age < 28], [1.3, 1.1, 1.0], 0.9)
    return (15.0 - 0.5 * np.asarray(skill, dtype=np.float64)) * familiarity * agef


def observe(w: World, club_ids: np.ndarray, observers: np.ndarray, rows: np.ndarray, sd_bias: np.ndarray,
            quality: np.ndarray) -> None:
    """One observation each: ``observers[i]`` of ``club_ids[i]`` looks at ``rows[i]``. ``quality`` 0..1: a full match seen is 1,
    a player who hardly played gives little. A pair (observer, player) may appear once per call."""
    if not len(rows):
        return
    pt, t = w.tables["persons"], w.tables["know"]
    rng = w.rng.get("scouting")
    pid = pt.id[rows]
    age = ages(w, rows)
    quality = np.clip(np.asarray(quality, dtype=np.float64), 0.05, 1.0)
    pair = _z(w.seed ^ _SEED_PAIR, (np.asarray(observers, dtype=np.int64) * 1_000_003) ^ pid)
    common = COMMON_SD * _z(w.seed ^ _SEED_COMMON, pid)
    noise = NOISE_SD * np.where(age < 19, 1.3, 1.0) / np.sqrt(quality) * rng.standard_normal(len(rows))
    level = pt.cols["ability"][rows] + common + sd_bias * pair + noise
    pot = pt.cols["potential"][rows] + common + 1.6 * sd_bias * pair + 1.3 * noise
    idx = _index(w)
    old = np.full(len(rows), -1, dtype=np.int64)
    for i, (c, o, p) in enumerate(zip(np.asarray(club_ids).tolist(), np.asarray(observers).tolist(), pid.tolist())):
        for r in idx.get(c, {}).get(p, ()):
            if t.cols["observer"][r] == o:
                old[i] = r
                break
    seen = old >= 0
    if seen.any():
        r = old[seen]
        keep = t.cols["views"][r] * np.exp(-(w.calendar.today - t.cols["last_day"][r]) / MEMORY_DAYS)
        q = quality[seen]
        t.cols["level"][r] = (t.cols["level"][r] * keep + level[seen] * q) / (keep + q)
        t.cols["pot"][r] = (t.cols["pot"][r] * keep + pot[seen] * q) / (keep + q)
        t.cols["views"][r] = keep + q
        t.cols["bias_sd"][r] = sd_bias[seen]
        t.cols["looks"][r] = np.minimum(t.cols["looks"][r] + 1, 9999)
        t.cols["last_day"][r] = w.calendar.today
    new = ~seen
    if new.any():
        t.append(w.ids.allocate_many(Kind.RECORD, int(new.sum())), club_id=np.asarray(club_ids)[new], person_id=pid[new],
                 observer=np.asarray(observers)[new], views=quality[new], looks=1, level=level[new], pot=pot[new],
                 bias_sd=sd_bias[new], last_day=np.full(int(new.sum()), w.calendar.today))


def forget(w: World) -> None:
    """Yearly: readings older than three years go, and a club keeps at most ``MAX_PER_CLUB`` (the freshest)."""
    t = w.tables["know"]
    if not t.n:
        return
    club, last = t.col("club_id"), t.col("last_day")
    order = np.lexsort((-last, club))
    _ids, start, count = np.unique(club[order], return_index=True, return_counts=True)
    rank = np.arange(t.n) - np.repeat(start, count)
    drop = np.zeros(t.n, dtype=bool)
    drop[order] = rank >= MAX_PER_CLUB
    drop |= last < w.calendar.today - FORGET_DAYS
    if drop.any():
        from . import archive
        archive._drop(t, drop)
        cache = _cache(w)
        cache["generation"] = cache.get("generation", 0) + 1


# ------------------------------------------------------------------------------------------------------------------ networks
def assoc_of(w: World, rows: np.ndarray) -> np.ndarray:
    """The country whose football a player is seen in: his club's, else his own."""
    pt, ct = w.tables["persons"], w.tables["clubs"]
    cr = club_rows(w, pt.cols["club_id"][rows])
    return np.where(cr >= 0, ct.cols["assoc_id"][np.maximum(cr, 0)], pt.cols["nation_assoc"][rows])


def network(w: World, club_id: int) -> dict:
    """{association id: 0..1}: where a club has eyes. It is derived from what really happened: the players it has, the people
    it employs and where they have worked, the moves it has made and the players it has watched. Nothing is assigned for good:
    links appear with work there and fade when the observations are forgotten."""
    cache = _cache(w).setdefault("network", {})
    club_id = int(club_id)
    if club_id in cache:
        return cache[club_id]
    pt, ct = w.tables["persons"], w.tables["clubs"]
    weight: dict = {}

    def add(assoc: int, x: float) -> None:
        if assoc:
            weight[assoc] = weight.get(assoc, 0.0) + x

    squad, staff_of, moves = _club_index(w)
    for a in squad.get(club_id, ()):
        add(a, 1.0)
    for a in staff_of.get(club_id, ()):
        add(a, 3.0)
    for a in moves.get(club_id, ()):
        add(a, 1.0)
    seen = [p for p in studied(w, club_id) if pt.has(p)]
    if seen:
        for a in assoc_of(w, np.array([pt.row(p) for p in seen])).tolist():
            add(int(a), 0.2)
    out = {a: min(1.0, x / 8.0) for a, x in weight.items()}
    if ct.has(club_id):
        out[int(ct.cols["assoc_id"][ct.row(club_id)])] = 1.0
    cache[club_id] = out
    return out


def _club_index(w: World) -> tuple:
    """Per day: ({club: countries of its players}, {club: countries of its staff and of their former clubs},
    {club: countries it has signed players from})."""
    cache = _cache(w)
    if "club_index" in cache:
        return cache["club_index"]
    pt, ct, jobs, tr = (w.tables[k] for k in ("persons", "clubs", "staff_jobs", "transfers"))
    squad: dict = {}
    staff_of: dict = {}
    moves: dict = {}
    m = (pt.col("status") == ACTIVE) & (pt.col("club_id") != 0)
    for c, n, role in zip(pt.col("club_id")[m].tolist(), pt.col("nation_assoc")[m].tolist(), pt.col("role")[m].tolist()):
        (squad if role == ROLE_PLAYER else staff_of).setdefault(c, []).append(n)
    club_assoc = dict(zip(ct.ids().tolist(), ct.col("assoc_id").tolist()))
    if jobs.n:
        worked: dict = {}
        for p, c in zip(jobs.col("person_id").tolist(), jobs.col("club_id").tolist()):
            worked.setdefault(p, []).append(club_assoc.get(c, 0))
        now = (jobs.col("end") == 0) & (jobs.col("club_id") != 0)
        for p, c in zip(jobs.col("person_id")[now].tolist(), jobs.col("club_id")[now].tolist()):
            staff_of.setdefault(c, []).extend(worked.get(p, []))
    if tr.n:
        for f, t in zip(tr.col("from_club").tolist(), tr.col("to_club").tolist()):
            if f and t:
                moves.setdefault(t, []).append(club_assoc.get(f, 0))
    cache["club_index"] = (squad, staff_of, moves)
    return cache["club_index"]


def confederations(w: World) -> dict:
    cache = _cache(w)
    if "confeds" not in cache:
        at = w.tables["assocs"]
        cache["confeds"] = dict(zip(at.ids().tolist(), at.col("confed_id").tolist()))
    return cache["confeds"]


def familiarity(w: World, club_id: int, rows: np.ndarray, personal: set | None = None) -> np.ndarray:
    """0.75 (knows that football well) .. 1.35 (never looked at it) for each player. ``personal``: countries a particular
    observer knows from his own life and career."""
    confeds, net = confederations(w), network(w, club_id)
    ct = w.tables["clubs"]
    home = confeds.get(int(ct.cols["assoc_id"][ct.row(club_id)])) if ct.has(club_id) else None
    out = []
    for a in assoc_of(w, rows).tolist():
        base = 1.0 if confeds.get(a) == home else 1.35
        strength = 1.0 if personal and a in personal else net.get(a, 0.0)
        out.append(base - strength * (base - 0.75))
    return np.array(out)


def convert_legacy(w: World) -> None:
    """Saves made before schema 16 kept scouting reports in the career: they become observations."""
    c = w.meta.get("career")
    old = c.pop("know", None) if c else None
    if not old or not c.get("club_id"):
        return
    pt, t = w.tables["persons"], w.tables["know"]
    club = int(c["club_id"])
    for pid, k in old.items():
        if not pt.has(int(pid)):
            continue
        for scout, rep in k.get("reports", {}).items():
            level = 5.0 * (float(rep["lo"]) + float(rep["hi"]))          # 1-20 range -> ability points
            pot = 5.0 * (float(rep["plo"]) + float(rep["phi"]))
            t.append(w.ids.allocate_many(Kind.RECORD, 1), club_id=club, person_id=int(pid), observer=int(scout),
                     views=float(rep["views"]), looks=int(rep["views"]), level=level, pot=pot, bias_sd=max(4.0, float(rep.get("sd", 10.0))),
                     last_day=int(rep["day"]))
