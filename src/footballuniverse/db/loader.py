"""Build a live ``World`` from a catalog (generated, legacy-imported or custom). Abilities are a documented placeholder
(club reputation + noise) until attribute derivation from real statistics is wired in."""
from __future__ import annotations

import numpy as np

from ..calendar import ymd_to_day
from ..ids import IdAllocator, Kind, kinds_of, seq_of
from ..persistence import new_world
from ..state import ACTIVE, ROLE_PLAYER, ROLE_STAFF
from .catalog import Catalog
from .structure import populate_structure

_GROUP_INDEX = {"GK": 0, "DEF": 1, "MID": 2, "FWD": 3}
# catalogs may hold a detailed position code (legacy engine: CB, DM, ST ...): every importer path maps through the same groups
# (2026-12-04: unmapped codes left ~19.8k players without a position; invariant 'players without a playing position')
from .realdata import _CODE_GROUP  # noqa: E402
_POS = {**{c: _GROUP_INDEX[g] for c, g in _CODE_GROUP.items()}, **_GROUP_INDEX}


def world_from_catalog(cat: Catalog, seed: int = 1, start_year: int = 2026, start_day: int | None = None):
    w = new_world(seed, start_day or ymd_to_day(start_year, 7, 1))
    rng = w.rng.get("worldgen")
    today = w.calendar.today
    clubs = cat.conn.execute("SELECT id, assoc_id, name, reputation, competition_id, origin FROM clubs ORDER BY id").fetchall()
    birth_est = {r[0] for r in cat.conn.execute("SELECT person_id FROM person_extra WHERE birth_estimated = 1")}
    est = {r[0]: (r[1], r[2]) for r in cat.conn.execute("SELECT person_id, ability_est, potential_est FROM person_extra WHERE ability_est IS NOT NULL")}
    persons = cat.conn.execute("SELECT id, name, birth_day, nation_assoc_id, role, position, club_id, origin FROM persons ORDER BY id").fetchall()
    ids = [r[0] for r in clubs] + [r[0] for r in persons]
    counters: dict = {}
    for tbl in ("confederations", "associations", "competitions"):
        ids += [r[0] for r in cat.conn.execute(f"SELECT id FROM {tbl}")]
    for i in ids:
        k = int(i) >> 48
        counters[k] = max(counters.get(k, 0), seq_of(i) + 1)
    w.ids = IdAllocator(counters)
    if clubs:
        cid = np.array([r[0] for r in clubs], dtype=np.int64)
        rep = np.array([r[3] for r in clubs], dtype=np.int64)
        w.tables["clubs"].append(cid, assoc_id=np.array([r[1] for r in clubs], dtype=np.int64), balance=rep * 150_000,
                                 reputation=rep, founded_day=today - 365 * 60, alive=1,
                                 comp_id=np.array([r[4] or 0 for r in clubs], dtype=np.int64), name=[r[2] for r in clubs],
                                 origin=np.array([0 if str(r[5]).startswith("synthetic") else 1 for r in clubs], dtype=np.int8))
    if persons:
        pid = np.array([r[0] for r in persons], dtype=np.int64)
        club_rep = {r[0]: r[3] for r in clubs}
        base = np.array([club_rep.get(r[6], 40) for r in persons], dtype=np.float64) * 1.3 + 20
        ab = np.clip(base + rng.normal(0, 14, len(persons)), 10, 195).astype(np.int16)
        pot = ab + 5
        for i, r in enumerate(persons):
            if r[0] in est:
                ab[i], pot[i] = est[r[0]]
        w.tables["persons"].append(
            pid, birth_day=np.array([r[2] for r in persons], dtype=np.int32), ability=ab, potential=pot,
            club_id=np.array([r[6] or 0 for r in persons], dtype=np.int64), status=ACTIVE, created_day=today,
            retired_day=0, nation_assoc=np.array([r[3] or 0 for r in persons], dtype=np.int64),
            role=np.array([ROLE_STAFF if r[4] == "staff" else ROLE_PLAYER for r in persons], dtype=np.int8),
            position=np.array([_POS.get(r[5], 4) for r in persons], dtype=np.int8),
            staff_role=np.array([1 if r[4] == "staff" else 0 for r in persons], dtype=np.int8), name=[r[1] for r in persons],
            origin=np.array([0 if str(r[7]).startswith("synthetic") else (2 if r[0] in birth_est else 1) for r in persons], dtype=np.int8))
    cz = cat.conn.execute("SELECT person_id, assoc_id FROM citizenships WHERE rank > 0").fetchall()
    if cz:                                   # additional citizenships reported by the provider (basis 4)
        from ..ids import Kind
        w.tables["citizen"].append(w.ids.allocate_many(Kind.RECORD, len(cz)), person_id=np.array([r[0] for r in cz], dtype=np.int64),
                                   assoc_id=np.array([r[1] for r in cz], dtype=np.int64), basis=4, since=today)
    populate_structure(w, cat)
    w.log_event("WorldLoadedFromCatalog", {"clubs": len(clubs), "persons": len(persons)})
    srcs = sorted({r[0] for r in cat.conn.execute("SELECT DISTINCT origin FROM persons")})
    w.meta["data_origin"] = "synthetic" if srcs and all(x.startswith("synthetic") for x in srcs) else "imported:" + ",".join(srcs)
    w.meta["generator"] = {"name": "catalog-loader", "seed": seed}
    return w
