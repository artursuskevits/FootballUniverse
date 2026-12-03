"""World creation modes: synthetic, hybrid (real data + synthetic filling of uncovered countries) and real (only what the
real dataset actually covers). Real modes are offered only when the local legacy dataset is present."""
from __future__ import annotations

from ..calendar import ymd_to_day
from ..persistence import new_world
from . import openfootball, realdata, registry, wikidata
from .. import regulations
from .catalog import Catalog
from .generator import SCALES, generate_world
from .importers import insert_reference
from .loader import world_from_catalog

MODES = ("synthetic", "hybrid", "real")


def available_modes(legacy_dir=None) -> list:
    return list(MODES) if realdata.available(legacy_dir) else ["synthetic"]


def create_world(mode: str = "synthetic", scale: str = "small", seed: int = 1, legacy_dir=None, start_year: int = 2026):
    """Returns ``(world, catalog, report)``. ``scale`` only sizes the synthetic part (ignored for ``real``)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if mode == "synthetic":
        w, cat = generate_world(scale, seed=seed, start_year=start_year)
        return w, cat, {"mode": mode}
    if not realdata.available(legacy_dir):
        raise FileNotFoundError("real dataset not available (set FU_LEGACY_DATA or pass legacy_dir)")
    legacy = realdata.load_legacy(legacy_dir)
    if mode == "hybrid":
        of_codes = openfootball.covered_codes() if openfootball.available() else set()
        gw, cat = generate_world(scale, seed=seed, start_year=start_year, exclude_assoc_codes=set(realdata.real_country_codes(legacy)) | of_codes | wikidata.covered_codes() | regulations.codes_without_national_league())
        ids_world = gw                                   # keeps allocating ids after the synthetic entities
    else:
        ids_world = new_world(seed, ymd_to_day(start_year, 7, 1))
        cat = Catalog(":memory:")
        insert_reference(ids_world, cat)
    rep = realdata.import_real(ids_world, cat, legacy)
    of_rep = None
    placements = {}
    if openfootball.available():
        reg_names = {openfootball.norm(c["name"]) for _, c in regulations.registered_clubs()}
        of_rep = openfootball.import_into_catalog(ids_world, cat, registry_names=reg_names)
        placements = of_rep.registry_placed
    wd_rep = wikidata.import_into_catalog(ids_world, cat)               # cached country files only: offline
    xreg = registry.apply_cross_pyramid_registration(cat)
    coverage = registry.add_registered_clubs(ids_world, cat, placements=placements)      # registered clubs absent from the dataset (e.g. Liechtenstein)
    w = world_from_catalog(cat, seed=seed, start_year=start_year)
    n_real = int(cat.scalar("SELECT COUNT(*) FROM persons WHERE origin NOT LIKE 'synthetic%'"))
    n_syn = int(cat.scalar("SELECT COUNT(*) FROM persons WHERE origin LIKE 'synthetic%'"))
    w.meta["data_origin"] = mode
    w.meta["club_registry_coverage"] = coverage
    w.meta["openfootball"] = of_rep.as_dict() if of_rep else None
    w.meta["wikidata"] = wd_rep.as_dict()
    w.meta["cross_pyramid_registration"] = xreg
    w.meta["real_data"] = {"source": realdata.SOURCE, "license": realdata.LICENSE, "players": rep.players, "clubs": rep.clubs,
                           "leagues": rep.leagues, "ability": "estimated from market value + competition strength (no match stats)",
                           "managers": "synthetic (no real manager data)", "synthetic_persons": n_syn, "real_persons": n_real,
                           "legacy_report": legacy.report, "import_report": rep.as_dict()}
    w.meta["generator"] = {"name": f"real-{mode}", "seed": seed, "scale": scale if mode == "hybrid" else None}
    return w, cat, {"mode": mode, "legacy": legacy.report, "import": rep.as_dict(), "club_registry_coverage": coverage, "openfootball": of_rep.as_dict() if of_rep else None, "wikidata": wd_rep.as_dict(), "cross_pyramid_registration": xreg, "persons_real": n_real, "persons_synthetic": n_syn}
