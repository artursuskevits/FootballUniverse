"""World creation modes: synthetic, hybrid (real data + synthetic filling of uncovered countries) and real (only what the
real dataset actually covers). Real modes need SOME real data: the open sources (OpenFootball clones / cached Wikidata files) and/or
the private legacy Transfermarkt cache. Without the private cache the real modes are built from open data only (players come from
cached Wikipedia squads where available, otherwise labelled synthetic squads)."""
from __future__ import annotations

from .. import preplay, progress
from ..calendar import day_to_date, format_day, ymd_to_day
from ..persistence import new_world
from . import openfootball, realdata, registry, wikidata, wikisquads
from .. import regulations
from .catalog import Catalog
from .generator import SCALES, generate_world
from .importers import insert_reference
from .loader import world_from_catalog

MODES = ("synthetic", "hybrid", "real")


def open_data_available() -> bool:
    return openfootball.available() or bool(wikidata.covered_codes())


def available_modes(legacy_dir=None) -> list:
    return list(MODES) if (realdata.available(legacy_dir) or open_data_available()) else ["synthetic"]


def create_world(mode: str = "synthetic", scale: str = "small", seed: int = 1, legacy_dir=None, start_year: int = 2026,
                 start_day: int | None = None, play_elapsed: bool = True, min_league: int = 0):
    """Returns ``(world, catalog, report)``. ``scale`` only sizes the synthetic part (ignored for ``real``).
    ``start_day``: the world's first day (default 1 July of ``start_year``). Seasons already under way on that day are
    played up to it (``preplay``) unless ``play_elapsed`` is False."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    start_day = start_day or ymd_to_day(start_year, 7, 1)
    if not preplay.FIRST_START <= start_day <= preplay.LAST_START:
        raise ValueError(f"start date must be between {format_day(preplay.FIRST_START)} and {format_day(preplay.LAST_START)}")
    start_year = day_to_date(start_day).year
    if mode == "synthetic":
        w, cat = generate_world(scale, seed=seed, start_year=start_year, start_day=start_day, min_league=min_league)
        rep = {"mode": mode}
        if play_elapsed:
            rep["preseason"] = preplay.run(w)
        return w, cat, rep
    progress.stage("read_database")
    if realdata.available(legacy_dir):
        legacy = realdata.load_legacy(legacy_dir)
    elif open_data_available():
        legacy = realdata.LegacyData([], [], [], {"available": False, "note": "private Transfermarkt cache absent: open data only"})
    else:
        raise FileNotFoundError("no real data available: run `python -m footballuniverse.db.datasetup fetch` (open data) or set FU_LEGACY_DATA")
    progress.stage("associations")
    if mode == "hybrid":
        of_codes = openfootball.covered_codes() if openfootball.available() else set()
        gw, cat = generate_world(scale, seed=seed, start_year=start_year, start_day=start_day, exclude_assoc_codes=set(realdata.real_country_codes(legacy)) | of_codes | wikidata.covered_codes() | regulations.codes_without_national_league())
        ids_world = gw                                   # keeps allocating ids after the synthetic entities
    else:
        ids_world = new_world(seed, start_day)
        cat = Catalog(":memory:")
        insert_reference(ids_world, cat)
    progress.stage("base_players")
    rep = realdata.import_real(ids_world, cat, legacy)
    progress.stage("open_data")
    of_rep = None
    placements = {}
    if openfootball.available():
        reg_names = {openfootball.norm(c["name"]) for _, c in regulations.registered_clubs()}
        of_rep = openfootball.import_into_catalog(ids_world, cat, registry_names=reg_names)
        placements = of_rep.registry_placed
    wd_rep = wikidata.import_into_catalog(ids_world, cat)               # cached country files only: offline
    from . import tm_global
    tm_ids = tm_global.attach_ids(cat, tm_global.load_crosswalk())       # Transfermarkt ids via Wikidata P7223 (cached crosswalk; never by name)
    ws_rep = wikisquads.upgrade_synthetic_squads(ids_world, cat)        # real squads (Wikipedia template @ world start + Wikidata facts) where cached
    from . import tm_world
    progress.stage("snapshot_check")
    layer = tm_world.Layer.pinned()                                      # Transfermarkt live layer, pinned snapshot only (D-051)
    progress.stage("clubs_players")
    tmw_rep = tm_world.import_into_catalog(ids_world, cat, layer)
    xreg = registry.apply_cross_pyramid_registration(cat)
    coverage = registry.add_registered_clubs(ids_world, cat, placements=placements)      # registered clubs absent from the dataset (e.g. Liechtenstein)
    from . import season_update
    updated = season_update.apply(cat, start_year)                                       # promotions and relegations up to the start season
    progress.stage("build_world")
    w = world_from_catalog(cat, seed=seed, start_year=start_year, start_day=start_day)
    n_real = int(cat.scalar("SELECT COUNT(*) FROM persons WHERE origin NOT LIKE 'synthetic%'"))
    n_syn = int(cat.scalar("SELECT COUNT(*) FROM persons WHERE origin LIKE 'synthetic%'"))
    w.meta["data_origin"] = mode
    w.meta["club_registry_coverage"] = coverage
    w.meta["openfootball"] = of_rep.as_dict() if of_rep else None
    w.meta["wikidata"] = wd_rep.as_dict()
    w.meta["wikipedia_squads"] = ws_rep
    w.meta["transfermarkt_ids"] = tm_ids
    w.meta["transfermarkt_live"] = tmw_rep
    w.meta["cross_pyramid_registration"] = xreg
    w.meta["season_update"] = updated
    w.meta["real_data"] = {"source": realdata.SOURCE, "license": realdata.LICENSE, "players": rep.players, "clubs": rep.clubs,
                           "leagues": rep.leagues, "ability": "estimated from market value + competition strength (no match stats)",
                           "managers": "synthetic (no real manager data)", "synthetic_persons": n_syn, "real_persons": n_real,
                           "legacy_report": legacy.report, "import_report": rep.as_dict()}
    w.meta["generator"] = {"name": f"real-{mode}", "seed": seed, "scale": scale if mode == "hybrid" else None}
    wikidata.apply_world_extras(w, wd_rep)
    tm_world.apply_world_extras(w, tmw_rep)
    from . import stadiums
    stadiums.apply(w, cat, layer)                       # real stadium capacities where the snapshot has them
    progress.stage("calendars")
    from .. import realformats
    fmt_rep = realformats.apply(w)                     # pilot real regulations (subphase D); others keep the labelled default
    from .. import intl
    intl_rep = intl.setup(w, cat)                       # real international club competitions (stage E: UEFA pilot)
    progress.stage("attributes")
    from .. import dna
    from . import levels
    w.meta["level_imputation"] = levels.impute_unvalued(w, cat)   # players without a market value: their league's level
    dna.attach_facts(w, cat)                            # position detail, height, foot, data tier for the attribute model
    dna.attach_observations(w, cat)                     # historical statistics where the local Wyscout aggregate exists
    pre = preplay.run(w) if play_elapsed else None
    return w, cat, {"preseason": pre, "international": intl_rep, "real_formats": fmt_rep, "mode": mode, "legacy": legacy.report, "import": rep.as_dict(), "club_registry_coverage": coverage, "openfootball": of_rep.as_dict() if of_rep else None, "wikidata": wd_rep.as_dict(), "wikipedia_squads": ws_rep, "cross_pyramid_registration": xreg, "persons_real": n_real, "persons_synthetic": n_syn}
