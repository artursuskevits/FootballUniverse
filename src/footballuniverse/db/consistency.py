"""Consistency between the SQLite catalog (who existed at world creation) and the live NumPy state."""
from __future__ import annotations

import numpy as np

from ..state import World
from .catalog import Catalog


def check_catalog_consistency(w: World, cat: Catalog) -> list:
    """Every catalog club/person must still exist in the world with the same identity fields (name, association, birth
    day, nation). Entities created later by the simulation (ids above the catalog maximum) are allowed. Nothing in the
    catalog may be missing from the world: entities are never deleted."""
    problems: list = []
    ct, pt = w.tables["clubs"], w.tables["persons"]
    rows = cat.conn.execute("SELECT id, assoc_id, name FROM clubs").fetchall()
    miss = [r[0] for r in rows if not ct.has(r[0])]
    if miss:
        problems.append(f"{len(miss)} catalog clubs missing in world")
    for cid, aid, name in rows:
        if ct.has(cid):
            r = ct.row(cid)
            if int(ct.cols["assoc_id"][r]) != aid or ct.str_cols["name"][r] != name:
                problems.append(f"club {cid} identity differs")
                break
    prow = cat.conn.execute("SELECT id, name, birth_day, nation_assoc_id FROM persons").fetchall()
    ids = np.array([r[0] for r in prow], dtype=np.int64)
    present = np.isin(ids, pt.ids())
    if not present.all():
        problems.append(f"{int((~present).sum())} catalog persons missing in world")
    bad = 0
    for pid, name, birth, nation in prow:
        if pt.has(pid):
            r = pt.row(pid)
            if pt.str_cols["name"][r] != name or int(pt.cols["birth_day"][r]) != birth or \
                    int(pt.cols["nation_assoc"][r]) != (nation or 0):
                bad += 1
    if bad:
        problems.append(f"{bad} persons with identity fields differing from catalog")
    # associations: world clubs must reference catalog associations
    aset = {r[0] for r in cat.conn.execute("SELECT id FROM associations")}
    if len(ct.cols["assoc_id"][:ct.n]) and not set(np.unique(ct.col("assoc_id")).tolist()) <= aset:
        problems.append("world clubs reference unknown associations")
    return problems
