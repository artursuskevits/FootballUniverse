"""Careers and academies for the browser: only PUBLIC views. Ratings and attributes of the past are shown with the same
persistent error as today's, so neither the true level nor the potential can be read from them."""
from __future__ import annotations

import numpy as np

from .. import archive, development, dna
from .. import knowledge
from ..calendar import day_to_date, format_day
from ..state import ACTIVE, RETIRED, ROLE_PLAYER

_YEAR = 365.25


def attribute_history(w, pid: int) -> list:
    """Yearly public view: [{date, age, rating, club_id, attributes}] oldest first, ending with today."""
    pt = w.tables["persons"]
    r = pt.row(pid)
    rows = []
    for chunk in w.archive:
        if chunk["kind"] != "attrs":
            continue
        c = archive.unpack(archive.blob(chunk))
        hit = np.nonzero(c["person_id"] == pid)[0]
        if len(hit):
            i = int(hit[0])
            rows.append((chunk["first"], int(c["ability"][i]), int(c["club_id"][i]), c["shape"][i] / 10.0))
    if pt.cols["status"][r] == ACTIVE:
        rows.append((w.calendar.today, int(pt.cols["ability"][r]), int(pt.cols["club_id"][r]), pt.cols["attr_d"][r] / 100.0))
    out = []
    now = float(knowledge.public(w, np.array([r]))[0][0])
    current = float(pt.cols["ability"][r])
    for day, ability, club, shape in rows:
        rating = int(np.clip(np.rint((now + ability - current) / 10.0), 1, 20))       # public opinion then, moved as he did
        public = dna.public_profile(w, pid, rating - ability / 10.0, level=ability, shape=shape[None, :], day=day)
        out.append({"date": format_day(day), "age": int((day - int(pt.cols["birth_day"][r])) / _YEAR), "rating": rating,
                    "club_id": club or None, "attributes": public["attributes"]})
    return out


def development_view(w, pid: int) -> dict:
    from .queries import _club_name
    pt, ps = w.tables["persons"], archive.view(w, "pstats", where=lambda c: c["person_id"] == pid)
    r = pt.row(pid)
    mine = np.nonzero(ps.col("person_id") == pid)[0]
    total = {k: int(ps.col(k)[mine].sum()) for k in ("apps", "starts", "minutes", "goals", "assists", "yellow", "red", "clean_sheets")}
    rated = int(ps.col("rated")[mine].sum())
    total["rating"] = round(float(ps.col("rating_sum")[mine].sum()) / rated, 2) if rated else None
    total["seasons"] = int(len(np.unique(ps.col("season")[mine])))
    total["clubs"] = [{"id": int(c), "name": _club_name(w, int(c))} for c in dict.fromkeys(ps.col("club_id")[mine].tolist())]
    academy = int(pt.cols["academy"][r])
    out = {"career": total, "history": attribute_history(w, pid),
           "academy": {"club_id": academy, "club": _club_name(w, academy), "joined": format_day(int(pt.cols["created_day"][r]))} if academy else None,
           "training": None}
    if pt.cols["status"][r] == ACTIVE and pt.cols["role"][r] == ROLE_PLAYER:
        alt = int(pt.cols["alt_role"][r])
        fam = int(pt.cols["alt_fam"][r])
        out["training"] = {"squad": "youth squad" if pt.cols["squad"][r] else "senior squad",
                           "focus": development.FOCUS_NAMES[int(pt.cols["focus"][r])],
                           "intensity": ("not set", "light", "normal", "high")[int(pt.cols["intensity"][r])],
                           "learning": {"role": dna.ROLES[alt - 1], "stage": "learned" if fam >= 100 else "learning" if fam >= 40 else "starting"} if alt else None}
    return out


def _person_rows(w, rows: np.ndarray) -> list:
    from .queries import _player_rows
    pt = w.tables["persons"]
    ps = archive.view(w, "pstats", where=lambda c: np.isin(c["person_id"], pt.ids()[rows]))
    out = _player_rows(w, rows)
    if not out:
        return out
    ids = pt.ids()[rows]
    sel = np.nonzero(np.isin(ps.col("person_id"), ids))[0]
    apps: dict = {}
    for p, a, g in zip(ps.col("person_id")[sel].tolist(), ps.col("apps")[sel].tolist(), ps.col("goals")[sel].tolist()):
        t = apps.setdefault(p, [0, 0])
        t[0] += a
        t[1] += g
    for d, r in zip(out, rows.tolist()):
        d["career_apps"], d["career_goals"] = apps.get(d["id"], [0, 0])
        d["retired_on"] = format_day(int(pt.cols["retired_day"][r])) if pt.cols["status"][r] == RETIRED else None
    return out


def academy_view(w, cid: int) -> dict:
    cl, pt = w.tables["clubs"], w.tables["persons"]
    mine = pt.ids()[pt.col("academy") == cid]
    ps = archive.view(w, "pstats", where=lambda c: np.isin(c["person_id"], mine) | (c["club_id"] == cid))
    if not cl.has(cid):
        raise KeyError("club")
    r = cl.row(cid)
    facilities = {name: int(cl.cols[col][r]) or None for name, col in (
        ("Training facilities", "facilities"), ("Coaching", "coaching"), ("Youth facilities", "youth_facilities"),
        ("Youth coaching", "youth_coaching"), ("Scouting", "scouting"))}
    joined = np.nonzero(pt.col("academy") == cid)[0]
    intakes = []
    if len(joined):
        year = np.array([day_to_date(int(d)).year for d in pt.col("created_day")[joined]])
        for y in sorted(set(year.tolist()), reverse=True):
            rows = joined[year == y]
            people = _person_rows(w, rows[np.argsort(-knowledge.public(w, rows)[0], kind="stable")])
            intakes.append({"year": y, "count": len(rows), "players": sorted(people, key=lambda p: (-p["perceived"], p["name"]))[:25]})
    played = np.isin(pt.ids(), ps.col("person_id")[ps.col("apps") > 0])
    graduates = np.nonzero((pt.col("academy") == cid) & played)[0]
    former = np.unique(ps.col("person_id")[ps.col("club_id") == cid])
    retired = np.nonzero(np.isin(pt.ids(), former) & (pt.col("status") == RETIRED))[0]
    retired = retired[np.argsort(-pt.col("retired_day")[retired], kind="stable")]
    return {"club_id": cid, "facilities": facilities, "reach": ("local", "national", "international")[int(cl.cols["reach"][r])],
            "note": "Academy and facility values (1-20) are game values (synthetic), not data about the real club.",
            "intakes": intakes[:15], "graduates": _person_rows(w, graduates[:100]), "graduates_total": int(len(graduates)),
            "retired": _person_rows(w, retired[:100]), "retired_total": int(len(retired))}
