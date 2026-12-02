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

from .. import regulations
from ..calendar import ymd_to_day
from ..ids import Kind

ORIGIN_CLUB = "registry:regulations_v%d"
ORIGIN_SQUAD = "synthetic:registry-squad"
SQUAD = 20
REPUTATION = 30          # approximation (no data); labelled in provenance


def add_registered_clubs(world, cat, reg: dict | None = None, existing_names: dict | None = None) -> list:
    """Insert missing registered clubs into the catalog. Returns coverage records (one per club added, plus 'present'
    records for clubs already supplied by real data)."""
    reg = reg or regulations.load()
    out: list = []
    code_id = {r[1]: r[0] for r in cat.conn.execute("SELECT id, code FROM associations")}
    have = {(r[0], r[1].lower()) for r in cat.conn.execute("SELECT assoc_id, name FROM clubs")}
    rng = world.rng.get("worldgen")
    today = world.calendar.today
    from .generator import _names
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
        comp = next((d[0] for d in divs if want is not None and d[1] == want), None)
        if comp is not None:
            status, note = "placed", None
        else:
            status = "incomplete_coverage"
            note = (f"pyramid division not available in the dataset (host {c.get('pyramid_owner')} has tiers {[d[1] for d in divs]}; "
                    f"required: {c.get('division_hint') or 'unknown - needs a source'}); club exists, registered with {code}, "
                    f"plays only the national cup until its division is added")
        k = int(world.ids.allocate(Kind.CLUB))
        club_rows.append((k, aid, comp, c["name"], REPUTATION, ORIGIN_CLUB % reg["version"]))
        prov.append((k, "*", ORIGIN_CLUB % reg["version"], f"day:{today}", "project-data", 0.7, "club list: UEFA national association page; reputation is an approximation"))
        names = _names(rng, SQUAD + 1, ())
        for i in range(SQUAD):
            pid = int(world.ids.allocate(Kind.PERSON))
            age = float(np.clip(rng.normal(25.5, 4.6), 16, 38))
            birth = int(today - int(age * 365.25) - int(rng.integers(0, 365)))
            nat = aid if rng.random() < 0.8 else (host or aid)
            pos = ("GK", "DEF", "DEF", "DEF", "DEF", "MID", "MID", "MID", "MID", "FWD", "FWD")[i % 11] if i < 11 else ("DEF", "MID", "FWD", "MID", "DEF", "GK", "FWD", "MID", "DEF")[i - 11]
            persons.append((pid, names[i], birth, nat, "player", pos, k, ORIGIN_SQUAD))
            prov.append((pid, "*", ORIGIN_SQUAD, f"day:{today}", "generated-internal", 1.0, "squad of a registered club absent from the real dataset"))
        mid = int(world.ids.allocate(Kind.PERSON))
        persons.append((mid, names[SQUAD], int(today - 48 * 365), aid, "staff", "manager", k, "synthetic:manager"))
        prov.append((mid, "*", "synthetic:manager", f"day:{today}", "generated-internal", 1.0, "no real manager data"))
        out.append({"club": c["name"], "club_id": k, "assoc": code, "pyramid_owner": c.get("pyramid_owner"), "status": status, "note": note,
                    "source": "regulations_v%d (UEFA national association page)" % reg["version"], "squad": "synthetic"})
    if club_rows:
        cat.insert_clubs(club_rows)
        cat.insert_persons(persons)
        cat.insert_provenance(prov)
    return out
