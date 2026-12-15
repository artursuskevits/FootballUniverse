"""The national youth reservoir (v0.5): how many boys a country brings into organised football each year, and where they go.

Until v0.5 every first team drew its own number of new boys (a Poisson draw per club), so a country's youth football was the sum
of independent small academies and a four-team youth league could be left without boys by chance. Here a country has ONE
yearly draw, which depends on the country and not on the vacancies of the professional labour market:

    boys of the year  ~  Poisson( places of its academies  x  participation )

* places: what its academies can train (the yearly intake of each academy from its facilities and its division, as before);
* participation: how many boys a country brings to the game for that room: its population (a weak effect: a big country has more
  boys to choose from), its football culture (a trait of the country: a small country with a strong football culture does well),
  the popularity of the game (the economy's "interest" against where the country started), the infrastructure and the
  education of its coaches (against where they started).

The boys are then placed by need and not evenly: an academy that runs a side and is short of boys is likelier to get them, an
academy that already has many teenagers is less likely, and three kinds of club are kept apart: FULL professional academies,
SMALL academies (enough capacity to keep a youth side of their own) and clubs without an academy (their few boys play in
the joint regional teams of ``youth._entrants``). Nobody is created to fill a match sheet: players for a squad that cannot take the
field are still made by ``academy.fill_squad`` only after the people who already exist have been asked.

Everything here is SYNTHETIC (a game rule; real participation figures are not in the data)."""
from __future__ import annotations

import numpy as np

from . import academy, labour

FULL_ACADEMY = 0.8             # academy capacity (academy.intake_scale) from which a club runs a full professional academy
MAX_PER_ACADEMY = 6            # boys one academy takes on in a year (before the upkeep intake)
KINDS = ("none", "small", "full")


def academy_kind(scale: np.ndarray, capacity: float) -> np.ndarray:
    """0 no academy of its own, 1 small academy, 2 full professional academy, from the academy capacity of each club."""
    return np.where(scale >= FULL_ACADEMY, 2, np.where(scale >= capacity, 1, 0))


def participation(w, assoc_row: int, clubs: np.ndarray) -> dict:
    """The factors that make a country bring more or fewer boys to football for the room its academies have. 1.0 = the
    average country of the world's start."""
    ct, at, e = w.tables["clubs"], w.tables["assocs"], w.tables["economy"]
    tr = academy.nation_traits(w, assoc_row)
    pop = float(np.clip((tr["population"] / 8.0) ** 0.12, 0.7, 1.45))
    culture = float(np.exp(0.12 * np.clip(tr["culture"], -5.0, 5.0)))
    popularity = infra = coaching = 1.0
    if e.n:
        k = np.nonzero(e.col("assoc_id") == int(at.id[assoc_row]))[0]
        if len(k):
            k = int(k[0])
            if e.cols["interest0"][k] > 0:
                popularity = float(np.clip((e.cols["interest"][k] / e.cols["interest0"][k]) ** 0.5, 0.7, 1.4))
            if e.cols["infra0"][k] > 0:
                infra = float(np.clip((e.cols["infrastructure"][k] / e.cols["infra0"][k]) ** 0.4, 0.75, 1.3))
            if e.cols["coaching0"][k] > 0:
                coaching = float(np.clip((e.cols["coaching"][k] / e.cols["coaching0"][k]) ** 0.4, 0.75, 1.3))
    youth_coaching = float(np.clip(0.75 + 0.025 * ct.cols["youth_coaching"][clubs].mean(), 0.8, 1.25)) if len(clubs) else 1.0
    f = {"population": pop, "culture": culture, "popularity": popularity, "infrastructure": infra,
         "coach_education": coaching * youth_coaching}
    f["total"] = float(np.clip(np.prod(list(f.values())), 0.5, 2.2))
    return f


def intake(w, firsts: np.ndarray, row_of: dict, scale: np.ndarray, squads: dict, pools_of: dict, rng, capacity: float) -> dict:
    """{club row: boys it takes on this year} for the first teams ``firsts`` (rows) of the associations whose year starts now.
    ``pools_of`` maps an association row to {organisation: eligible pool for its side}."""
    ct, pt = w.tables["clubs"], w.tables["persons"]
    out: dict = {}
    assoc = ct.cols["assoc_id"][firsts]
    for a in np.unique(assoc).tolist():
        sel = np.nonzero(assoc == a)[0]
        rows = firsts[sel]
        arow = row_of.get(int(a))
        sc = scale[sel]
        places = (0.5 + ct.cols["youth_facilities"][rows] / 11.0) * sc
        factor = participation(w, arow, rows)["total"] if arow is not None else 1.0
        draw = int(rng.poisson(float(places.sum()) * factor))
        kind = academy_kind(sc, capacity)
        pools = pools_of.get(arow, {}) if arow is not None else {}
        pool = np.array([pools.get(int(ct.id[r]), 0) for r in rows.tolist()], dtype=float)
        need = np.where(kind >= 1, np.clip(14.0 - pool, 0.0, None) / 14.0, 0.0)
        teens = np.array([int(((w.calendar.today - pt.cols["birth_day"][squads[int(ct.id[r])]]) < 19 * 365.25).sum())
                          if int(ct.id[r]) in squads else 0 for r in rows.tolist()], dtype=float)
        crowd = 1.0 - np.clip((teens - 8.0) / 16.0, 0.0, 0.8)
        weight = places * (1.0 + 1.5 * need) * crowd
        if weight.sum() <= 0:
            weight = np.ones(len(rows))
        got = np.minimum(rng.multinomial(draw, weight / weight.sum()), MAX_PER_ACADEMY) if draw else np.zeros(len(rows), dtype=np.int64)
        for r, n in zip(rows.tolist(), got.tolist()):
            out[r] = int(n)
        labour.note(w, "reservoir_draw", draw)
        for k, name in enumerate(KINDS):
            labour.note(w, f"reservoir_to_{name}", int(got[kind == k].sum()))
    return out
