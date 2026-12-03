"""Clubs that the regulations say exist for an association although the real dataset does not contain them.

Example: Liechtenstein has no national league, but seven registered clubs that play in the Swiss pyramid and in the
Liechtenstein Cup. Three concepts are kept apart:
* registration  - ``clubs.assoc_id`` (LIE)
* pyramid       - ``clubs.comp_id`` (a Swiss division, or 0 when that division is not available in the data)
* qualification - decided in ``continental`` from registration + regulations

If the host pyramid lacks the division, the club is created anyway and reported as INCOMPLETE COVERAGE (never silently
dropped, never placed in a wrong division). Club names come from the regulations file (source-labelled); squads are
synthetic and labelled ``synthetic:registry-squad`` because the real dataset has no players for these clubs.
"""
from __future__ import annotations

import numpy as np

from .openfootball import core as _core
from .openfootball import norm as _n

from .. import regulations
from ..calendar import ymd_to_day
from ..ids import Kind

ORIGIN_CLUB = "registry:regulations_v%d"
ORIGIN_SQUAD = "synthetic:registry-squad"
SQUAD = 20
REPUTATION = 30          # approximation (no data); labelled in provenance


def make_squad(world, rng, club_id: int, assoc_id: int, host_assoc_id: int, today: int, persons: list, prov: list, origin: str, note: str) -> None:
    """Append a labelled synthetic squad (SQUAD players + manager) of a REAL club whose real squad is unknown."""
    from .generator import _names
    names = _names(rng, SQUAD + 1, ())
    for i in range(SQUAD):
        pid = int(world.ids.allocate(Kind.PERSON))
        age = float(np.clip(rng.normal(25.5, 4.6), 16, 38))
        birth = int(today - int(age * 365.25) - int(rng.integers(0, 365)))
        nat = assoc_id if rng.random() < 0.8 else host_assoc_id
        pos = ("GK", "DEF", "DEF", "DEF", "DEF", "MID", "MID", "MID", "MID", "FWD", "FWD")[i % 11] if i < 11 else ("DEF", "MID", "FWD", "MID", "DEF", "GK", "FWD", "MID", "DEF")[i - 11]
        persons.append((pid, names[i], birth, nat, "player", pos, club_id, origin))
        prov.append((pid, "*", origin, f"day:{today}", "generated-internal", 1.0, note))
    mid = int(world.ids.allocate(Kind.PERSON))
    persons.append((mid, names[SQUAD], int(today - 48 * 365), assoc_id, "staff", "manager", club_id, "synthetic:manager"))
    prov.append((mid, "*", "synthetic:manager", f"day:{today}", "generated-internal", 1.0, "no real manager data"))


def add_registered_clubs(world, cat, reg: dict | None = None, placements: dict | None = None) -> list:
    """Insert missing registered clubs into the catalog. Returns coverage records (one per club added, plus 'present'
    records for clubs already supplied by real data)."""
    reg = reg or regulations.load()
    out: list = []
    code_id = {r[1]: r[0] for r in cat.conn.execute("SELECT id, code FROM associations")}
    have = {(r[0], r[1].lower()) for r in cat.conn.execute("SELECT assoc_id, name FROM clubs")}
    rng = world.rng.get("worldgen")
    today = world.calendar.today
    club_rows, persons, prov = [], [], []
    for code, c in regulations.registered_clubs(reg):
        aid = code_id.get(code)
        if aid is None:
            continue
        if (aid, c["name"].lower()) in have:
            out.append({"club": c["name"], "assoc": code, "status": "present_in_data"})
            continue
        host = code_id.get(c.get("pyramid_owner") or code)
        divs = cat.conn.execute("SELECT id, tier FROM competitions WHERE assoc_id = ? AND kind = 'league' ORDER BY tier", (host,)).fetchall() if host else []
        want = c.get("pyramid_tier")
        pl = (placements or {}).get(_n(c["name"]))          # (host code, tier) found in imported league data
        if pl is not None and pl[0] == c.get("pyramid_owner"):
            want = pl[1]
        comp = next((d[0] for d in divs if want is not None and d[1] == want), None)
        if comp is not None:
            status, note = "placed", (f"division from imported league data ({pl[0]} tier {pl[1]})" if pl else None)
        else:
            status = "incomplete_coverage"
            note = (f"pyramid division not available in the dataset (host {c.get('pyramid_owner')} has tiers {[d[1] for d in divs]}; "
                    f"required: {c.get('division_hint') or 'unknown - needs a source'}); club exists, registered with {code}, "
                    f"plays only the national cup until its division is added")
        k = int(world.ids.allocate(Kind.CLUB))
        club_rows.append((k, aid, comp, c["name"], REPUTATION, ORIGIN_CLUB % reg["version"]))
        prov.append((k, "*", ORIGIN_CLUB % reg["version"], f"day:{today}", "project-data", 0.7, "club list: UEFA national association page; reputation is an approximation"))
        make_squad(world, rng, k, aid, host or aid, today, persons, prov, ORIGIN_SQUAD, "squad of a registered club absent from the real dataset")
        out.append({"club": c["name"], "club_id": k, "assoc": code, "pyramid_owner": c.get("pyramid_owner"), "status": status, "note": note,
                    "source": "regulations_v%d (UEFA national association page)" % reg["version"], "squad": "synthetic"})
    if club_rows:
        cat.insert_clubs(club_rows)
        cat.insert_persons(persons)
        cat.insert_provenance(prov)
    return out


def apply_cross_pyramid_registration(cat, reg: dict | None = None) -> list:
    """Re-register clubs that the regulations say are registered with one association but play in another pyramid
    (e.g. Cardiff City: registered WAL, plays in ENG; Toronto FC: CAN, plays in USA; Wellington Phoenix: NZL, plays in AUS).
    The competition (pyramid) is untouched; only the registration association changes. Match: exact normalised name or
    'registered name + word' inside the HOST association's clubs; ambiguity or absence is REPORTED, never guessed."""
    reg = reg or regulations.load()
    code_id = {r[1]: r[0] for r in cat.conn.execute("SELECT id, code FROM associations")}
    out = []
    for reg_code, name, host_code in regulations.registered_cross_pyramid(reg):
        rid, hid = code_id.get(reg_code), code_id.get(host_code)
        if rid is None or hid is None:
            continue
        key = _n(name)
        cand = [(i, n) for i, n in cat.conn.execute("SELECT id, name FROM clubs WHERE assoc_id = ?", (hid,))
                if _core(n) == _core(name) or _n(n) == key or _n(n).startswith(key + " ")]
        if len(cand) == 1:
            with cat.conn:
                cat.conn.execute("UPDATE clubs SET assoc_id = ? WHERE id = ?", (rid, cand[0][0]))
            out.append({"club": cand[0][1], "club_id": cand[0][0], "registered_with": reg_code, "plays_in": host_code, "status": "re-registered"})
        else:
            out.append({"club": name, "registered_with": reg_code, "plays_in": host_code,
                        "status": "not_in_data" if not cand else "ambiguous", "candidates": [n for _, n in cand]})
    return out
