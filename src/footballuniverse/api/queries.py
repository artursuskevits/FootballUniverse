"""Read-side queries over the LIVE world state, with the visibility layer.

Hidden attributes (true ability, potential) are never returned, filterable or sortable. What the public sees is a
*perceived* 1-20 rating: coarse true ability plus a fixed per-person error of up to +-3 (public opinion, not truth).
Scouting reports are not implemented yet and are marked as such in every profile.
"""
from __future__ import annotations

import numpy as np

from ..calendar import age_years, day_to_date, format_day
from ..calendars import season_label
from ..competitions import FORM_NAMES, season_label_for
from ..state import (ACTIVE, POSITIONS, RETIRED, ROLE_FORMER_PLAYER, ROLE_PLAYER, ROLE_STAFF, STAFF_DIRECTOR,
                     STAFF_MANAGER, STAFF_SCOUT, World)

STAFF_ROLE_NAMES = {STAFF_MANAGER: "Manager", STAFF_SCOUT: "Scout", STAFF_DIRECTOR: "Director of football", 4: "National team head coach"}
KIND_NAMES = ("league", "cup", "continental", "international")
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


def perceived_rating(ids: np.ndarray, ability: np.ndarray) -> np.ndarray:
    """Public perceived rating 1-20 (int). Deterministic error in [-3, +3] per person; never the true ability."""
    h = (ids.astype(np.uint64) * np.uint64(11400714819323198485)) >> np.uint64(54)
    noise = (h.astype(np.float64) / 1024.0 - 0.5) * 6.0
    return np.clip(np.rint(ability.astype(np.float64) / 10.0 + noise), 1, 20).astype(np.int16)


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
        return "active" if status == ACTIVE else "retired"
    if role == ROLE_FORMER_PLAYER:
        return "former player"
    return "active" if status == ACTIVE else "retired"


# ------------------------------------------------------------------------------------------------------ world level
def world_status(w: World) -> dict:
    pt = w.tables["persons"]
    return {"date": format_day(w.calendar.today), "day": w.calendar.today, "seed": w.seed,
            "data_origin": w.meta.get("data_origin", "unknown"), "generator": w.meta.get("generator", {}),
            "real_data": w.meta.get("real_data"),
            "counts": {"confederations": w.tables["confeds"].n, "associations": w.tables["assocs"].n,
                       "competitions": w.tables["comps"].n, "clubs": w.tables["clubs"].n, "persons": pt.n,
                       "players_active": int(((pt.col("role") == ROLE_PLAYER) & (pt.col("status") == ACTIVE)).sum()),
                       "matches_played": int((w.tables["matches"].col("status") == 1).sum()),
                       "matches_scheduled": int((w.tables["matches"].col("status") == 0).sum())},
            "poisoned": w.poisoned}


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
                      "tier": int(ct.cols["tier"][cr]), "simulated": bool(ct.cols["kind"][cr] in (0, 1)),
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
           "assoc_id": aid or None, "assoc": _assoc_name(w, aid), "simulated": kind in (0, 1, 2) or (kind == 3 and _has_matches(w, cid)),
           "layout": {0: "league", 1: "cup", 2: "groups_cup"}.get(kind, "matches"),
           "origin": ORIGIN_LABELS[int(ct.cols["origin"][r])]}
    # existence of the real competition and reliability of its game format are different things
    out["existence"] = ("exists in reality (from imported league data)" if int(ct.cols["origin"][r]) == 1 and kind == 0 else
                        "synthetic competition" if int(ct.cols["origin"][r]) == 0 else "exists in reality")
    out["format_reliability"] = "synthetic approximation of the game format (real regulations are not imported yet)"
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
    if kind != 0:
        out["note"] = "This competition type is not simulated yet. No fixtures, tables or statistics exist for it."
        return out
    sd, sr, mt = w.tables["standings"], w.tables["season_results"], w.tables["matches"]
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
    mt = w.tables["matches"]
    return bool(mt.n and (mt.col("comp_id") == cid).any())


def _international_profile(w: World, cid: int, out: dict) -> dict:
    """World Championship / continental championships (groups + knockout), their qualifiers, and friendlies."""
    ct, cu, mt = w.tables["comps"], w.tables["cups"], w.tables["matches"]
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
    nt, at, pt, mt, ct = w.tables["nteams"], w.tables["assocs"], w.tables["persons"], w.tables["matches"], w.tables["comps"]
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
                          "perceived": int(perceived_rating(pt.ids()[pr:pr + 1], pt.col("ability")[pr:pr + 1])[0])})
        squad.sort(key=lambda p: (-p["perceived"], p["name"]))
    out["squad"] = squad
    out["squad_note"] = "Current call-up (international windows only); players stay registered with their clubs." if squad else "No squad is called up right now (outside an international window)."
    ps = w.tables["pstats"]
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
    out["recent_matches"] = [{"date": format_day(int(mt.cols["day"][i])), "comp_id": int(mt.cols["comp_id"][i]),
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
    ct, cu, mt = w.tables["comps"], w.tables["cups"], w.tables["matches"]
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
    mt = w.tables["matches"]
    msel = (mt.col("comp_id") == cid) & (mt.col("season") == season)
    total_rounds = int(mt.col("round")[msel].max()) if msel.any() else 0
    return {"competition_id": cid, "season": season, "label": season_label_for(w, cid, season), "rows": rows,
            "rounds": total_rounds, "stage": {"index": si, "id": sts["id"], "type": sts["type"],
                                              "carry": (sts.get("carry") or {}).get("mode", "none")},
            "stages": stage_list, "format": {"key": spec["key"], "name": spec.get("name", spec["key"]), "origin": spec.get("origin")},
            "rule": "3 points for a win, 1 for a draw; ties: goal difference, goals for, club id (provisional; head-to-head not implemented)"}


def matches(w: World, cid: int, season: int | None = None, rnd: int = 0, club: int = 0, page: int = 1, size: int = 50) -> dict:
    mt = w.tables["matches"]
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
    ps, mt = w.tables["pstats"], w.tables["matches"]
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
                     "club": _club_name(w, int(ps.cols["club_id"][i])), "goals": int(ps.cols["goals"][i]),
                     "assists": int(ps.cols["assists"][i]), "apps": int(ps.cols["apps"][i])})
    return {"season": season, "rows": rows}


# ------------------------------------------------------------------------------------------------------ clubs
def clubs(w: World, assoc: int = 0, comp: int = 0, q: str = "", sort: str = "name", order: str = "asc", page: int = 1, size: int = 50) -> dict:
    cl = w.tables["clubs"]
    mask = np.ones(cl.n, dtype=bool)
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
           "finance": {"implemented": False, "note": "Club finances are a placeholder and are not shown."},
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
    mt = w.tables["matches"]
    if not mt.n:
        return []
    played = np.nonzero(((mt.col("home") == cid) | (mt.col("away") == cid)) & (mt.col("status") == 1))[0]
    played = played[np.argsort(mt.col("day")[played], kind="stable")][-limit:][::-1]
    return [{"date": format_day(int(mt.cols["day"][i])), "comp_id": int(mt.cols["comp_id"][i]),
             "home": _club_name(w, int(mt.cols["home"][i])), "away": _club_name(w, int(mt.cols["away"][i])),
             "home_id": int(mt.cols["home"][i]), "away_id": int(mt.cols["away"][i]),
             "hg": int(mt.cols["hg"][i]), "ag": int(mt.cols["ag"][i])} for i in played.tolist()]


# ------------------------------------------------------------------------------------------------------ people
def _stats_for(w: World, pids: np.ndarray) -> dict:
    ps = w.tables["pstats"]
    out: dict = {}
    if not ps.n or not len(pids):
        return out
    idx = np.nonzero(np.isin(ps.col("person_id"), pids))[0]
    if not len(idx):
        return out
    seasons = ps.col("season")[idx]
    latest = int(seasons.max())
    for i in idx.tolist():
        if ps.cols["season"][i] == latest:
            d = out.setdefault(int(ps.cols["person_id"][i]), {"season": latest, "apps": 0, "goals": 0, "assists": 0})
            d["apps"] += int(ps.cols["apps"][i]); d["goals"] += int(ps.cols["goals"][i]); d["assists"] += int(ps.cols["assists"][i])
    return out


def _player_rows(w: World, rows: np.ndarray, with_stats: bool = False) -> list:
    pt = w.tables["persons"]
    if not len(rows):
        return []
    ids = pt.ids()[rows]
    ages = age_years(pt.col("birth_day")[rows], w.calendar.today)
    perc = perceived_rating(ids, pt.col("ability")[rows])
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
    elif status == "former":
        mask = role == ROLE_FORMER_PLAYER
    elif status == "all":
        mask = (role == ROLE_PLAYER) | (role == ROLE_FORMER_PLAYER)
    else:
        raise BadRequest("status must be active|former|all")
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
        pm[idx0] = perceived_rating(pt.ids()[idx0], pt.col("ability")[idx0]) >= perceived_min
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
        key = perceived_rating(pt.ids()[idx], pt.col("ability")[idx]).astype(np.int64)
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
    ps = w.tables["pstats"]
    hist = []
    if ps.n:
        for i in np.nonzero(ps.col("person_id") == pid)[0].tolist():
            c = int(ps.cols["comp_id"][i]); ct = w.tables["comps"]
            hist.append({"season": int(ps.cols["season"][i]), "label": season_label_for(w, c, int(ps.cols["season"][i])),
                         "club_id": int(ps.cols["club_id"][i]), "club": _club_name(w, int(ps.cols["club_id"][i])),
                         "comp_id": c, "competition": ct.str_cols["name"][ct.row(c)],
                         "apps": int(ps.cols["apps"][i]), "minutes": int(ps.cols["minutes"][i]),
                         "goals": int(ps.cols["goals"][i]), "assists": int(ps.cols["assists"][i])})
        hist.sort(key=lambda h: (h["season"], h["comp_id"]), reverse=True)
    base["season_history"] = hist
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
    base["scouting"] = {"implemented": False, "note": "Scouting reports are not implemented yet; only public information is shown."}
    if role == ROLE_STAFF:
        base["role"] = STAFF_ROLE_NAMES.get(int(pt.cols["staff_role"][r]), "Staff")
    else:
        base["position"] = POSITIONS[int(pt.cols["position"][r])]
        base["perceived"] = int(perceived_rating(pt.ids()[r:r + 1], pt.col("ability")[r:r + 1])[0])
        base["perceived_note"] = "Public perceived rating (1-20, margin of error about 3). Not the true ability."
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
