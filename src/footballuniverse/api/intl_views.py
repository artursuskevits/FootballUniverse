"""Football Browser views of international football (stage E7): confederations, international club competitions (participants
with their qualification basis, rounds, groups and tables, calendar and results, places per association, coefficients,
winners history), national-team tournaments (finals, qualifiers, Nations Leagues, inter-confederation play-offs, rankings) and
a club's international record.

Every view states what is real and what is simulated or estimated: regulation status + sources from the data files, the
status of each national-team edition, ``source: "simulated"`` on every match of the world and ``"real (data)"`` on the
pre-world champions listed in the data. Only public, observable facts: names, results, tables, coefficients; no hidden
attribute of any person is read here.
"""
from __future__ import annotations

import collections
import datetime as _dt

import numpy as np

from .. import archive

from .. import intl, nations
from ..state import World
from .queries import _assoc_name, _club_name

STATE = {intl.WAITING: "not drawn yet", intl.DRAWN: "in progress", intl.DONE: "finished"}


def _iso(day: int) -> str:
    return _dt.date.fromordinal(int(day)).isoformat() if day else ""


def _st(w: World) -> dict:
    return w.meta.get("intl", {"confeds": {}, "editions": {}, "history": {}})


def _assoc_code_name(w: World) -> dict:
    at = w.tables["assocs"]
    return {at.str_cols["code"][i]: (int(at.id[i]), at.str_cols["name"][i]) for i in range(at.n)}


def _club(w: World, cid: int) -> dict:
    return {"id": int(cid), "name": _club_name(w, int(cid)) if cid else None}


def _matches(w: World, rows) -> list:
    mt = archive.view(w, "matches")
    out = []
    for r in sorted(rows, key=lambda r: (int(mt.cols["day"][r]), r)):
        played = int(mt.cols["status"][r]) == 1
        out.append({"id": int(mt.id[r]), "date": _iso(int(mt.cols["day"][r])), "home": _club(w, int(mt.cols["home"][r])),
                    "away": _club(w, int(mt.cols["away"][r])), "played": played,
                    "hg": int(mt.cols["hg"][r]) if played else None, "ag": int(mt.cols["ag"][r]) if played else None,
                    "et": bool(mt.cols["et"][r]), "pens": ([int(mt.cols["hpen"][r]), int(mt.cols["apen"][r])]
                                                           if mt.cols["hpen"][r] or mt.cols["apen"][r] else None),
                    "leg": int(mt.cols["leg"][r]), "legs": int(mt.cols["legs"][r]), "neutral": bool(mt.cols["neutral"][r]),
                    "source": "simulated"})
    return out


def _table(w: World, rows, order=None) -> list:
    sd = w.tables["standings"]
    rec = []
    for i in rows:
        rec.append({"club": _club(w, int(sd.cols["club_id"][i])), "p": int(sd.cols["played"][i]), "w": int(sd.cols["won"][i]),
                    "d": int(sd.cols["drawn"][i]), "l": int(sd.cols["lost"][i]), "gf": int(sd.cols["gf"][i]),
                    "ga": int(sd.cols["ga"][i]), "gd": int(sd.cols["gf"][i]) - int(sd.cols["ga"][i]), "pts": int(sd.cols["pts"][i])})
    if order:
        pos = {int(c): k for k, c in enumerate(order)}
        rec.sort(key=lambda x: pos.get(x["club"]["id"], 10 ** 6))
    else:
        rec.sort(key=lambda x: (-x["pts"], -x["gd"], -x["gf"], x["club"]["name"] or ""))
    for k, x in enumerate(rec):
        x["pos"] = k + 1
    return rec


# -------------------------------------------------------------------------------------------------------------- hub
def hub(w: World) -> dict:
    """Confederations with their club competitions and national-team competitions, the global body, the ranking leaders."""
    st = _st(w)
    cf = w.tables["confeds"]
    names = {cf.str_cols["code"][i]: cf.str_cols["name"][i] for i in range(cf.n)}
    nt_by_conf = collections.defaultdict(list)
    ed = w.tables["nt_edition"]
    seen = set()
    for i in np.nonzero(ed.col("etype") == 0)[0].tolist() if ed.n else []:
        comp = int(ed.cols["comp_id"][i])
        if comp in seen:
            continue
        seen.add(comp)
        conf = int(ed.cols["confed_id"][i])
        code = nations._confed_code(w, conf) if conf else "FIFA"
        nt_by_conf[code].append({"comp_id": comp, "name": _comp_name(w, comp), "kind": "finals"})
    for key, spec in nations.nt_data()["nations_leagues"].items():
        if any(k.startswith(key + ":") for k in w.meta.get("nt", {}).get("nl", {})):
            nt_by_conf[spec["confed"]].append({"nl": key, "name": spec["name"], "kind": "nations_league"})
    if w.meta.get("nt", {}).get("playoffs"):
        po = nations.nt_data()["tournaments"]["WC"]["playoff"]
        comp = next(iter(w.meta["nt"]["playoffs"].values())).get("comp")
        nt_by_conf["FIFA"].append({"comp_id": comp, "name": po["name"], "kind": "playoff"})
    out = []
    order = ["UEFA", "CONMEBOL", "CONCACAF", "AFC", "CAF", "OFC", intl.GLOBAL]
    for code in order:
        c = st["confeds"].get(code)
        comps = []
        if c:
            reg = c["data"] if isinstance(c.get("data"), dict) else intl.regulation(w, code)
            hist = st["history"]
            for ccode, spec in reg["competitions"].items():
                h = hist.get(f"{code}:{ccode}", [])
                last = h[-1] if h else None
                comps.append({"code": ccode, "name": spec["name"], "confed": code,
                              "holder": _club(w, int(last[1])) if last else None, "holder_season": int(last[0]) if last else None,
                              "editions": sum(1 for x in h)})
        out.append({"code": code, "name": names.get(code, "FIFA" if code == intl.GLOBAL else code),
                    "club_competitions": comps, "modelled": bool(c), "national_team_competitions": nt_by_conf.get(code, [])})
    rk = nations.ranking(w)[:10]
    return {"confederations": out,
            "ranking": {"name": nations.nt_data()["rankings"]["name"], "status": nations.nt_data()["rankings"]["status"],
                        "top": [{"pos": p, "team": _club(w, t), "elo": round(e, 1)} for p, t, e in rk]},
            "note": "Every match of the world is simulated. Real results appear only as pre-world champions listed in the data "
                    "(marked 'real (data)'); regulations carry their own reliability statuses and sources."}


def _comp_name(w: World, comp: int) -> str:
    ct = w.tables["comps"]
    return ct.str_cols["name"][ct.row(int(comp))] if comp and ct.has(int(comp)) else ""


# ------------------------------------------------------------------------------------------- international club comps
def _seasons(w: World, confed: str, code: str) -> list:
    st = _st(w)
    reg = intl.regulation(w, confed)
    rounds = [r for r in reg["rounds"] if r["comp"] == code]
    out = []
    for k, ed in st["editions"].items():
        if ed["confed"] != confed:
            continue
        s = int(ed["season"])
        if any(intl.active(r, s) for r in rounds):
            out.append(s)
    return sorted(out)


def club_competition(w: World, confed: str, code: str, season: int | None = None) -> dict:
    st = _st(w)
    if confed not in st["confeds"]:
        return {"error": f"confederation {confed} is not modelled in this world"}
    reg = intl.regulation(w, confed)
    if code not in reg["competitions"]:
        return {"error": f"unknown competition {code}"}
    seasons = _seasons(w, confed, code)
    if season is None:
        started = [s for s in seasons if any(rd.get("state", 0) != intl.WAITING and not rd.get("inactive")
                                             for rid, rd in st["editions"][f"{confed}:{s}"]["rounds"].items()
                                             if intl.round_def(reg, rid)["comp"] == code)]
        season = (started or seasons or [0])[-1]
    ed = st["editions"].get(f"{confed}:{int(season)}")
    spec = reg["competitions"][code]
    out = {"confed": confed, "code": code, "name": spec["name"], "season": int(season),
           "label": intl.season_label(reg, code, int(season)) if ed else str(season),
           "seasons": [{"season": s, "label": intl.season_label(reg, code, s)} for s in seasons],
           "regulation": {"name": reg.get("regulation", ""), "checked_on": reg.get("checked_on", ""),
                          "status": {k: v for k, v in reg["status"].items()}, "sources": reg.get("sources", []),
                          "dates_status": intl.dates_status(reg, int(season)) if ed else ""},
           "history": _history(w, confed, code, reg), "rounds": [], "participants": [], "places": [], "coefficients": None}
    if not ed:
        out["note"] = "No edition of this competition exists in the world yet."
        return out
    rounds = [r for r in reg["rounds"] if r["comp"] == code]
    mt = archive.view(w, "matches")
    sd = w.tables["standings"]
    for r in rounds:
        rd = ed["rounds"].get(r["id"], {})
        if rd.get("inactive"):
            continue
        days = intl.round_days(reg, r["id"], int(season))
        comp = intl._comp(w, ed, r)
        rows = intl.round_matches(w, ed, reg, r) if rd.get("state", 0) != intl.WAITING else np.zeros(0, dtype=np.int64)
        item = {"id": r["id"], "type": r["type"], "phase": r.get("phase", ""), "zone": r.get("zone"), "path": r.get("path"),
                "state": STATE.get(rd.get("state", 0), ""), "entrants": len(rd.get("entrants", [])),
                "dates": [{"from": _iso(min(d)), "to": _iso(max(d))} for d in days],
                "dates_official": bool(intl.official_dates(reg, r["id"], int(season))),
                "neutral": bool(r.get("neutral")), "matches": _matches(w, rows.tolist())}
        si = intl.stage_index(reg, r["id"])
        base = (sd.col("comp_id") == comp) & (sd.col("season") == int(season)) & (sd.col("stage") == si) if sd.n else None
        if r["type"] == "league_phase" and base is not None:
            item["table"] = _table(w, np.nonzero(base)[0].tolist(), rd.get("order"))
        elif r["type"] in ("groups", "cross_league") and base is not None:
            item["groups"] = []
            for g in range(len(rd.get("groups", []))):
                st_g = (rd.get("standing") or [None] * (g + 1))[g] if rd.get("standing") else None
                item["groups"].append(_table(w, np.nonzero(base & (sd.col("grp") == g))[0].tolist(), st_g))
        if rd.get("ties"):
            item["ties"] = [{"a": _club(w, t["a"]), "b": _club(w, t["b"]), "winner": _club(w, t["winner"]) if t.get("winner") else None,
                             "decided_by": t.get("how")} for t in rd["ties"]]
        if rd.get("byes"):
            item["byes"] = [_club(w, c) for c in rd["byes"]]
        out["rounds"].append(item)
    comp_rounds = {r["id"] for r in rounds}
    codes = _assoc_code_name(w)
    places = collections.defaultdict(lambda: {"places": 0, "filled": 0, "vacant": 0})
    for e in ed["entries"]:
        if e["round"] not in comp_rounds:
            continue
        reached = [r["id"] for r in rounds if e["club"] and e["club"] in ed["rounds"].get(r["id"], {}).get("entrants", [])]
        out["participants"].append({"club": _club(w, e["club"]) if e["club"] else None, "assoc": e.get("assoc", ""),
                                    "assoc_name": codes.get(e.get("assoc", ""), (0, ""))[1], "enters": e["round"],
                                    "route": e["route"], "basis": e.get("basis", ""), "reason": e.get("reason", ""),
                                    "reached": reached[-1] if reached else None})
        p = places[e.get("assoc", "")]
        p["places"] += 1
        p["filled" if e["club"] else "vacant"] += 1
    out["places"] = sorted(({"assoc": a, "assoc_name": codes.get(a, (0, ""))[1], **v} for a, v in places.items() if a),
                           key=lambda x: (-x["places"], x["assoc"]))
    out["coefficients"] = _coefficients(w, confed, int(season), [p["club"]["id"] for p in out["participants"] if p["club"]])
    return out


def _history(w: World, confed: str, code: str, reg: dict) -> list:
    st = _st(w)
    out = [{"season": int(s), "label": intl.season_label(reg, code, int(s)), "winner": _club(w, int(win)),
            "runner_up": _club(w, int(ru)) if ru else None, "source": "simulated"}
           for s, win, ru in st["history"].get(f"{confed}:{code}", [])]
    known = st["confeds"].get(intl.GLOBAL, {}).get("known_champions", {})
    for k, v in known.items():
        c, cd, s = k.split(":")
        if c == confed and cd == code and all(h["season"] != int(s) for h in out):
            out.append({"season": int(s), "label": intl.season_label(reg, code, int(s)),
                        "winner": _club(w, int(v["club"])) if v.get("club") else None, "runner_up": None,
                        "source": "real (data)", "basis": v.get("basis", "")})
    for code_th, v in (st["confeds"].get(confed, {}).get("initial_title_holders") or {}).items():
        if code_th == code and v.get("club"):
            s0 = min([h["season"] for h in out] + [10 ** 4]) - 1
            if all(h["source"] != "real (data)" or h["winner"]["id"] != int(v["club"]) for h in out):
                out.append({"season": s0, "label": "before the world", "winner": _club(w, int(v["club"])), "runner_up": None,
                            "source": "real (data)", "basis": v.get("basis", "title holder when the world starts")})
    return sorted(out, key=lambda h: -h["season"])


def _coefficients(w: World, confed: str, season: int, clubs: list) -> dict:
    from .. import coefficients as C
    reg = intl.regulation(w, confed)
    out = {"type": C.ranking_type(reg), "status": reg["status"].get("coefficients", ""),
           "note": reg["status"].get("coefficients_note", ""), "associations": [], "clubs": []}
    codes = _assoc_code_name(w)
    order: list | None = []
    if C.ranking_type(reg) != "uefa":
        out["associations_status"] = ("Places per association are fixed in the regulation data (access list); this "
                                      "confederation has no association coefficient ranking in the engine.")
        order = None
    try:
        if order is None:
            raise KeyError("no association ranking")
        order, status = C.access_ranking(w, confed, season)
        out["associations"] = [{"rank": k + 1, "assoc": a, "assoc_name": codes.get(a, (0, ""))[1], "coefficient": round(float(v), 3)}
                               for k, (a, v) in enumerate(order)]
        out["associations_status"] = status
    except (KeyError, ValueError, TypeError):
        out.setdefault("associations_status", "UNKNOWN: no association ranking for this confederation in the data")
    try:
        sv = C.seed_values(w, confed, season, clubs) if clubs else {}
        out["clubs"] = sorted(({"club": _club(w, int(c)), "value": round(float(v), 3)} for c, v in sv.items()),
                              key=lambda x: (-x["value"], x["club"]["name"] or ""))
    except (KeyError, ValueError, TypeError):
        pass
    return out


def coefficients_view(w: World, confed: str, season: int | None = None) -> dict:
    st = _st(w)
    if confed not in st["confeds"]:
        return {"error": f"confederation {confed} is not modelled in this world"}
    seasons = sorted(int(e["season"]) for e in st["editions"].values() if e["confed"] == confed)
    season = season or (seasons[-1] if seasons else 0)
    return {"confed": confed, "season": season, "seasons": seasons, **_coefficients(w, confed, season, [])}


def club_international(w: World, club: int) -> list:
    """Every international club competition edition the club entered: competition, edition, entry round + basis,
    furthest round, result."""
    st = _st(w)
    out = []
    for key, ed in st["editions"].items():
        reg = intl.regulation(w, ed["confed"])
        for e in ed["entries"]:
            if e["club"] != club:
                continue
            r0 = intl.round_def(reg, e["round"])
            code = r0["comp"]
            rounds = [r for r in reg["rounds"] if r["comp"] == code]
            reached = [r["id"] for r in rounds if club in ed["rounds"].get(r["id"], {}).get("entrants", [])]
            won = any(h[0] == ed["season"] and h[1] == club for h in st["history"].get(f"{ed['confed']}:{code}", []))
            out.append({"confed": ed["confed"], "code": code, "name": reg["competitions"][code]["name"], "season": int(ed["season"]),
                        "label": intl.season_label(reg, code, int(ed["season"])), "enters": e["round"], "basis": e.get("basis", ""),
                        "reached": reached[-1] if reached else None, "winner": won})
    return sorted(out, key=lambda x: (-x["season"], x["confed"], x["code"]))


# -------------------------------------------------------------------------------------------------- national teams
def nt_competition(w: World, comp: int, season: int | None = None) -> dict:
    """A national-team finals tournament (or the inter-confederation play-off) edition."""
    ed, nq, sd, mt = (w.tables[k] for k in ("nt_edition", "nt_qual", "standings", "matches"))
    fin = [i for i in range(ed.n) if int(ed.cols["comp_id"][i]) == comp and int(ed.cols["etype"][i]) == 0]
    po = {int(k.split(":")[1]): v for k, v in w.meta.get("nt", {}).get("playoffs", {}).items() if v.get("comp") == comp}
    seasons = sorted({int(ed.cols["season"][i]) for i in fin} | set(po))
    if not seasons:
        return {"error": "no edition of this national-team competition"}
    if season not in seasons:
        # default: the latest edition that has started (finals drawn / play-off run), else the next one planned
        started = [int(ed.cols["season"][i]) for i in fin if int(ed.cols["phase"][i]) >= 2] + list(po)
        season = max(started) if started else seasons[0]
    out = {"comp_id": comp, "name": _comp_name(w, comp), "season": int(season), "seasons": seasons}
    if season in po:
        rec = po[season]
        out.update({"kind": "playoff", "status": rec["status"], "entrants": [_club(w, t) for t in rec["entrants"]],
                    "paths": [[_club(w, t) for t in p] for p in rec.get("paths", [])], "qualified": [_club(w, t) for t in rec["winners"]],
                    "rounds": [{"name": r["name"], "matches": _matches(w, [x for t in r["ties"] for x in _tie_rows(w, t)])}
                               for r in rec["rounds"]]})
        return out
    i = next(i for i in fin if int(ed.cols["season"][i]) == season)
    meta = nations.edition_meta(w, comp, season)
    out.update({"kind": "finals", "status": meta.get("status", "SYNTHETIC"), "note": meta.get("note", nations.FORMAT_ORIGIN),
                "source": meta.get("source", ""), "start": _iso(int(ed.cols["start_day"][i])), "end": _iso(meta.get("end", 0)),
                "hosts": [_club(w, t) for t in meta.get("hosts", [])] or ([_club(w, int(ed.cols["host"][i]))] if ed.cols["host"][i] else []),
                "automatic": [_club(w, t) for t in meta.get("auto", [])], "field": int(ed.cols["field"][i]),
                "phase": {0: "planned", 1: "qualifiers", 2: "finals", 3: "finished / closed"}.get(int(ed.cols["phase"][i]), "")})
    m = (nq.col("comp_id") == comp) & (nq.col("season") == season)
    out["entrants"] = [{"team": _club(w, int(t)), "via": nations.VIA_NAMES.get(int(v), str(int(v)))}
                       for t, v in zip(nq.col("team_id")[m].tolist(), nq.col("via")[m].tolist())]
    gm = (sd.col("comp_id") == comp) & (sd.col("season") == season)
    out["groups"] = [_table(w, np.nonzero(gm & (sd.col("grp") == g))[0].tolist()) for g in sorted(set(sd.col("grp")[gm].tolist()))]
    rows = np.nonzero((mt.col("comp_id") == comp) & (mt.col("season") == season))[0].tolist()
    out["matches"] = _matches(w, rows)
    cu = w.tables["cups"]
    c = np.nonzero((cu.col("comp_id") == comp) & (cu.col("season") == season))[0]
    out["winner"] = _club(w, int(cu.cols["winner"][c[0]])) if len(c) and cu.cols["state"][c[0]] == 1 else None
    if out["winner"]:
        out["phase"] = "finished"                                  # the edition row keeps "drawn"; the decided final ends it
    out["qualifiers"] = [{"comp_id": int(ed.cols["comp_id"][j]), "name": _comp_name(w, int(ed.cols["comp_id"][j])),
                          "confed": nations._confed_code(w, int(ed.cols["confed_id"][j])), "slots": int(ed.cols["slots"][j]),
                          "starts": _iso(int(ed.cols["qual_start"][j])),
                          "phase": {0: "planned", 1: "under way", 3: "finished (or seeded by rating)"}.get(int(ed.cols["phase"][j]), "")}
                         for j in range(ed.n) if int(ed.cols["parent"][j]) == comp and int(ed.cols["season"][j]) == season]
    return out


def _tie_rows(w: World, tie: int) -> list:
    mt = archive.view(w, "matches")
    return np.nonzero(mt.col("tie") == int(tie))[0].tolist()


def nations_league(w: World, key: str, season: int | None = None) -> dict:
    recs = {int(k.split(":")[1]): v for k, v in w.meta.get("nt", {}).get("nl", {}).items() if k.startswith(key + ":")}
    if not recs:
        return {"error": f"no edition of {key} yet"}
    season = season if season in recs else max(recs)
    rec = recs[season]
    spec = nations.nt_data()["nations_leagues"][key]
    sd, mt = w.tables["standings"], archive.view(w, "matches")
    leagues = []
    for L, v in rec["leagues"].items():
        gm = (sd.col("comp_id") == v["comp"]) & (sd.col("season") == season)
        leagues.append({"league": L, "comp_id": v["comp"],
                        "groups": [_table(w, np.nonzero(gm & (sd.col("grp") == g + 1))[0].tolist()) for g in range(len(v["groups"]))]})
    ko = rec.get("ko") or {}
    return {"key": key, "name": spec["name"], "season": season, "seasons": sorted(recs), "status": rec["status"], "note": rec["note"],
            "source": nations.nt_data()["sources"].get(key, ""), "composition": rec["composition_basis"],
            "promotion_rule": spec["promotion"], "leagues": leagues, "phase": rec["phase"],
            "promoted": [_club(w, t) for t in rec.get("promoted", [])], "relegated": [_club(w, t) for t in rec.get("relegated", [])],
            "finals": [{"name": r["name"], "matches": _matches(w, [x for t in r["ties"] for x in _tie_rows(w, t)])}
                       for r in ko.get("rounds", [])],
            "winner": _club(w, rec["winner"]) if rec.get("winner") else None,
            "history": [{"season": s, "winner": _club(w, a), "runner_up": _club(w, b), "source": "simulated"}
                        for s, a, b in w.meta.get("nt", {}).get("history", {}).get(key, [])]}


def team_international(w: World, team: int) -> dict:
    """A national team's tournaments: finals entered (basis), qualifiers, Nations League league per edition, rank movement."""
    nq, ed = w.tables["nt_qual"], w.tables["nt_edition"]
    m = nq.col("team_id") == team
    finals = [{"comp_id": int(c), "name": _comp_name(w, int(c)), "season": int(s), "via": nations.VIA_NAMES.get(int(v), "")}
              for c, s, v in zip(nq.col("comp_id")[m].tolist(), nq.col("season")[m].tolist(), nq.col("via")[m].tolist())]
    nl = []
    for k, rec in w.meta.get("nt", {}).get("nl", {}).items():
        for L, v in rec["leagues"].items():
            if any(team in g for g in v["groups"]):
                nl.append({"key": rec["key"], "season": rec["season"], "league": L,
                           "promoted": team in rec.get("promoted", []), "relegated": team in rec.get("relegated", [])})
    hist = w.meta.get("nt", {}).get("ranking", [])
    ranks = [{"date": _iso(d), "rank": ids.index(team) + 1} for d, ids in hist[-12:] if team in ids]
    return {"finals": sorted(finals, key=lambda x: -x["season"]), "nations_league": nl, "ranking_history": ranks}


def rankings(w: World, confed: str = "", page: int = 1, size: int = 50) -> dict:
    hist = w.meta.get("nt", {}).get("ranking", [])
    prev = {t: k + 1 for k, t in enumerate(hist[-2][1])} if len(hist) >= 2 else {}
    rows = []
    for p, t, e in nations.ranking(w):
        code = nations._confed_code(w, nations._team_confed(w, t))
        if confed and code != confed:
            continue
        rows.append({"pos": p, "team": _club(w, t), "confed": code, "elo": round(e, 1),
                     "change": (prev[t] - p) if t in prev else None})
    s = max(1, int(size))
    return {"rows": rows[(page - 1) * s:page * s], "total": len(rows), "page": page, "size": s,
            "name": nations.nt_data()["rankings"]["name"], "status": nations.nt_data()["rankings"]["status"],
            "as_of": _iso(hist[-1][0]) if hist else None}
