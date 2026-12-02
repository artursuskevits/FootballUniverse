"""Copy the competition structure (confederations, associations, competitions) from a catalog into the live World."""
from __future__ import annotations

import numpy as np

from .. import calendars
from ..state import World

KIND_CODE = {"league": 0, "cup": 1, "continental": 2, "international": 3}


def populate_structure(w: World, cat) -> None:
    t = w.tables
    confs = cat.conn.execute("SELECT id, code, name FROM confederations ORDER BY id").fetchall()
    t["confeds"].append(np.array([r[0] for r in confs], dtype=np.int64), code=[r[1] for r in confs], name=[r[2] for r in confs])
    code_of = {r[0]: r[1] for r in confs}
    rows = cat.conn.execute("SELECT id, confed_id, code, name, strength FROM associations ORDER BY id").fetchall()
    months = [calendars.season_start_month(r[2], code_of[r[1]]) for r in rows]
    offs = [calendars.start_offset_days(r[2]) for r in rows]
    nxt = [calendars.next_start_on_or_after(w.calendar.today, m, o)[0] for m, o in zip(months, offs)]
    t["assocs"].append(np.array([r[0] for r in rows], dtype=np.int64), confed_id=np.array([r[1] for r in rows]),
                       strength=np.array([r[4] for r in rows], dtype=np.float32), start_month=np.array(months),
                       start_offset=np.array(offs), next_start=np.array(nxt), season_year=0, state=0, season_end=0,
                       code=[r[2] for r in rows], name=[r[3] for r in rows])
    comps = cat.conn.execute("SELECT id, assoc_id, confed_id, name, kind, tier, strength, origin FROM competitions ORDER BY id").fetchall()
    if comps:
        t["comps"].append(np.array([r[0] for r in comps], dtype=np.int64),
                          assoc_id=np.array([r[1] or 0 for r in comps], dtype=np.int64),
                          confed_id=np.array([r[2] or 0 for r in comps], dtype=np.int64),
                          tier=np.array([r[5] for r in comps]), kind=np.array([KIND_CODE[r[4]] for r in comps]),
                          strength=np.array([r[6] for r in comps], dtype=np.float32), name=[r[3] for r in comps],
                          origin=np.array([0 if str(r[7]).startswith("synthetic") else 1 for r in comps], dtype=np.int8))
