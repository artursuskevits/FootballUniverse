"""Deterministic synthetic world generator covering all 211 associations / 6 confederations at several scales.

Synthetic data is a development and testing substitute, NOT a replacement for a real-world database. Every record
carries provenance ``synthetic:v1``. Avoids the Phase 0.5 shortcuts: no market cap, reputations are not static
constants (they are generated from association strength + tier and evolve in later phases), no fixed formations.
"""
from __future__ import annotations

import math

import numpy as np

from .. import progress
from ..calendar import ymd_to_day
from ..ids import Kind
from ..persistence import new_world
from ..state import ACTIVE, ROLE_PLAYER, ROLE_STAFF, World
from . import refdata
from .catalog import Catalog
from .structure import populate_structure

SYNTH_SOURCE = "synthetic:v1"

# scale -> (total clubs, players per club)
SCALES = {
    "tiny": (422, 16),         # 2 clubs per association, quick tests
    "small": (1_200, 20),
    "medium": (8_000, 25),     # ~200k players
    "large": (12_000, 28),     # ~336k players
}

_SYL = ["ba", "be", "bi", "bo", "ca", "co", "da", "de", "di", "do", "fa", "fe", "ga", "go", "ha", "he", "ja", "jo",
        "ka", "ke", "ki", "ko", "la", "le", "li", "lo", "ma", "me", "mi", "mo", "na", "ne", "ni", "no", "pa", "pe",
        "ra", "re", "ri", "ro", "sa", "se", "si", "so", "ta", "te", "ti", "to", "va", "ve", "vi", "za", "ze", "zo",
        "an", "en", "in", "on", "ar", "er", "or", "el", "al", "ov", "ek", "ik"]


def _names(rng, n: int, parts: tuple) -> list:
    out = []
    a = rng.integers(0, len(_SYL), (n, 6))
    for r in a.tolist():
        out.append(f"{(_SYL[r[0]] + _SYL[r[1]]).capitalize()} {(_SYL[r[2]] + _SYL[r[3]] + _SYL[r[4]]).capitalize()}")
    return out


MAX_TABLE = 36                       # upper bound; the real bound is the association's own calendar (max_table)


def max_table(fifa_code: str, confed: str, start_year: int) -> int:
    """Largest single table whose double round robin fits this association's season window in each of the first four seasons
    (a whole cycle of national-team tournaments): own start month and offset, FIFA windows and the finals
    tournaments of its own confederation (nations.blackout_for, the scope a world uses), season-end cap included. Derived from the calendar, not a constant (D-058)."""
    from .. import nations, schedule
    from ..calendars import season_start_month, start_offset_days
    m, off = season_start_month(fifa_code, confed), start_offset_days(fifa_code)
    best = MAX_TABLE
    for y in range(start_year, start_year + 4):
        start = schedule.season_start_day(y, m, off)
        first, last = schedule.season_window(y, m, off, start)
        best = min(best, schedule.max_double_round_robin(first, last, m, blocked=nations.blackout_for(confed)))
    return best


def starting_reputation(x: float, soft: float = 80.0) -> float:
    """Unchanged up to ``soft``; above it the rest of the scale is approached and never piled up on."""
    return x if x <= soft else soft + (99.0 - soft) * (1.0 - math.exp(-(x - soft) / (99.0 - soft)))


def generate_world(scale: str = "tiny", seed: int = 1, catalog_path=":memory:", start_year: int = 2026,
                   total_clubs: int | None = None, squad: int | None = None,
                   exclude_assoc_codes: frozenset | set = frozenset(), start_day: int | None = None, min_league: int = 0) -> tuple:
    """Return ``(world, catalog)``. Ids in the world and catalog are identical.

    ``min_league``: when the number of clubs cannot give every association a league of at least this many, only the
    strongest associations of each confederation get one. All associations stay in the world (their players play abroad),
    so continental and national competitions work as before. 0 = every association gets a league, however small."""
    refdata.assert_reference_complete()
    tc, sq = SCALES[scale] if scale in SCALES else SCALES["tiny"]
    if total_clubs is not None:
        tc = total_clubs
    if squad is not None:
        sq = squad
    afull = refdata.associations_full()
    assocs = [(c, n, 'member') for c, _, n in afull]
    incl = np.array([code not in exclude_assoc_codes for _, code, _ in afull], dtype=bool)
    if tc < 2 * int(incl.sum()) and not min_league:
        raise ValueError(f"need at least {2 * int(incl.sum())} clubs to give every association a league")
    w = new_world(seed, start_day or ymd_to_day(start_year, 7, 1))
    rng = w.rng.get("worldgen")
    cat = Catalog(catalog_path)
    today = w.calendar.today
    stamp = f"day:{today}"

    progress.stage("associations")
    # --- confederations and associations (ids allocated in the fixed reference order)
    conf_ids = {code: int(w.ids.allocate(Kind.CONFEDERATION)) for code, _ in refdata.CONFEDERATIONS}
    cat.insert_confederations([(conf_ids[c], c, n) for c, n in refdata.CONFEDERATIONS])
    n_a = len(assocs)
    assoc_ids = w.ids.allocate_many(Kind.ASSOCIATION, n_a)
    conf_factor = {"UEFA": 1.0, "CONMEBOL": 0.95, "CONCACAF": 0.55, "CAF": 0.6, "AFC": 0.7, "OFC": 0.2}
    a_strength = np.clip(np.array([55 + 40 * conf_factor[c] * rng.random() ** 1.5 - 10 for c, _, _ in assocs]), 5, 95)
    cat.insert_associations([(int(assoc_ids[i]), conf_ids[assocs[i][0]], afull[i][1], assocs[i][1],
                              assocs[i][2], float(a_strength[i])) for i in range(n_a)])

    # --- clubs per association: everyone gets 2, the rest by (strength * lognormal) weight
    wgt = (a_strength / 50.0) ** 2 * rng.lognormal(0, 0.6, n_a) * incl
    active, floor = incl, 2
    if min_league and tc < min_league * int(incl.sum()):
        floor = min_league
        room = tc // (min_league + 2)                           # leagues the clubs can fill, with some to spare for the strong
        active = np.zeros(n_a, dtype=bool)
        for code, _ in refdata.CONFEDERATIONS:
            members = [i for i in range(n_a) if assocs[i][0] == code and incl[i]]
            take = min(len(members), max(4, int(round(room * len(members) / max(int(incl.sum()), 1)))))
            active[sorted(members, key=lambda i: (-wgt[i], i))[:take]] = True
    extra = tc - floor * int(active.sum())
    share = wgt * active / (wgt * active).sum() * extra
    n_clubs = floor * active.astype(np.int64) + np.floor(share).astype(np.int64)
    rem = tc - int(n_clubs.sum())
    order = np.argsort(-(share - np.floor(share)), kind="stable")
    n_clubs[order[:rem]] += 1
    assert int(n_clubs.sum()) == tc

    progress.stage("clubs_competitions")
    # --- competitions
    comp_rows, comp_by_assoc = [], {}
    for i in range(n_a):
        # up to 6 tiers of ~16; more tiers only where a table would otherwise exceed MAX_TABLE (the largest double round robin the
        # association's season window can schedule, max_table). 2026-12-04: synthetic 'large' made 51-club tables and hybrid
        # 'medium' (the whole synthetic size in the uncovered countries) a 72-club one -> ScheduleInfeasible on the first season
        cap = max_table(afull[i][1], afull[i][0], start_year) if n_clubs[i] > 16 else MAX_TABLE
        tiers = int(max(min(6, max(1, math.ceil(n_clubs[i] / 16))), math.ceil(n_clubs[i] / cap))) if n_clubs[i] else 0
        ids = []
        for t in range(1, tiers + 1):
            cid = int(w.ids.allocate(Kind.COMPETITION))
            comp_rows.append((cid, int(assoc_ids[i]), None, f"{assocs[i][1]} League Tier {t}", "league", t,
                              float(np.clip(a_strength[i] - 9 * (t - 1), 1, 100)), SYNTH_SOURCE))
            ids.append(cid)
        cup = int(w.ids.allocate(Kind.COMPETITION))
        comp_rows.append((cup, int(assoc_ids[i]), None, f"{assocs[i][1]} Cup", "cup", 1,
                          float(a_strength[i] * 0.9), SYNTH_SOURCE))
        comp_by_assoc[i] = ids
    for code, _ in refdata.CONFEDERATIONS:
        for k, nm in enumerate(("Champions Cup", "Second Cup"), start=1):
            cid = int(w.ids.allocate(Kind.COMPETITION))
            top = float(np.mean(a_strength[[j for j in range(n_a) if assocs[j][0] == code]]))
            comp_rows.append((cid, None, conf_ids[code], f"{code} {nm}", "continental", k, top + 8 - 6 * k, SYNTH_SOURCE))
    for nm in ("World Championship", "World Qualifiers"):
        cid = int(w.ids.allocate(Kind.COMPETITION))
        comp_rows.append((cid, None, None, nm, "international", 1, 90.0, SYNTH_SOURCE))
    cat.insert_competitions(comp_rows)

    # --- clubs
    club_ids_all = w.ids.allocate_many(Kind.CLUB, tc)
    club_assoc = np.repeat(np.arange(n_a), n_clubs)
    rep = np.empty(tc, dtype=np.int64)
    level = np.empty(tc, dtype=np.int64)
    club_comp = np.empty(tc, dtype=np.int64)
    pos = 0
    club_rows = []
    cnames = _names(rng, tc, ())
    for i in range(n_a):
        k = int(n_clubs[i])
        if k == 0:
            continue
        r = np.sort(a_strength[i] + rng.normal(0, 12, k))[::-1]
        tiers = comp_by_assoc[i]
        chunks = np.array_split(np.arange(k), len(tiers))
        for ti, ch in enumerate(chunks):
            for j in ch.tolist():
                club_comp[pos + j] = tiers[ti]
                # the squad is built on the level drawn; the name is eased towards the top instead of being cut off there,
                # where a whole group of clubs used to start at exactly 99 (nothing limits where a club can go later)
                level[pos + j] = int(np.clip(r[j] - 6 * ti, 1, 99))
                rep[pos + j] = int(np.clip(starting_reputation(r[j] - 6 * ti), 1, 99))
        pos += k
    seen_club = set()
    for c in range(tc):
        nm = f"{cnames[c].split()[1]} FC"
        key = (int(club_assoc[c]), nm)
        if key in seen_club:
            nm = f"{nm} {c + 1}"
        seen_club.add((int(club_assoc[c]), nm))
        club_rows.append((int(club_ids_all[c]), int(assoc_ids[club_assoc[c]]), int(club_comp[c]), nm, int(rep[c]), SYNTH_SOURCE))
    cat.insert_clubs(club_rows)
    w.tables["clubs"].append(club_ids_all, assoc_id=assoc_ids[club_assoc], balance=rep * 150_000, reputation=rep,
                             founded_day=today - 365 * 60, alive=1, comp_id=club_comp, name=[r[3] for r in club_rows])

    progress.stage("players")
    # --- players + one manager per club
    n_p = tc * sq
    pids = w.ids.allocate_many(Kind.PERSON, n_p)
    p_club_idx = np.repeat(np.arange(tc), sq)
    age = np.clip(rng.normal(25.5, 4.6, n_p), 16, 39)
    birth = (today - (age * 365.25).astype(np.int64) - rng.integers(0, 365, n_p)).astype(np.int64)
    base = level[p_club_idx] * 1.3 + 20
    ab = np.clip(base + rng.normal(0, 14, n_p), 10, 195).astype(np.int16)
    pot = np.clip(ab + np.clip((27 - age), 0, None) * rng.uniform(0, 4, n_p), ab, 200).astype(np.int16)
    posn = rng.choice(4, n_p, p=[0.10, 0.35, 0.35, 0.20]).astype(np.int8)
    local = rng.random(n_p) < 0.8
    foreign = rng.choice(n_a, n_p, p=wgt / wgt.sum())
    nation_idx = np.where(local, club_assoc[p_club_idx], foreign)
    pnames = _names(rng, n_p, ())
    pnames = _dedupe(pnames, birth, nation_idx)
    mids = w.ids.allocate_many(Kind.PERSON, tc)
    mage = np.clip(rng.normal(48, 7, tc), 32, 72)
    mbirth = (today - (mage * 365.25).astype(np.int64)).astype(np.int64)
    mnames = _dedupe(_names(rng, tc, ()), mbirth, club_assoc)

    pt = w.tables["persons"]
    pt.append(pids, birth_day=birth, ability=ab, potential=pot, club_id=club_ids_all[p_club_idx], status=ACTIVE,
              created_day=today, retired_day=0, nation_assoc=assoc_ids[nation_idx], role=ROLE_PLAYER, position=posn,
              name=pnames)
    pt.append(mids, birth_day=mbirth, ability=60, potential=60, club_id=club_ids_all, status=ACTIVE,
              created_day=today, retired_day=0, nation_assoc=assoc_ids[club_assoc], role=ROLE_STAFF, position=4, staff_role=1,
              name=mnames)
    pos_names = ("GK", "DEF", "MID", "FWD")
    prow = [(int(pids[i]), pnames[i], int(birth[i]), int(assoc_ids[nation_idx[i]]), "player", pos_names[posn[i]],
             int(club_ids_all[p_club_idx[i]]), SYNTH_SOURCE) for i in range(n_p)]
    prow += [(int(mids[i]), mnames[i], int(mbirth[i]), int(assoc_ids[club_assoc[i]]), "staff", "manager",
              int(club_ids_all[i]), SYNTH_SOURCE) for i in range(tc)]
    cat.insert_persons(prow)

    # --- provenance (record-level; per-field provenance arrives with real imports)
    ent = [int(x) for x in assoc_ids] + [r[0] for r in comp_rows] + [int(x) for x in club_ids_all] \
        + [int(x) for x in pids] + [int(x) for x in mids]
    cat.insert_provenance([(e, "*", SYNTH_SOURCE, stamp, "generated-internal", 1.0, f"seed={seed}") for e in ent])

    progress.stage("calendars")
    populate_structure(w, cat)
    w.log_event("WorldGenerated", {"scale": scale, "seed": seed, "associations": n_a, "clubs": tc, "persons": n_p + tc})
    w.meta["data_origin"] = "synthetic"
    w.meta["generator"] = {"name": "synthetic", "version": 1, "scale": scale, "seed": seed, "clubs": tc, "squad": sq}
    w.meta["provenance_summary"] = {SYNTH_SOURCE: {"entities": len(ent)}}
    return w, cat


def _dedupe(names: list, birth: np.ndarray, nation: np.ndarray) -> list:
    seen: dict = {}
    out = []
    for nm, b, n in zip(names, birth.tolist(), nation.tolist()):
        k = (nm, b, n)
        c = seen.get(k, 0)
        seen[k] = c + 1
        out.append(nm if c == 0 else f"{nm} {c + 1}")
    return out
