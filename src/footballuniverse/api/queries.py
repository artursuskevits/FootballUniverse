"""Read-side queries over the LIVE world state, with the visibility layer.

Hidden attributes (true ability, potential) are never returned, filterable or sortable. What the public sees is a
*perceived* 1-20 rating: coarse true ability plus a fixed per-person error of up to +-3 (public opinion, not truth).
Scouting reports are not implemented yet and are marked as such in every profile.
"""
from __future__ import annotations

import numpy as np

from .. import archive
from .. import knowledge

from .. import dna
from ..calendar import age_years, day_to_date, format_day
from ..calendars import season_label
from ..competitions import season_label_for
from ..state import (ACTIVE, DORMANT, POSITIONS, RETIRED, ROLE_FORMER_PLAYER, ROLE_PLAYER, ROLE_STAFF, STAFF_DIRECTOR,
                     STAFF_MANAGER, STAFF_SCOUT, World)

STAFF_ROLE_NAMES = {STAFF_MANAGER: "Manager", STAFF_SCOUT: "Scout", STAFF_DIRECTOR: "Director of football", 4: "National team head coach", 5: "Assistant manager",
                    6: "Youth coach", 7: "Head of medical"}
KIND_NAMES = {0: "league", 1: "cup", 2: "continental", 3: "international", 4: "play-off", 8: "youth league", 9: "reserve league"}
SORTS = {"name", "age", "perceived", "position"}          # whitelist: nothing hidden can be sorted on
HIDDEN = ("ability", "potential")
ORIGIN_LABELS = ("synthetic", "real", "real (birth date estimated)")
ORIGIN_NOTES = ("Generated person (not real).",
                "Real person from imported (Transfermarkt-derived, unverified licence) data; ability is an estimate, not a fact.",
                "Real person from imported data; the birth date is estimated from age and the ability is an estimate.")


class BadRequest(ValueError):
    pass


def _i(x):
    return int(x)


def perceived_rating(w: World, rows: np.ndarray) -> np.ndarray:
    """Public rating 1-20 (int) of the persons in table rows ``rows``: what everybody knows, never the true ability."""
    return knowledge.public_rating(w, np.asarray(rows, dtype=np.int64))


class Views:
    """Per-world derived indexes for fast server-side filtering. Rebuilt when row counts change."""

    def __init__(self, w: World):
        self.w = w
        self._names_n = -1
        self._club_names_n = -1

    def _ensure_names(self):
        pt = self.w.tables["persons"]
        if self._names_n != pt.n:
            low = [s.lower() for s in pt.str_cols["name"]]
            self.names_lower = np.array(low, dtype=object)
            order = np.argsort(self.names_lower, kind="stable")
            self.name_rank = np.empty(pt.n, dtype=np.int64)
            self.name_rank[order] = np.arange(pt.n)
            self._names_n = pt.n

    def name_mask(self, q: str) -> np.ndarray:
        self._ensure_names()
        q = q.lower().strip()
        return np.fromiter((q in s for s in self.names_lower), dtype=bool, count=len(self.names_lower))


def _assoc_name(w: World, aid: int) -> str:
    a = w.tables["assocs"]
    return a.str_cols["name"][a.row(aid)] if aid and a.has(aid) else ""


def _club_name(w: World, cid: int) -> str:
    c = w.tables["clubs"]
    if cid and c.has(cid):
        return c.str_cols["name"][c.row(cid)]
    nt = w.tables["nteams"]
    if cid and nt.n and nt.has(cid):                       # a national team is shown under its association's name
        return _assoc_name(w, int(nt.cols["assoc_id"][nt.row(cid)]))
    return ""


def _team_of_assoc(w: World, aid: int) -> int:
    nt = w.tables["nteams"]
    s = np.nonzero(nt.col("assoc_id") == aid)[0] if nt.n else []
    return int(nt.id[s[0]]) if len(s) else 0


def page_args(page: int, size: int) -> tuple:
    page, size = max(1, int(page)), max(1, min(100, int(size)))
    return page, size, (page - 1) * size


def status_label(role: int, status: int) -> str:
    if role == ROLE_PLAYER:
        return "active" if status == ACTIVE else "dormant" if status == DORMANT else "retired"
    if role == ROLE_FORMER_PLAYER:
        return "former player"
    return "active" if status == ACTIVE else "retired"


# ------------------------------------------------------------------------------------------------------ world level
def world_status(w: World) -> dict:
    pt = w.tables["persons"]
    return {"date": format_day(w.calendar.today), "day": w.calendar.today, "seed": w.seed,
            "data_origin": w.meta.get("data_origin", "unknown"), "generator": w.meta.get("generator", {}),
            "real_data": w.meta.get("real_data"),
            "start_date": format_day(w.calendar.start_day),
            "preseason": {k: v for k, v in w.meta["preseason"].items() if k != "real_matches"} if w.meta.get("preseason") else None,
            "counts": {"confederations": w.tables["confeds"].n, "associations": w.tables["assocs"].n,
                       "competitions": w.tables["comps"].n, "clubs": w.tables["clubs"].n, "persons": pt.n,
                       "players_active": int(((pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE)).sum()),
                       "matches_played": int((w.tables["matches"].col("status") == 1).sum()) + int(w.meta.get("archived_matches", 0)),
                       "matches_scheduled": int((w.tables["matches"].col("status") == 0).sum())},
            "poisoned": w.poisoned}


def preseason_source(w: World, match_id: int) -> str | None:
    """"real" / "simulated" for a match played before the world's first day (``preplay``), otherwise None."""
    pre = w.meta.get("preseason")
    mt = w.tables["matches"]
    if not pre or not mt.has(match_id):
        return None
    r = mt.row(match_id)
    if int(mt.cols["day"][r]) >= w.calendar.start_day or int(mt.cols["status"][r]) != 1:
        return None
    return "real" if match_id in pre.get("real_matches", ()) else "simulated"


def preseason_counts(w: World, comp_id: int) -> dict | None:
    """How many of a competition's matches were played before the world's first day, real and simulated."""
    pre = w.meta.get("preseason")
    mt = w.tables["matches"]
    if not pre or not mt.n:
        return None
    sel = (mt.col("comp_id") == comp_id) & (mt.col("day") < w.calendar.start_day) & (mt.col("status") == 1)
    if not sel.any():
        return None
    real = int(np.isin(mt.ids()[sel], np.array(pre.get("real_matches", []), dtype=np.int64)).sum())
    return {"until": format_day(w.calendar.start_day), "real": real, "simulated": int(sel.sum()) - real}


def overview(w: World) -> dict:
    at, mt = w.tables["assocs"], w.tables["matches"]
    st = at.col("state")
    today = w.calendar.today
    ct = w.tables["comps"]
    recent = []
    sr = w.tables["season_results"]
    if sr.n:
        top = np.nonzero(sr.col("pos") == 1)[0][-8:][::-1]
        for i in top.tolist():
            cid = int(sr.cols["comp_id"][i])
            recent.append({"competition_id": cid, "competition": ct.str_cols["name"][ct.row(cid)],
                           "season": int(sr.cols["season"][i]), "label": season_label_for(w, cid, int(sr.cols["season"][i])),
                           "champion_id": int(sr.cols["club_id"][i]), "champion": _club_name(w, int(sr.cols["club_id"][i])),
                           "points": int(sr.cols["pts"][i])})
    today_matches = int((mt.col("day") == today).sum()) if mt.n else 0
    return {**world_status(w), "associations_in_season": int((st == 1).sum()),
            "associations_waiting": int((st == 0).sum()),
            "matches_today": today_matches,
            "recent_champions": recent,
            "notes": ["Continental and international competitions, transfers, injuries and the director career are "
                      "not implemented yet. National cups and super cups use a synthetic default format.", "All players and clubs are synthetic unless the data origin says otherwise."]}


def confederations(w: World) -> list:
    t, at, cl, pt = w.tables["confeds"], w.tables["assocs"], w.tables["clubs"], w.tables["persons"]
    out = []
    club_assoc = cl.col("assoc_id")
    a_conf = dict(zip(at.ids().tolist(), at.col("confed_id").tolist()))
    club_conf = np.array([a_conf.get(a, 0) for a in club_assoc.tolist()]) if cl.n else np.zeros(0)
    for i, cid in enumerate(t.ids().tolist()):
        out.append({"id": cid, "code": t.str_cols["code"][i], "name": t.str_cols["name"][i],
                    "associations": int((at.col("confed_id") == cid).sum()), "clubs": int((club_conf == cid).sum())})
    return out


def associations(w: World, confed: int = 0, q: str = "", sort: str = "name", order: str = "asc", page: int = 1, size: int = 50) -> dict:
    at, cl = w.tables["assocs"], w.tables["clubs"]
    mask = np.ones(at.n, dtype=bool)
    if confed:
        mask &= at.col("confed_id") == confed
    if q:
        ql = q.lower()
        mask &= np.array([ql in n.lower() or ql == c.lower() for n, c in zip(at.str_cols["name"], at.str_cols["code"])], dtype=bool)
    idx = np.nonzero(mask)[0]
    clubs_per = np.bincount(np.searchsorted(at.ids(), cl.col("assoc_id")), minlength=at.n) if cl.n else np.zeros(at.n, int)
    keys = {"name": np.array(at.str_cols["name"], dtype=object)[idx], "clubs": clubs_per[idx], "code": np.array(at.str_cols["code"], dtype=object)[idx],
            "strength": at.col("strength")[idx]}
    if sort not in keys:
        raise BadRequest(f"cannot sort by {sort}")
    o = np.argsort(keys[sort], kind="stable")
    if order == "desc":
        o = o[::-1]
    page, size, off = page_args(page, size)
    cn = dict(zip(w.tables["confeds"].ids().tolist(), w.tables["confeds"].str_cols["code"]))
    rows = []
    for r in idx[o][off:off + size].tolist():
        rows.append({"id": int(at.id[r]), "code": at.str_cols["code"][r], "name": at.str_cols["name"][r],
                     "confed_id": int(at.cols["confed_id"][r]), "confed": cn.get(int(at.cols["confed_id"][r]), ""),
                     "clubs": int(clubs_per[r]), "state": "in season" if at.cols["state"][r] == 1 else "between seasons",
                     "next_start": format_day(int(at.cols["next_start"][r]))})
    return {"total": int(len(idx)), "page": page, "size": size, "rows": rows}


def association_profile(w: World, aid: int) -> dict:
    at, ct, cl, pt = w.tables["assocs"], w.tables["comps"], w.tables["clubs"], w.tables["persons"]
    if not at.has(aid):
        raise KeyError("association")
    r = at.row(aid)
    comps = []
    for cr in np.nonzero(ct.col("assoc_id") == aid)[0].tolist():
        cid = int(ct.id[cr])
        comps.append({"id": cid, "name": ct.str_cols["name"][cr], "kind": KIND_NAMES[int(ct.cols["kind"][cr])],
                      "tier": int(ct.cols["tier"][cr]), "simulated": bool(ct.cols["kind"][cr] in (0, 1, 4, 8, 9)),
                      "clubs": int((cl.col("comp_id") == cid).sum())})
    comps.sort(key=lambda c: (c["kind"] != "league", c["tier"]))
    nat = pt.col("nation_assoc") == aid
    start_m = int(at.cols["start_month"][r])
    season = int(at.cols["season_year"][r])
    confed_id = int(at.cols["confed_id"][r])
    return {"id": aid, "code": at.str_cols["code"][r], "name": at.str_cols["name"][r], "confed_id": confed_id,
            "confed": w.tables["confeds"].str_cols["code"][w.tables["confeds"].row(confed_id)],
            "calendar": {"season_start_month": start_m, "state": "in season" if at.cols["state"][r] == 1 else "between seasons",
                         "current_or_last_season": season_label(season, start_m) if season else None,
                         "next_season_starts": format_day(int(at.cols["next_start"][r])),
                         "season_ends": format_day(int(at.cols["season_end"][r])) if at.cols["season_end"][r] else None},
            "competitions": comps, "clubs": int((cl.col("assoc_id") == aid).sum()),
            "players_of_nationality": int((nat & (pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE)).sum()),
            "national_team": _team_summary(w, aid)}


# ------------------------------------------------------------------------------------------------------ competitions
def competition_profile(w: World, cid: int) -> dict:
    ct = w.tables["comps"]
    if not ct.has(cid):
        raise KeyError("competition")
    r = ct.row(cid)
    kind = int(ct.cols["kind"][r])
    aid = int(ct.cols["assoc_id"][r])
    out = {"id": cid, "name": ct.str_cols["name"][r], "kind": KIND_NAMES[kind], "tier": int(ct.cols["tier"][r]),
           "assoc_id": aid or None, "assoc": _assoc_name(w, aid), "simulated": kind in (0, 1, 2) or (kind in (3, 4) and _has_matches(w, cid)),
           "layout": {0: "league", 1: "cup", 2: "groups_cup", 4: "playoff", 8: "league", 9: "league"}.get(kind, "matches"),
           "origin": ORIGIN_LABELS[int(ct.cols["origin"][r])]}
    # existence of the real competition and reliability of its game format are different things
    out["existence"] = ("exists in reality (from imported league data)" if int(ct.cols["origin"][r]) == 1 and kind == 0 else
                        "synthetic competition" if int(ct.cols["origin"][r]) == 0 else "exists in reality")
    out["format_reliability"] = "synthetic approximation of the game format (real regulations are not imported yet)"
    if kind in (0, 4):
        out["format"] = format_info(w, cid)
        out["format_reliability"] = out["format"]["summary"]
    if kind == 4:
        mt = archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
        seasons = sorted({int(x) for x in mt.col("season")[mt.col("comp_id") == cid].tolist()}) if mt.n else []
        out["seasons"] = [{"season": x, "label": str(x)} for x in seasons]
        out["champions"] = []
        out["pyramid_of"] = aid
        out["simulated"] = True                              # implemented; it may simply not have been played yet
        if not seasons:
            out["note"] = "Not played yet: an inter-division play-off starts when the divisions it draws from have finished."
        return out
    from .. import intl
    if kind == 2 and intl.is_intl_comp(w, cid):
        # international club competition (stage E): data-driven regulation; its dedicated page arrives with E7
        confed, code = w.meta["intl"]["comp_index"][str(cid)]
        reg = intl.regulation(w, confed)
        mt = archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
        seasons = sorted({int(x) for x in mt.col("season")[mt.col("comp_id") == cid].tolist()}) if mt.n else []
        label = lambda x: intl.season_label(reg, code, x)            # noqa: E731
        out["seasons"] = [{"season": x, "label": label(x)} for x in seasons]
        out["champions"] = [{"season": int(s), "label": label(int(s)), "champion_id": int(wn),
                             "champion": _club_name(w, int(wn)), "runner_up": _club_name(w, int(ru)) if ru else None,
                             "points": None}
                            for s, wn, ru in sorted(w.meta["intl"]["history"].get(f"{confed}:{code}", []), reverse=True)]
        out["existence"] = "exists in reality"
        st = reg["status"]
        parts = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in st.items() if not k.endswith("_note"))
        out["format_reliability"] = (f"{reg['regulation']}: data-driven regulation; {parts}. "
                                     "Not a complete reproduction of the real regulation (see COMPETITION_ENGINE.md).")
        out["format_note"] = out["format_reliability"]
        out["layout"] = "matches"
        out["has_groups"] = False
        return out
    if kind in (1, 2):
        cu = w.tables["cups"]
        sel = np.nonzero(cu.col("comp_id") == cid)[0] if cu.n else []
        out["seasons"] = [{"season": int(cu.cols["season"][i]), "label": str(int(cu.cols["season"][i])) } for i in sel]
        sr = w.tables["season_results"]
        hist = []
        for i in sel:
            if cu.cols["state"][i] == 1:
                wn, ru = int(cu.cols["winner"][i]), int(cu.cols["runner"][i])
                hist.append({"season": int(cu.cols["season"][i]), "label": str(int(cu.cols["season"][i])), "champion_id": wn,
                             "champion": _club_name(w, wn), "runner_up": _club_name(w, ru), "points": None})
        out["champions"] = sorted(hist, key=lambda h: h["season"], reverse=True)
        out["format_note"] = ("Groups of 4 (home and away), top two to a two-legged knockout; qualification by league finish and a "
                              "synthetic coefficient ranking. SYNTHETIC approximation, not a real regulation." if kind == 2
                              else "Knockout format: synthetic default (not a real regulation)")
        out["has_groups"] = kind == 2
        return out
    if kind == 3:
        return _international_profile(w, cid, out)
    if kind in (8, 9):
        from ..youth import ORIGIN
        out["existence"], out["format_reliability"] = "synthetic competition", ORIGIN
    elif kind != 0:
        out["note"] = "This competition type is not simulated yet. No fixtures, tables or statistics exist for it."
        return out
    sd, sr, mt = w.tables["standings"], w.tables["season_results"], archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
    seasons = sorted({int(s) for s in sd.col("season")[sd.col("comp_id") == cid].tolist()}) if sd.n else []
    out["seasons"] = [{"season": s, "label": season_label_for(w, cid, s)} for s in seasons]
    out["clubs_now"] = int((w.tables["clubs"].col("comp_id") == cid).sum())
    hist = []
    if sr.n:
        sel = np.nonzero((sr.col("comp_id") == cid) & (sr.col("pos") == 1))[0]
        for i in sel.tolist():
            hist.append({"season": int(sr.cols["season"][i]), "label": season_label_for(w, cid, int(sr.cols["season"][i])),
                         "champion_id": int(sr.cols["club_id"][i]), "champion": _club_name(w, int(sr.cols["club_id"][i])),
                         "points": int(sr.cols["pts"][i])})
    out["champions"] = sorted(hist, key=lambda h: h["season"], reverse=True)
    return out


def _has_matches(w: World, cid: int) -> bool:
    mt = archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
    return bool(mt.n and (mt.col("comp_id") == cid).any())


def _international_profile(w: World, cid: int, out: dict) -> dict:
    """World Championship / continental championships (groups + knockout), their qualifiers, and friendlies."""
    ct, cu, mt = w.tables["comps"], w.tables["cups"], archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
    tier = int(ct.cols["tier"][ct.row(cid)])
    if not _has_matches(w, cid):
        out["note"] = ("Not played yet. Editions are planned from the calendar; the competition appears here once its qualifiers or "
                       "finals have been scheduled.") if tier != 3 else "No international friendlies played yet."
        return out
    seasons = sorted({int(s) for s in mt.col("season")[mt.col("comp_id") == cid].tolist()})
    out["seasons"] = [{"season": s, "label": str(s)} for s in seasons]
    out["layout"] = {1: "groups_cup", 2: "groups", 3: "matches"}.get(tier, "matches")
    out["has_groups"] = tier in (1, 2)
    out["format_note"] = ("Synthetic approximation, not a verified regulation. " +
                          {1: "Groups of 4, best third-placed teams fill the knockout, single-leg ties at a neutral host.",
                           2: "Qualifying groups of 4-5 (home and away) played in international windows; slots by confederation.",
                           3: "Friendlies pair teams of similar rating in international windows."}.get(tier, ""))
    hist = []
    if cu.n:
        for i in np.nonzero((cu.col("comp_id") == cid) & (cu.col("state") == 1) & (cu.col("ctype") == 3))[0].tolist():
            wn, ru = int(cu.cols["winner"][i]), int(cu.cols["runner"][i])
            hist.append({"season": int(cu.cols["season"][i]), "label": str(int(cu.cols["season"][i])), "champion_id": wn,
                         "champion": _club_name(w, wn), "runner_up": _club_name(w, ru), "points": None})
    out["champions"] = sorted(hist, key=lambda h: h["season"], reverse=True)
    return out


def _team_summary(w: World, aid: int) -> dict:
    t = _team_of_assoc(w, aid)
    if not t:
        return {"implemented": True, "team_id": None, "note": "The national team is created when the world starts running."}
    nt = w.tables["nteams"]
    r = nt.row(t)
    return {"implemented": True, "team_id": t, "elo": int(round(float(nt.cols["elo"][r]))), "active": bool(nt.cols["active"][r]),
            "games": int(nt.cols["games"][r])}


def national_teams(w: World, confed_id: int = 0, q: str = "", page: int = 1, size: int = 50) -> dict:
    """Rankings of national teams by the dynamic Elo rating."""
    nt, at = w.tables["nteams"], w.tables["assocs"]
    if not nt.n:
        return {"total": 0, "rows": [], "page": 1, "size": size, "note": "National teams are created when the world starts running."}
    elo = nt.col("elo").astype(np.float64)
    order = np.lexsort((nt.ids(), -elo))
    rank = np.empty(nt.n, dtype=np.int64)
    rank[order] = np.arange(1, nt.n + 1)
    cn = dict(zip(w.tables["confeds"].ids().tolist(), w.tables["confeds"].str_cols["code"]))
    rows = []
    for i in order.tolist():
        ar = at.row(int(nt.cols["assoc_id"][i]))
        if confed_id and int(at.cols["confed_id"][ar]) != confed_id:
            continue
        name = at.str_cols["name"][ar]
        if q and q.lower() not in name.lower():
            continue
        rows.append({"rank": int(rank[i]), "team_id": int(nt.id[i]), "assoc_id": int(at.id[ar]), "name": name, "confed": cn[int(at.cols["confed_id"][ar])],
                     "elo": int(round(float(nt.cols["elo"][i]))), "peak": int(round(float(nt.cols["elo_peak"][i]))),
                     "games": int(nt.cols["games"][i]), "won": int(nt.cols["won"][i]), "drawn": int(nt.cols["drawn"][i]),
                     "lost": int(nt.cols["lost"][i]), "gf": int(nt.cols["gf"][i]), "ga": int(nt.cols["ga"][i]),
                     "active": bool(nt.cols["active"][i])})
    page, size, off = page_args(page, size)
    return {"total": len(rows), "rows": rows[off:off + size], "page": page, "size": size,
            "rating": "Elo-style rating, initialised from the quality of eligible players and updated by results (synthetic approximation of an official ranking)."}


def national_team_profile(w: World, tid: int) -> dict:
    nt, at, pt, mt, ct = w.tables["nteams"], w.tables["assocs"], w.tables["persons"], archive.view(w, "matches", where=lambda c: (c["home"] == tid) | (c["away"] == tid)), w.tables["comps"]
    if not nt.n or not nt.has(tid):
        raise KeyError("team")
    r = nt.row(tid)
    aid = int(nt.cols["assoc_id"][r])
    ar = at.row(aid)
    cf = w.tables["confeds"]
    out = {"team_id": tid, "assoc_id": aid, "name": at.str_cols["name"][ar], "code": at.str_cols["code"][ar],
           "confed": cf.str_cols["code"][cf.row(int(at.cols["confed_id"][ar]))], "confed_id": int(at.cols["confed_id"][ar]),
           "elo": int(round(float(nt.cols["elo"][r]))), "peak": int(round(float(nt.cols["elo_peak"][r]))),
           "rank": int((nt.col("elo") > nt.cols["elo"][r]).sum()) + 1, "active": bool(nt.cols["active"][r]),
           "record": {"games": int(nt.cols["games"][r]), "won": int(nt.cols["won"][r]), "drawn": int(nt.cols["drawn"][r]),
                      "lost": int(nt.cols["lost"][r]), "gf": int(nt.cols["gf"][r]), "ga": int(nt.cols["ga"][r])}}
    if not out["active"]:
        out["inactive_note"] = "Not enough eligible players in this world to field a squad, so the team does not enter competitions."
    cr = pt.row(int(nt.cols["coach"][r]))
    out["coach"] = {"id": int(nt.cols["coach"][r]), "name": pt.str_cols["name"][cr], "age": int(age_years(pt.col("birth_day")[cr:cr + 1], w.calendar.today)[0]),
                    "origin": ORIGIN_LABELS[int(pt.cols["origin"][cr])]}
    nc = w.tables["nt_coach"]
    out["coach_history"] = [{"person_id": int(nc.cols["person_id"][i]), "name": pt.str_cols["name"][pt.row(int(nc.cols["person_id"][i]))],
                             "from": format_day(int(nc.cols["from_day"][i])), "to": format_day(int(nc.cols["to_day"][i])) if nc.cols["to_day"][i] else None}
                            for i in np.nonzero(nc.col("team_id") == tid)[0].tolist()]
    sq = w.tables["nt_squad"]
    squad = []
    if sq.n:
        for i in np.nonzero(sq.col("team_id") == tid)[0].tolist():
            pr = pt.row(int(sq.cols["person_id"][i]))
            club = int(pt.cols["club_id"][pr])
            squad.append({"id": int(pt.id[pr]), "name": pt.str_cols["name"][pr], "position": POSITIONS[int(pt.cols["position"][pr])],
                          "age": int(age_years(pt.col("birth_day")[pr:pr + 1], w.calendar.today)[0]), "club_id": club or None,
                          "club": _club_name(w, club) or None,
                          "perceived": int(perceived_rating(w, np.array([pr]))[0])})
        squad.sort(key=lambda p: (-p["perceived"], p["name"]))
    out["squad"] = squad
    out["squad_note"] = "Current call-up (international windows only); players stay registered with their clubs." if squad else "No squad is called up right now (outside an international window)."
    ps = archive.view(w, "pstats", where=lambda c: c["club_id"] == tid)
    sc = []
    if ps.n:
        idx = np.nonzero(ps.col("club_id") == tid)[0]
        agg: dict = {}
        for i in idx.tolist():
            a = agg.setdefault(int(ps.cols["person_id"][i]), [0, 0, 0])
            a[0] += int(ps.cols["apps"][i]); a[1] += int(ps.cols["goals"][i]); a[2] += int(ps.cols["minutes"][i])
        for p, (ap, g, mi) in sorted(agg.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))[:25]:
            sc.append({"id": p, "name": pt.str_cols["name"][pt.row(p)], "caps": ap, "goals": g, "minutes": mi})
    out["most_capped"] = sc
    rows = np.nonzero(((mt.col("home") == tid) | (mt.col("away") == tid)) & (mt.col("status") == 1))[0] if mt.n else np.zeros(0, dtype=int)
    rows = rows[np.argsort(mt.col("day")[rows], kind="stable")][::-1][:20]
    out["recent_matches"] = [{"id": int(mt.id[i]), "date": format_day(int(mt.cols["day"][i])), "comp_id": int(mt.cols["comp_id"][i]),
                              "competition": ct.str_cols["name"][ct.row(int(mt.cols["comp_id"][i]))],
                              "home_id": int(mt.cols["home"][i]), "home": _club_name(w, int(mt.cols["home"][i])),
                              "away_id": int(mt.cols["away"][i]), "away": _club_name(w, int(mt.cols["away"][i])),
                              "hg": int(mt.cols["hg"][i]), "ag": int(mt.cols["ag"][i]), "extra_time": bool(mt.cols["et"][i]),
                              "pens": [int(mt.cols["hpen"][i]), int(mt.cols["apen"][i])] if (mt.cols["hpen"][i] or mt.cols["apen"][i]) else None}
                             for i in rows.tolist()]
    cu, sd = w.tables["cups"], w.tables["standings"]
    hist = []
    if cu.n:
        for i in np.nonzero((cu.col("ctype") == 3))[0].tolist():
            comp, season = int(cu.cols["comp_id"][i]), int(cu.cols["season"][i])
            if not ((sd.col("comp_id") == comp) & (sd.col("season") == season) & (sd.col("club_id") == tid)).any():
                continue
            ko = np.nonzero((mt.col("comp_id") == comp) & (mt.col("season") == season) & (mt.col("tie") != 0) &
                            ((mt.col("home") == tid) | (mt.col("away") == tid)))[0]
            if cu.cols["winner"][i] == tid:
                res = "Winner"
            elif cu.cols["runner"][i] == tid:
                res = "Runner-up"
            elif len(ko):
                from ..cups import round_name
                res = round_name(int(mt.col("round")[ko].max()) - 1, int(cu.cols["rounds"][i])) + " (knockout)"
            else:
                res = "Group stage"
            hist.append({"comp_id": comp, "competition": ct.str_cols["name"][ct.row(comp)], "season": season, "result": res,
                         "state": "finished" if cu.cols["state"][i] == 1 else "in progress"})
    out["tournaments"] = sorted(hist, key=lambda h: h["season"], reverse=True)
    return out


def bracket(w: World, cid: int, season: int | None = None) -> dict:
    """Knockout rounds of one cup season: ties with legs, aggregate, extra time and penalties (all from match rows)."""
    from ..cups import round_name
    ct, cu, mt = w.tables["comps"], w.tables["cups"], archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
    if not ct.has(cid):
        raise KeyError("competition")
    sel = np.nonzero(cu.col("comp_id") == cid)[0] if cu.n else np.zeros(0, dtype=int)
    if not len(sel):
        return {"competition_id": cid, "season": None, "rounds": [], "note": "No season of this knockout has started yet."}
    if season is None:
        season = int(cu.col("season")[sel].max())
    ci = next((int(i) for i in sel if int(cu.cols["season"][i]) == season), None)
    if ci is None:
        raise KeyError("season")
    rounds_total = int(cu.cols["rounds"][ci])
    idx = np.nonzero((mt.col("comp_id") == cid) & (mt.col("season") == season) & (mt.col("tie") != 0))[0]
    byround: dict = {}
    for i in idx[np.argsort(mt.col("day")[idx], kind="stable")].tolist():
        byround.setdefault(int(mt.cols["round"][i]), {}).setdefault(int(mt.cols["tie"][i]), []).append(i)
    out = []
    for rnd in sorted(byround):
        ties = []
        for t, rows in byround[rnd].items():
            r0 = rows[0]
            a, b = int(mt.cols["home"][r0]), int(mt.cols["away"][r0])
            legs = []
            tot = {a: 0, b: 0}
            done = True
            for r in rows:
                played = mt.cols["status"][r] == 1
                done &= bool(played)
                h, aw = int(mt.cols["home"][r]), int(mt.cols["away"][r])
                if played:
                    tot[h] += int(mt.cols["hg"][r]); tot[aw] += int(mt.cols["ag"][r])
                legs.append({"match_id": int(mt.id[r]), "date": format_day(int(mt.cols["day"][r])), "home": _club_name(w, h), "away": _club_name(w, aw),
                             "home_id": h, "away_id": aw, "played": bool(played), "hg": int(mt.cols["hg"][r]) if played else None,
                             "ag": int(mt.cols["ag"][r]) if played else None, "extra_time": bool(mt.cols["et"][r]),
                             "pens": [int(mt.cols["hpen"][r]), int(mt.cols["apen"][r])] if (mt.cols["hpen"][r] or mt.cols["apen"][r]) else None,
                             "neutral": bool(mt.cols["neutral"][r])})
            winner = None
            if done:
                last = rows[-1]
                if tot[a] != tot[b]:
                    winner = a if tot[a] > tot[b] else b
                else:
                    winner = int(mt.cols["home"][last]) if mt.cols["hpen"][last] > mt.cols["apen"][last] else int(mt.cols["away"][last])
            ties.append({"tie": t, "a_id": a, "a": _club_name(w, a), "b_id": b, "b": _club_name(w, b), "legs": legs,
                         "aggregate": [tot[a], tot[b]] if done and len(rows) > 1 else None, "winner_id": winner,
                         "winner": _club_name(w, winner) if winner else None})
        out.append({"round": rnd, "name": round_name(rnd - 1, rounds_total), "ties": ties})
    return {"competition_id": cid, "season": season, "rounds_total": rounds_total, "rounds": out,
            "state": "finished" if cu.cols["state"][ci] == 1 else "in progress", "entrants": int(cu.cols["entrants"][ci]),
            "format_note": "synthetic default format; clubs with a bye skip round 1"}


def group_tables(w: World, cid: int, season: int | None = None) -> dict:
    """Group stage of a continental tournament: one table per group, qualification marks the top two."""
    sd, ct, cu = w.tables["standings"], w.tables["comps"], w.tables["cups"]
    if not ct.has(cid):
        raise KeyError("competition")
    seasons = sd.col("season")[(sd.col("comp_id") == cid) & (sd.col("grp") > 0)] if sd.n else np.zeros(0)
    if not len(seasons):
        return {"competition_id": cid, "season": None, "groups": [], "note": "No group stage has started yet."}
    season = int(season if season is not None else seasons.max())
    idx = np.nonzero((sd.col("comp_id") == cid) & (sd.col("season") == season) & (sd.col("grp") > 0))[0]
    if not len(idx):
        raise KeyError("season")
    groups = []
    for g in sorted(set(sd.cols["grp"][idx].tolist())):
        gi = idx[sd.cols["grp"][idx] == g]
        pts, gf, ga = (sd.col(c)[gi].astype(np.int64) for c in ("pts", "gf", "ga"))
        o = np.lexsort((sd.col("club_id")[gi], -gf, -(gf - ga), -pts))
        rows = []
        for pos, i in enumerate(gi[o].tolist(), start=1):
            club = int(sd.cols["club_id"][i])
            rows.append({"pos": pos, "club_id": club, "club": _club_name(w, club), "played": int(sd.cols["played"][i]),
                         "won": int(sd.cols["won"][i]), "drawn": int(sd.cols["drawn"][i]), "lost": int(sd.cols["lost"][i]),
                         "gf": int(sd.cols["gf"][i]), "ga": int(sd.cols["ga"][i]), "gd": int(sd.cols["gf"][i] - sd.cols["ga"][i]),
                         "pts": int(sd.cols["pts"][i]), "advances": pos <= 2})
        groups.append({"group": int(g), "name": f"Group {chr(64 + int(g)) if g <= 26 else g}", "rows": rows})
    return {"competition_id": cid, "season": season, "groups": groups,
            "rule": "3 points for a win, 1 for a draw; ties: goal difference, goals for (provisional). Top two advance.",
            "format_origin": "synthetic approximation, not a verified regulation"}


def standings(w: World, cid: int, season: int | None = None, stage: int | None = None) -> dict:
    """Table of one stage of a league competition season (default: the latest stage that has a table). Multi-stage formats
    (formats.py) list their stages; groups are ranked separately (``group``/``pos`` = position inside the group)."""
    from .. import stages as _stages
    sd, ct = w.tables["standings"], w.tables["comps"]
    if not ct.has(cid):
        raise KeyError("competition")
    if ct.cols["kind"][ct.row(cid)] != 0:
        return {"competition_id": cid, "implemented": False, "rows": [], "note": "not simulated yet"}
    seasons = sd.col("season")[sd.col("comp_id") == cid] if sd.n else np.zeros(0)
    if not len(seasons):
        return {"competition_id": cid, "season": None, "rows": [], "note": "No season has started yet for this competition."}
    season = int(season if season is not None else seasons.max())
    sel = (sd.col("comp_id") == cid) & (sd.col("season") == season)
    if not sel.any():
        raise KeyError("season")
    spec = _stages.season_spec(w, cid, season)
    have = sorted(set(sd.col("stage")[sel].tolist()))
    st_t = w.tables["stages"]
    srows = np.nonzero((st_t.col("comp_id") == cid) & (st_t.col("season") == season))[0] if st_t.n else np.zeros(0, dtype=np.int64)
    state = {int(st_t.cols["stage"][r]): int(st_t.cols["state"][r]) for r in srows.tolist()}
    winner = {int(st_t.cols["stage"][r]): int(st_t.cols["winner"][r]) for r in srows.tolist()}
    stage_list = [{"index": i, "id": x["id"], "type": x["type"], "phase": x["phase"], "groups": x.get("groups", 1),
                   "state": ("waiting", "running", "finished")[state[i]] if i in state else "finished",
                   "has_table": i in have, "winner": winner.get(i) or None,
                   "winner_name": _club_name(w, winner[i]) if winner.get(i) else None} for i, x in enumerate(spec["stages"])]
    si = int(stage) if stage is not None else max(have)
    if si not in have:
        raise KeyError("stage")
    sts = spec["stages"][si] if si < len(spec["stages"]) else {"id": "league", "type": "league"}
    rows = []
    for pos, (i, g, gp) in enumerate(_stages.ranking(w, cid, season, si), start=1):
        club = int(sd.cols["club_id"][i])
        rows.append({"pos": gp, "overall": pos, "group": int(g), "club_id": club, "club": _club_name(w, club), "played": int(sd.cols["played"][i]),
                     "won": int(sd.cols["won"][i]), "drawn": int(sd.cols["drawn"][i]), "lost": int(sd.cols["lost"][i]),
                     "gf": int(sd.cols["gf"][i]), "ga": int(sd.cols["ga"][i]), "gd": int(sd.cols["gf"][i] - sd.cols["ga"][i]),
                     "pts": int(sd.cols["pts"][i]), "carried_pts": int(sd.cols["c_pts"][i]), "carried_played": int(sd.cols["c_played"][i])})
    if len({r["group"] for r in rows}) > 1:
        rows.sort(key=lambda r: (r["group"], r["pos"]))
    mt = archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
    msel = (mt.col("comp_id") == cid) & (mt.col("season") == season)
    total_rounds = int(mt.col("round")[msel].max()) if msel.any() else 0
    zones, zstate = _row_zones(w, cid, season, spec)
    for r in rows:
        r["zones"] = zones.get(r["club_id"], [])
    cfg = sts if sts.get("tiebreak") else {"tiebreak": list(DEFAULT_CRITERIA), "points": [3, 1, 0], "h2h_reapply": False}
    return {"competition_id": cid, "season": season, "label": season_label_for(w, cid, season), "rows": rows,
            "rounds": total_rounds, "stage": {"index": si, "id": sts["id"], "type": sts["type"], "groups": sts.get("groups", 1),
                                              "carry": (sts.get("carry") or {}).get("mode", "none")},
            "stages": stage_list, "format": {"key": spec["key"], "name": spec.get("name", spec["key"]), "origin": spec.get("origin")},
            "zones": [{"name": n, "category": _zone_category(n), "label": {"moved_up": "promoted", "moved_down": "relegated"}.get(n, n.replace("_", " "))} for n in sorted({z for v in zones.values() for z in v})],
            "zones_state": zstate,
            "tiebreak": {"points": list(cfg.get("points", [3, 1, 0])), "criteria": list(cfg["tiebreak"]), "labels": [_CRIT_LABEL.get(c, c) for c in cfg["tiebreak"]],
                         "reapply_head_to_head": bool(cfg.get("h2h_reapply")),
                         "between_groups": [c for c in cfg["tiebreak"] if not c.startswith("h2h_")] if sts.get("groups", 1) > 1 else None},
            "rule": _rule_text(cfg)}


DEFAULT_CRITERIA = ("points", "goal_difference", "goals_for", "id_placeholder")
_CRIT_LABEL = {"points": "points", "goal_difference": "goal difference", "goals_for": "goals scored", "fewer_goals_against": "fewer goals conceded",
               "wins": "wins", "away_goals_for": "away goals", "away_wins": "away wins", "points_per_game": "points per game",
               "fewer_losses": "fewer defeats", "h2h_points": "head-to-head points", "h2h_goal_difference": "head-to-head goal difference",
               "h2h_goals_for": "head-to-head goals", "h2h_away_goals_for": "head-to-head away goals", "h2h_wins": "head-to-head wins",
               "lots": "drawing of lots", "id_placeholder": "club id (engine placeholder, no regulation known)"}


def _rule_text(cfg: dict) -> str:
    w_, d_, l_ = cfg.get("points", [3, 1, 0])
    crit = ", ".join(_CRIT_LABEL.get(c, c) for c in cfg["tiebreak"][1:])
    extra = "; head-to-head criteria re-applied to clubs still level" if cfg.get("h2h_reapply") else ""
    return f"{w_} points for a win, {d_} for a draw, {l_} for a defeat; level on points: {crit}{extra}"


def _zone_category(name: str) -> str:
    n = name.lower()
    if n == "moved_up":
        return "promotion"
    if n == "moved_down":
        return "relegation"
    if "relegat" in n and "playoff" not in n:
        return "relegation"
    if "promot" in n:
        return "promotion"
    if "playoff" in n or "barrage" in n or "play_off" in n:
        return "playoff"
    if "europe" in n or "continental" in n:
        return "continental"
    if "champion" in n or "finalist" in n:
        return "title"
    return "other"


def _row_zones(w: World, cid: int, season: int, spec: dict) -> tuple:
    """{club: [zone names]} and the state: "final" = recorded zones of the closed season + the club movements actually applied
    (season_results.move); "projected" = the regulation's zones and the pyramid movements of this division applied to the
    current ranking (knockout-decided zones appear only once decided); "none" = no zone is defined."""
    from .. import stages as _stages
    zt, sr = w.tables["zones"], w.tables["season_results"]
    out: dict = {}
    closed = sr.n and ((sr.col("comp_id") == cid) & (sr.col("season") == season)).any()
    if closed:
        if zt.n:
            for i in np.nonzero((zt.col("comp_id") == cid) & (zt.col("season") == season))[0].tolist():
                if zt.str_cols["zone"][i] != "champion":
                    out.setdefault(int(zt.cols["club_id"][i]), []).append(zt.str_cols["zone"][i])
        for i in np.nonzero((sr.col("comp_id") == cid) & (sr.col("season") == season) & (sr.col("move") != 0))[0].tolist():
            out.setdefault(int(sr.cols["club_id"][i]), []).append("moved_up" if sr.cols["move"][i] > 0 else "moved_down")
        return out, "final"
    zdefs = dict((spec.get("outcome") or {}).get("zones") or {})
    pz = _pyramid_zones(w, cid, season)
    if not zdefs and not pz:
        return out, "none"
    order = _stages.final_order(w, cid, season)
    for name, z in list(zdefs.items()) + pz:
        if isinstance(z, str):                               # the movement uses a zone of the format: already shown by its name
            if z in zdefs:
                continue
            z = zdefs.get(z)
            if z is None:
                continue
        try:
            clubs = _stages.zone_clubs(w, cid, season, z, order)
        except (KeyError, IndexError, ValueError):
            clubs = []
        for c in clubs:
            lst = out.setdefault(int(c), [])
            if name not in lst:
                lst.append(name)
    return out, "projected"


def _pyramid_zones(w: World, cid: int, season: int) -> list:
    """[(zone name, zone def)] the association's pyramid applies to this division: promotion / relegation / play-off places."""
    from .. import pyramid as _py
    ct = w.tables["comps"]
    aid = int(ct.cols["assoc_id"][ct.row(cid)])
    try:
        spec = _py.season_spec(w, aid, season)
    except KeyError:
        return []
    div = next((k for k, d in spec["divisions"].items() if d["comp"] == cid), None)
    if div is None or season in spec["suspended_seasons"]:
        return []
    tier = spec["divisions"][div]["tier"]
    out = []
    for m in spec["movements"]:
        if m["type"] == "direct" and m["from"] == div:
            to = m["to"] if isinstance(m["to"], list) else [m["to"]]
            up = spec["divisions"][to[0]]["tier"] < tier
            out.append(("promotion" if up else "relegation", m["zone"]))
        elif m["type"] != "direct":
            for p in m["participants"]:
                if p["division"] == div:
                    out.append(("promotion_playoff" if m["upper"] != div else "relegation_playoff", p["zone"]))
    return out


def format_info(w: World, cid: int) -> dict:
    """The format and pyramid regulation of a competition with its source and reliability (D: per-section statuses)."""
    from .. import stages as _stages
    spec = _stages.assigned(w, cid)
    rep = w.meta.get("real_formats") or {}
    rec = next((r for r in rep.get("competitions", []) if r.get("comp_id") == cid), None)
    if rec is None:                                          # an inter-division play-off: its regulation is the pyramid's
        for key, py in (w.meta.get("pyramid_registry") or {}).items():
            if any(m.get("comp") == cid for m in py["movements"]):
                prec = next((r for r in rep.get("pyramids", []) if r.get("key") == key), None) or {}
                rec = {"status": prec.get("status", py.get("status", "UNKNOWN")), "season": prec.get("season"), "sections": None,
                       "sources": prec.get("sources", []), "notes": f"Inter-division play-off of the pyramid '{key}' ({py.get('origin')})",
                       "mismatches": prec.get("mismatches", [])}
                break
    default = spec["key"] == "engine-default:double-round-robin"
    status = rec["status"] if rec else ("SYNTHETIC" if default or spec.get("status") == "SYNTHETIC" or spec["key"].startswith("synthetic") else spec.get("status", "UNKNOWN"))
    summary = (f"{status}: {spec.get('origin')}" if not default else
               "SYNTHETIC: engine default (double round robin; tie-break goal difference, goals scored, club id) - no regulation known")
    return {"key": spec["key"], "origin": spec.get("origin"), "status": status, "engine_default": default, "summary": summary,
            "season": rec["season"] if rec else None, "sections": rec["sections"] if rec else None,
            "sources": rec["sources"] if rec else [], "notes": rec["notes"] if rec else None,
            "mismatches": rec["mismatches"] if rec else [], "checked_on": (w.meta.get("real_formats") or {}).get("checked_on") if rec else None}


def stage_bracket(w: World, cid: int, season: int | None = None, stage: int | None = None) -> dict:
    """Knockout stage(s) of a stage-based competition (liguilla, conference brackets, inter-division play-offs)."""
    from .. import stages as _stages
    ct, mt = w.tables["comps"], archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
    if not ct.has(cid):
        raise KeyError("competition")
    m = mt.col("comp_id") == cid if mt.n else np.zeros(0, dtype=bool)
    if not m.any():
        return {"competition_id": cid, "season": None, "stages": [], "note": "No knockout matches yet."}
    season = int(season if season is not None else mt.col("season")[m].max())
    spec = _stages.season_spec(w, cid, season)
    snap = (w.meta.get("season_formats") or {}).get(f"{cid}:{season}") or {}
    out = []
    for si, st in enumerate(spec["stages"]):
        if st["type"] != "knockout" or (stage is not None and si != stage):
            continue
        idx = np.nonzero(m & (mt.col("season") == season) & (mt.col("stage") == si) & (mt.col("tie") != 0))[0]
        rounds = _tie_rounds(w, mt, idx)
        rn = sorted(rounds)
        out.append({"index": si, "id": st["id"], "legs": st["legs"], "final_legs": st["final_legs"], "seeding": st["seeding"],
                    "partial_rounds": st.get("rounds") or None,
                    "rounds": [{"round": r, "name": _ko_round_name(st, i, len(rounds[r])), "ties": rounds[r]} for i, r in enumerate(rn)]})
    seeds = [{"seed": i + 1, "club_id": c, "club": _club_name(w, c)} for i, c in enumerate(snap.get("members") or [])] if ct.cols["kind"][ct.row(cid)] == 4 else []
    return {"competition_id": cid, "season": season, "stages": out, "participants": seeds,
            "note": None if out else "This competition has no knockout stage."}


def _ko_round_name(st: dict, i: int, ties: int) -> str:
    label = st["id"].replace("_", " ").replace("-", " ")
    if st.get("rounds"):                                     # partial knockout (play-in / eliminators): no final
        return f"{label.capitalize()}, round {i + 1}" if st["rounds"] > 1 else label.capitalize()
    return {1: "Final", 2: "Semi-finals", 4: "Quarter-finals"}.get(ties, f"Round of {2 * ties}")


def _tie_rounds(w: World, mt, idx) -> dict:
    byround: dict = {}
    for i in idx[np.argsort(mt.col("day")[idx], kind="stable")].tolist():
        byround.setdefault(int(mt.cols["round"][i]), {}).setdefault(int(mt.cols["tie"][i]), []).append(i)
    out = {}
    for rnd, ties_ in byround.items():
        ties = []
        for t, rows in ties_.items():
            r0 = rows[0]
            a, b = int(mt.cols["home"][r0]), int(mt.cols["away"][r0])
            legs, tot, done = [], {a: 0, b: 0}, True
            for r in rows:
                played = mt.cols["status"][r] == 1
                done &= bool(played)
                h, aw = int(mt.cols["home"][r]), int(mt.cols["away"][r])
                if played:
                    tot[h] += int(mt.cols["hg"][r]); tot[aw] += int(mt.cols["ag"][r])
                legs.append({"match_id": int(mt.id[r]), "date": format_day(int(mt.cols["day"][r])), "home_id": h, "away_id": aw,
                             "played": bool(played), "hg": int(mt.cols["hg"][r]) if played else None, "ag": int(mt.cols["ag"][r]) if played else None,
                             "extra_time": bool(mt.cols["et"][r]), "replay": bool(mt.cols["replay"][r]), "neutral": bool(mt.cols["neutral"][r]),
                             "pens": [int(mt.cols["hpen"][r]), int(mt.cols["apen"][r])] if (mt.cols["hpen"][r] or mt.cols["apen"][r]) else None})
            winner = None
            if done:
                last = rows[-1]
                if tot[a] != tot[b]:
                    winner = a if tot[a] > tot[b] else b
                elif mt.cols["hpen"][last] or mt.cols["apen"][last]:
                    winner = int(mt.cols["home"][last]) if mt.cols["hpen"][last] > mt.cols["apen"][last] else int(mt.cols["away"][last])
            ties.append({"tie": t, "a_id": a, "a": _club_name(w, a), "b_id": b, "b": _club_name(w, b), "legs": legs,
                         "aggregate": [tot[a], tot[b]] if done and len(rows) > 1 else None, "winner_id": winner,
                         "winner": _club_name(w, winner) if winner else None})
        out[rnd] = ties
    return out


def pyramid_view(w: World, aid: int) -> dict:
    """The association's pyramid for its current/next season: divisions by tier, movements, eligibility, source/status."""
    from .. import pyramid as _py
    at, ct, cl = w.tables["assocs"], w.tables["comps"], w.tables["clubs"]
    if not at.has(aid):
        raise KeyError("association")
    season = int(at.cols["season_year"][at.row(aid)])
    key = (w.meta.get("assoc_pyramids") or {}).get(str(int(aid)))
    spec = w.meta["pyramid_registry"][key] if key else _py.default_spec(w, aid)
    if not spec["divisions"]:
        return {"assoc_id": aid, "key": spec["key"], "status": spec["status"], "origin": spec["origin"], "tiers": [], "movements": [],
                "note": "No league divisions in this association (clubs may play in another association's pyramid)."}
    divs = {}
    for k, d in spec["divisions"].items():
        c = d["comp"]
        divs[k] = {"id": k, "comp_id": c, "name": ct.str_cols["name"][ct.row(c)] if ct.has(c) else k, "tier": d["tier"],
                   "regions": d.get("regions") or [], "closed": bool(d.get("closed")),
                   "clubs": int(((cl.col("comp_id") == c) & (cl.col("alive") == 1)).sum())}
    tiers = []
    for t in sorted({d["tier"] for d in divs.values()}):
        tiers.append({"tier": t, "divisions": [d for d in divs.values() if d["tier"] == t]})

    def zdesc(z):
        if isinstance(z, str):
            return z.replace("_", " ")
        if "pos" in z:
            return f"places {z['pos'][0]}-{z['pos'][1]}" if z["pos"][0] != z["pos"][1] else f"place {z['pos'][0]}"
        if "from_bottom" in z:
            a, b = z["from_bottom"]
            return f"bottom {b}" if a == 1 else f"{a}{'th' if a > 3 else ('st', 'nd', 'rd')[a - 1]} to {b}th from bottom"
        return ", ".join(f"{k}: {v}" for k, v in z.items())
    mv = []
    for m in spec["movements"]:
        if m["type"] == "direct":
            to = m["to"] if isinstance(m["to"], list) else [m["to"]]
            mv.append({"id": m["id"], "type": "direct", "from": divs[m["from"]]["name"], "to": [divs[x]["name"] for x in to],
                       "zone": zdesc(m["zone"]), "assign": m.get("assign") if len(to) > 1 else None, "if_ineligible": m["if_ineligible"]})
        else:
            mv.append({"id": m["id"], "type": "playoff", "comp_id": m.get("comp"), "name": ct.str_cols["name"][ct.row(m["comp"])] if m.get("comp") else m["id"],
                       "upper": divs[m["upper"]]["name"], "participants": [f"{divs[p['division']]['name']}: {zdesc(p['zone'])}" for p in m["participants"]],
                       "if_ineligible": m["if_ineligible"]})
    inside = {d["comp_id"] for d in divs.values()}
    outside = [{"comp_id": int(c), "name": ct.str_cols["name"][ct.row(int(c))], "tier": int(ct.cols["tier"][ct.row(int(c))]),
                "clubs": int(((cl.col("comp_id") == int(c)) & (cl.col("alive") == 1)).sum())}
               for c in ct.ids()[(ct.col("assoc_id") == aid) & (ct.col("kind") == 0)].tolist() if int(c) not in inside]
    return {"assoc_id": aid, "key": spec["key"], "status": spec.get("status", "UNKNOWN"), "origin": spec.get("origin"),
            "engine_default": spec["key"] == _py.DEFAULT_KEY, "tiers": tiers, "outside": sorted(outside, key=lambda x: (x["tier"], x["name"])), "movements": mv, "eligibility": spec["eligibility"],
            "suspended_seasons": spec["suspended_seasons"], "rebalance": spec["rebalance"], "season": season or None}


def matches(w: World, cid: int, season: int | None = None, rnd: int = 0, club: int = 0, page: int = 1, size: int = 50) -> dict:
    mt = archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
    if not mt.n:
        return {"total": 0, "rows": [], "page": 1, "size": size}
    sel = mt.col("comp_id") == cid
    if season is None:
        ss = mt.col("season")[sel]
        season = int(ss.max()) if len(ss) else 0
    sel &= mt.col("season") == season
    if rnd:
        sel &= mt.col("round") == rnd
    if club:
        sel &= (mt.col("home") == club) | (mt.col("away") == club)
    idx = np.nonzero(sel)[0]
    idx = idx[np.argsort(mt.col("day")[idx], kind="stable")]
    page, size, off = page_args(page, size)
    rows = []
    for i in idx[off:off + size].tolist():
        played = mt.cols["status"][i] == 1
        rows.append({"id": int(mt.id[i]), "round": int(mt.cols["round"][i]), "date": format_day(int(mt.cols["day"][i])),
                     "home_id": int(mt.cols["home"][i]), "home": _club_name(w, int(mt.cols["home"][i])),
                     "away_id": int(mt.cols["away"][i]), "away": _club_name(w, int(mt.cols["away"][i])),
                     "played": bool(played), "hg": int(mt.cols["hg"][i]) if played else None,
                     "ag": int(mt.cols["ag"][i]) if played else None,
                     "extra_time": bool(mt.cols["et"][i]),
                     "pens": [int(mt.cols["hpen"][i]), int(mt.cols["apen"][i])] if (mt.cols["hpen"][i] or mt.cols["apen"][i]) else None})
    return {"total": int(len(idx)), "page": page, "size": size, "season": season, "rows": rows}


def scorers(w: World, cid: int, season: int | None = None, limit: int = 20) -> dict:
    ps, mt = archive.view(w, "pstats", where=lambda c: c["comp_id"] == cid), archive.view(w, "matches", where=lambda c: c["comp_id"] == cid)
    sel = ps.col("comp_id") == cid
    if season is None:
        ss = ps.col("season")[sel]
        season = int(ss.max()) if len(ss) else 0
    sel &= ps.col("season") == season
    idx = np.nonzero(sel & (ps.col("goals") > 0))[0]
    o = np.lexsort((ps.col("minutes")[idx], -ps.col("assists")[idx].astype(int), -ps.col("goals")[idx].astype(int)))
    pt = w.tables["persons"]
    rows = []
    for i in idx[o][:limit].tolist():
        pid = int(ps.cols["person_id"][i])
        rows.append({"person_id": pid, "name": pt.str_cols["name"][pt.row(pid)], "club_id": int(ps.cols["club_id"][i]),
                     "club": _club_name(w, int(ps.cols["club_id"][i])),
                     **_line(ps, i)})
    return {"season": season, "rows": rows}


# ------------------------------------------------------------------------------------------------------ clubs
def clubs(w: World, assoc: int = 0, comp: int = 0, q: str = "", sort: str = "name", order: str = "asc", page: int = 1, size: int = 50,
          first: bool = False) -> dict:
    cl = w.tables["clubs"]
    mask = np.ones(cl.n, dtype=bool)
    if first:                                               # clubs a person can work for: not their youth and reserve sides
        mask &= (cl.col("team_type") == 0) & (cl.col("alive") == 1)
    if assoc:
        mask &= cl.col("assoc_id") == assoc
    if comp:
        mask &= cl.col("comp_id") == comp
    if q:
        ql = q.lower()
        mask &= np.array([ql in n.lower() for n in cl.str_cols["name"]], dtype=bool)
    idx = np.nonzero(mask)[0]
    keys = {"name": np.array(cl.str_cols["name"], dtype=object)[idx], "reputation": cl.col("reputation")[idx]}
    if sort not in keys:
        raise BadRequest(f"cannot sort by {sort}")
    o = np.argsort(keys[sort], kind="stable")
    if order == "desc":
        o = o[::-1]
    page, size, off = page_args(page, size)
    ct = w.tables["comps"]
    rows = []
    for r in idx[o][off:off + size].tolist():
        c = int(cl.cols["comp_id"][r])
        rows.append({"id": int(cl.id[r]), "name": cl.str_cols["name"][r], "assoc_id": int(cl.cols["assoc_id"][r]),
                     "assoc": _assoc_name(w, int(cl.cols["assoc_id"][r])), "comp_id": c,
                     "competition": ct.str_cols["name"][ct.row(c)] if c and ct.has(c) else "",
                     "reputation": int(cl.cols["reputation"][r])})
    return {"total": int(len(idx)), "page": page, "size": size, "rows": rows}


def squad(w: World, club_id: int, views: Views) -> list:
    pt = w.tables["persons"]
    rows = np.nonzero((pt.col("club_id") == club_id) & (pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE))[0]
    return _player_rows(w, rows, with_stats=True)


def club_profile(w: World, cid: int, views: Views) -> dict:
    cl, pt, ct = w.tables["clubs"], w.tables["persons"], w.tables["comps"]
    if not cl.has(cid):
        raise KeyError("club")
    r = cl.row(cid)
    comp = int(cl.cols["comp_id"][r])
    mg = np.nonzero((pt.col("club_id") == cid) & (pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE))[0]
    staff = [{"id": int(pt.id[i]), "name": pt.str_cols["name"][i], "role": STAFF_ROLE_NAMES.get(int(pt.cols["staff_role"][i]), "Staff"),
              "age": int(age_years(pt.col("birth_day")[i:i + 1], w.calendar.today)[0])} for i in mg.tolist()]
    out = {"id": cid, "name": cl.str_cols["name"][r], "assoc_id": int(cl.cols["assoc_id"][r]),
           "assoc": _assoc_name(w, int(cl.cols["assoc_id"][r])), "comp_id": comp or None,
           "competition": ct.str_cols["name"][ct.row(comp)] if comp and ct.has(comp) else None,
           "reputation": int(cl.cols["reputation"][r]), "staff": staff, "origin": ORIGIN_LABELS[int(cl.cols["origin"][r])],
           "finance": {"implemented": True, "note": "See the Finances tab."},
           "transfers": {"implemented": False}}
    sq = np.nonzero((pt.col("club_id") == cid) & (pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE))[0]
    n_real = int((pt.col("origin")[sq] != 0).sum())
    n_syn = int(len(sq) - n_real)
    club_real = int(cl.cols["origin"][r]) == 1
    out["completeness"] = {
        "category": ("synthetic club" if not club_real else "real club, real squad" if n_syn == 0 and n_real else
                     "real club, synthetic squad" if n_real == 0 else "real club, partly real squad"),
        "real_players": n_real, "synthetic_players": n_syn,
        "note": "Real = from imported provider data (ability is still an estimate). Synthetic players are generated to fill squads and are not real people."}
    cov = next((c for c in w.meta.get("club_registry_coverage", []) if c.get("club_id") == cid), None)
    if cov:       # registered club whose pyramid division is not in the data: shown explicitly, never hidden
        out["coverage"] = {"status": cov["status"], "note": cov.get("note"), "source": cov.get("source"), "squad": cov.get("squad")}
    # latest season position
    if comp and w.tables["standings"].n:
        st = standings(w, comp)
        out["table"] = next(({"season": st["season"], "label": st["label"], "row": row} for row in st["rows"] if row["club_id"] == cid), None)
    out["recent_matches"] = _club_matches(w, cid, 8)
    return out


def _club_matches(w: World, cid: int, limit: int) -> list:
    mt = archive.view(w, "matches", where=lambda c: (c["home"] == cid) | (c["away"] == cid))
    if not mt.n:
        return []
    played = np.nonzero(((mt.col("home") == cid) | (mt.col("away") == cid)) & (mt.col("status") == 1))[0]
    played = played[np.argsort(mt.col("day")[played], kind="stable")][-limit:][::-1]
    return [{"id": int(mt.id[i]), "date": format_day(int(mt.cols["day"][i])), "comp_id": int(mt.cols["comp_id"][i]),
             "home": _club_name(w, int(mt.cols["home"][i])), "away": _club_name(w, int(mt.cols["away"][i])),
             "home_id": int(mt.cols["home"][i]), "away_id": int(mt.cols["away"][i]),
             "hg": int(mt.cols["hg"][i]), "ag": int(mt.cols["ag"][i])} for i in played.tolist()]


# ------------------------------------------------------------------------------------------------------ people
_SUMMED = ("apps", "starts", "minutes", "goals", "assists", "shots", "sot", "xg", "xa", "passes", "passes_ok", "key_passes",
           "dribbles", "dribbles_ok", "tackles", "interceptions", "duels", "duels_won", "yellow", "red", "saves", "conceded",
           "clean_sheets")


def _line(ps, i: int) -> dict:
    """The public statistics of one pstats row (average rating None before the match engine recorded any)."""
    d = {n: (round(float(ps.cols[n][i]), 2) if n in ("xg", "xa") else int(ps.cols[n][i])) for n in _SUMMED}
    rated = int(ps.cols["rated"][i])
    d["rating"] = round(float(ps.cols["rating_sum"][i]) / rated, 2) if rated else None
    return d


def _availability(w: World, r: int) -> dict:
    """Injuries and suspensions are public knowledge; fatigue is not shown."""
    pt, ct = w.tables["persons"], w.tables["comps"]
    out = {"injured_until": None, "suspended": None}
    if int(pt.cols["inj_until"][r]) > w.calendar.today:
        out["injured_until"] = format_day(int(pt.cols["inj_until"][r]))
    c = int(pt.cols["ban_comp"][r])
    if int(pt.cols["ban"][r]) > 0 and ct.has(c):
        out["suspended"] = {"matches": int(pt.cols["ban"][r]), "competition": ct.str_cols["name"][ct.row(c)]}
    return out


def _stats_for(w: World, pids: np.ndarray) -> dict:
    """Club football of the latest season, as squad and player lists show it: caps are on the player's own page."""
    ps = archive.view(w, "pstats", where=lambda c: np.isin(c["person_id"], pids))
    out: dict = {}
    if not ps.n or not len(pids):
        return out
    nt = w.tables["nteams"]
    idx = np.nonzero(np.isin(ps.col("person_id"), pids) & ~np.isin(ps.col("club_id"), nt.ids()))[0]
    if not len(idx):
        return out
    seasons = ps.col("season")[idx]
    latest = int(seasons.max())
    for i in idx.tolist():
        if ps.cols["season"][i] == latest:
            d = out.setdefault(int(ps.cols["person_id"][i]), {"season": latest, "apps": 0, "goals": 0, "assists": 0,
                                                              "minutes": 0, "_sum": 0.0, "_n": 0})
            for n in ("apps", "goals", "assists", "minutes"):
                d[n] += int(ps.cols[n][i])
            d["_sum"] += float(ps.cols["rating_sum"][i]); d["_n"] += int(ps.cols["rated"][i])
    for d in out.values():
        total, n = d.pop("_sum"), d.pop("_n")
        d["rating"] = round(total / n, 2) if n else None
    return out


def _player_rows(w: World, rows: np.ndarray, with_stats: bool = False) -> list:
    pt = w.tables["persons"]
    if not len(rows):
        return []
    ids = pt.ids()[rows]
    ages = age_years(pt.col("birth_day")[rows], w.calendar.today)
    perc = perceived_rating(w, rows)
    stats = _stats_for(w, ids) if with_stats else {}
    out = []
    for j, r in enumerate(rows.tolist()):
        club = int(pt.cols["club_id"][r])
        d = {"id": int(ids[j]), "name": pt.str_cols["name"][r], "age": int(ages[j]), "position": POSITIONS[int(pt.cols["position"][r])],
             "nation_id": int(pt.cols["nation_assoc"][r]), "nation": _assoc_name(w, int(pt.cols["nation_assoc"][r])),
             "club_id": club or None, "club": _club_name(w, club) or None, "perceived": int(perc[j]),
             "status": status_label(int(pt.cols["role"][r]), int(pt.cols["status"][r]))}
        if with_stats:
            d["season_stats"] = stats.get(int(ids[j]))
            d["availability"] = _availability(w, r)
        out.append(d)
    return out


def players(w: World, views: Views, q: str = "", nation: int = 0, confed: int = 0, club: int = 0, comp: int = 0,
            position: str = "", age_min: int = 0, age_max: int = 0, perceived_min: int = 0, status: str = "active",
            sort: str = "name", order: str = "asc", page: int = 1, size: int = 50) -> dict:
    if sort not in SORTS:
        raise BadRequest(f"cannot sort by {sort}")
    pt, cl, at = w.tables["persons"], w.tables["clubs"], w.tables["assocs"]
    role, st = pt.col("role"), pt.col("status")
    if status == "active":
        mask = (role == ROLE_PLAYER) & (st == ACTIVE)
    elif status == "free":
        mask = (role == ROLE_PLAYER) & (st == ACTIVE) & (pt.col("club_id") == 0) & (pt.col("released_day") > 0)
    elif status == "former":
        mask = role == ROLE_FORMER_PLAYER
    elif status == "dormant":
        mask = (role == ROLE_PLAYER) & (st == DORMANT)
    elif status == "all":
        mask = (role == ROLE_PLAYER) | (role == ROLE_FORMER_PLAYER)
    else:
        raise BadRequest("status must be active|free|dormant|former|all")
    if nation:
        mask &= pt.col("nation_assoc") == nation
    if confed:
        ids_in = at.ids()[at.col("confed_id") == confed]
        mask &= np.isin(pt.col("nation_assoc"), ids_in)
    if club:
        mask &= pt.col("club_id") == club
    if comp:
        club_ids = cl.ids()[cl.col("comp_id") == comp]
        mask &= np.isin(pt.col("club_id"), club_ids)
    if position:
        if position not in POSITIONS[:4]:
            raise BadRequest("position must be GK|DEF|MID|FWD")
        mask &= pt.col("position") == POSITIONS.index(position)
    ages = None
    if age_min or age_max:
        idx0 = np.nonzero(mask)[0]
        ages = np.zeros(pt.n, dtype=np.int16)
        ages[idx0] = age_years(pt.col("birth_day")[idx0], w.calendar.today)
        if age_min:
            mask &= ages >= age_min
        if age_max:
            mask &= ages <= age_max
    if perceived_min:
        idx0 = np.nonzero(mask)[0]
        pm = np.zeros(pt.n, dtype=bool)
        pm[idx0] = perceived_rating(w, idx0) >= perceived_min
        mask &= pm
    if q:
        mask &= views.name_mask(q)
    idx = np.nonzero(mask)[0]
    if sort == "name":
        views._ensure_names()
        key = views.name_rank[idx]
    elif sort == "age":
        key = -pt.col("birth_day")[idx].astype(np.int64)
    elif sort == "position":
        key = pt.col("position")[idx].astype(np.int64)
    else:
        key = perceived_rating(w, idx).astype(np.int64)
    o = np.lexsort((pt.ids()[idx], key))
    if order == "desc":
        o = o[::-1]
    page, size, off = page_args(page, size)
    return {"total": int(len(idx)), "page": page, "size": size, "rows": _player_rows(w, idx[o][off:off + size], with_stats=True)}


def staff(w: World, q: str = "", club: int = 0, role: str = "", page: int = 1, size: int = 50) -> dict:
    pt = w.tables["persons"]
    mask = (pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE)
    if club:
        mask &= pt.col("club_id") == club
    if role:
        rid = {v.lower(): k for k, v in STAFF_ROLE_NAMES.items()}.get(role.lower())
        if rid is None:
            raise BadRequest("unknown staff role")
        mask &= pt.col("staff_role") == rid
    if q:
        ql = q.lower()
        mask &= np.array([ql in n.lower() for n in pt.str_cols["name"]], dtype=bool)
    idx = np.nonzero(mask)[0]
    page, size, off = page_args(page, size)
    rows = []
    for r in idx[off:off + size].tolist():
        rows.append({"id": int(pt.id[r]), "name": pt.str_cols["name"][r], "role": STAFF_ROLE_NAMES.get(int(pt.cols["staff_role"][r]), "Staff"),
                     "age": int(age_years(pt.col("birth_day")[r:r + 1], w.calendar.today)[0]),
                     "club_id": int(pt.cols["club_id"][r]) or None, "club": _club_name(w, int(pt.cols["club_id"][r])) or None,
                     "nation": _assoc_name(w, int(pt.cols["nation_assoc"][r]))})
    return {"total": int(len(idx)), "page": page, "size": size, "rows": rows}


def person_profile(w: World, pid: int) -> dict:
    pt = w.tables["persons"]
    if not pt.has(pid):
        raise KeyError("person")
    r = pt.row(pid)
    role, status = int(pt.cols["role"][r]), int(pt.cols["status"][r])
    age = int(age_years(pt.col("birth_day")[r:r + 1], w.calendar.today)[0])
    club = int(pt.cols["club_id"][r])
    base = {"id": pid, "name": pt.str_cols["name"][r], "age": age, "born": format_day(int(pt.cols["birth_day"][r])),
            "nation_id": int(pt.cols["nation_assoc"][r]), "nation": _assoc_name(w, int(pt.cols["nation_assoc"][r])),
            "club_id": club or None, "club": _club_name(w, club) or None, "status": status_label(role, status),
            "kind": "staff" if role == ROLE_STAFF else "player", "data_origin": w.meta.get("data_origin", "unknown"),
            "origin": ORIGIN_LABELS[int(pt.cols["origin"][r])],
            "origin_note": ORIGIN_NOTES[int(pt.cols["origin"][r])]}
    ps = archive.view(w, "pstats", where=lambda c: c["person_id"] == pid)
    hist = []
    if ps.n:
        for i in np.nonzero(ps.col("person_id") == pid)[0].tolist():
            c = int(ps.cols["comp_id"][i]); ct = w.tables["comps"]
            hist.append({"season": int(ps.cols["season"][i]), "label": season_label_for(w, c, int(ps.cols["season"][i])),
                         "club_id": int(ps.cols["club_id"][i]), "club": _club_name(w, int(ps.cols["club_id"][i])),
                         "comp_id": c, "competition": ct.str_cols["name"][ct.row(c)],
                         **_line(ps, i)})
        hist.sort(key=lambda h: (h["season"], h["comp_id"]), reverse=True)
    base["season_history"] = hist
    if role == ROLE_PLAYER and status == ACTIVE and not club and pt.cols["released_day"][r]:
        base["status"] = "Free agent"
        base["free_since"] = format_day(int(pt.cols["released_day"][r]))
    base["availability"] = _availability(w, r) if role == ROLE_PLAYER else None
    mp, mt = w.tables["mplayers"], w.tables["matches"]
    recent = np.nonzero(mp.col("person_id") == pid)[0]
    recent = recent[np.argsort(mp.col("day")[recent], kind="stable")][-10:][::-1]
    base["recent_matches"] = []
    for k in recent.tolist():
        i = int(np.nonzero(mt.ids() == mp.cols["match_id"][k])[0][0])
        base["recent_matches"].append({"id": int(mt.id[i]), "date": format_day(int(mt.cols["day"][i])),
                                       "home": _club_name(w, int(mt.cols["home"][i])), "away": _club_name(w, int(mt.cols["away"][i])),
                                       "hg": int(mt.cols["hg"][i]), "ag": int(mt.cols["ag"][i]),
                                       "minutes": int(mp.cols["minutes"][k]), "goals": int(mp.cols["goals"][k]),
                                       "assists": int(mp.cols["assists"][k]), "rating": round(int(mp.cols["rating"][k]) / 10, 1)})
    cz = w.tables["citizen"]
    cit = [{"assoc_id": int(a), "nation": _assoc_name(w, int(a)), "basis": {0: "birth", 1: "parent", 2: "grandparent", 3: "residence", 4: "provider-reported"}.get(int(b), "other")}
           for p, a, b in zip(cz.col("person_id"), cz.col("assoc_id"), cz.col("basis")) if int(p) == pid] if cz.n else []
    base["citizenships"] = [{"assoc_id": base["nation_id"], "nation": base["nation"], "basis": "primary"}] + cit
    nt = w.tables["nteams"]
    intl = []
    if ps.n and nt.n:
        for i in np.nonzero((ps.col("person_id") == pid) & np.isin(ps.col("club_id"), nt.ids()))[0].tolist():
            intl.append((int(ps.cols["club_id"][i]), int(ps.cols["comp_id"][i]), int(ps.cols["apps"][i]), int(ps.cols["goals"][i]), int(ps.cols["minutes"][i])))
    teams: dict = {}
    for t, c, ap, g, mi in intl:
        a = teams.setdefault(t, {"team_id": t, "nation": _club_name(w, t), "caps": 0, "goals": 0, "minutes": 0})
        a["caps"] += ap; a["goals"] += g; a["minutes"] += mi
    base["international"] = {"teams": list(teams.values()), "caps": sum(a["caps"] for a in teams.values()),
                             "goals": sum(a["goals"] for a in teams.values()),
                             "rule": "Friendlies never bind a player to a team; the first competitive appearance does (simplified, not FIFA's full rules)."}
    if role == ROLE_STAFF and int(pt.cols["staff_role"][r]) == 4 and nt.n:
        s = np.nonzero(nt.col("coach") == pid)[0]
        base["coach_of"] = {"team_id": int(nt.id[s[0]]), "nation": _club_name(w, int(nt.id[s[0]]))} if len(s) else None
    from .. import scouting as _sc, director as _D
    if _D.career(w) is not None and _D.user_club_id(w):
        v = _sc.report(w, pid)
        base["scouting"] = {"implemented": True, "report": v, "note": "Your scouts' estimates. They can be wrong and can disagree; more viewings narrow the range but never remove a scout's own bias."}
    else:
        base["scouting"] = {"implemented": False, "note": "Start a career to get scouting reports; only public information is shown."}
    if role == ROLE_STAFF:
        base["role"] = STAFF_ROLE_NAMES.get(int(pt.cols["staff_role"][r]), "Staff")
    else:
        base["position"] = POSITIONS[int(pt.cols["position"][r])]
        from .careers import development_view
        base["development"] = development_view(w, pid)
        base["perceived"] = int(perceived_rating(w, np.array([r]))[0])
        base["perceived_note"] = "Public perceived rating (1-20). It is an opinion: the less a player is seen, the further it can be from the truth."
        shown = base["perceived"]
        base["profile"] = dna.public_profile(w, pid, shown - float(pt.cols["ability"][r]) / 10.0)
        age = (w.calendar.today - int(pt.cols["birth_day"][r])) / 365.25
        # an outlook from PUBLIC facts only (age and public rating): the hidden potential is not an input
        base["profile"]["outlook"] = [shown, int(min(20, shown + max(0.0, round((24 - age) * 0.8))))]
        if status == RETIRED or role == ROLE_FORMER_PLAYER:
            base["retired_on"] = format_day(int(pt.cols["retired_day"][r])) if pt.cols["retired_day"][r] else None
    return base


def search(w: World, views: Views, q: str, limit: int = 6) -> dict:
    q = q.strip()
    if len(q) < 2:
        return {"query": q, "groups": []}
    ql = q.lower()
    groups = []
    at, ct, cl = w.tables["assocs"], w.tables["comps"], w.tables["clubs"]
    a = [(int(at.id[i]), at.str_cols["name"][i]) for i in range(at.n) if ql in at.str_cols["name"][i].lower() or ql == at.str_cols["code"][i].lower()][:limit]
    c = [(int(ct.id[i]), ct.str_cols["name"][i]) for i in range(ct.n) if ql in ct.str_cols["name"][i].lower()][:limit]
    k = []
    for i, n in enumerate(cl.str_cols["name"]):
        if ql in n.lower():
            k.append((int(cl.id[i]), n))
            if len(k) >= limit:
                break
    groups.append({"type": "association", "items": [{"id": i, "name": n} for i, n in a]})
    groups.append({"type": "competition", "items": [{"id": i, "name": n} for i, n in c]})
    groups.append({"type": "club", "items": [{"id": i, "name": n} for i, n in k]})
    pl = players(w, views, q=q, status="all", size=limit)
    groups.append({"type": "player", "total": pl["total"], "items": [{"id": p["id"], "name": p["name"], "extra": f'{p["position"]}, {p["club"] or "no club"}'} for p in pl["rows"]]})
    pt = w.tables["persons"]
    sm = (pt.col("role") == ROLE_STAFF) & views.name_mask(q)
    sidx = np.nonzero(sm)[0][:limit]
    groups.append({"type": "staff", "items": [{"id": int(pt.id[i]), "name": pt.str_cols["name"][i]} for i in sidx.tolist()]})
    return {"query": q, "groups": [g for g in groups if g["items"]]}
