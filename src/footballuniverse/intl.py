"""International club competitions (stages E1-E3): ONE generic orchestrator driven by per-confederation regulation data
(``data/intl_<confed>_v1.json``). Nothing here names a confederation or a competition.

Model
* An edition = one cycle of a confederation's club competitions, keyed by its season (UEFA 2026 = UCL/UEL/UECL 2026/27;
  CONMEBOL 2027 = Recopa + Libertadores + Sudamericana 2027, a calendar-year cycle allocated in December 2026; Concacaf 2026 =
  regional cups and Leagues Cup 2026 plus the Champions Cup 2027 they feed). It lives in
  ``w.meta['intl']['editions']['<confed>:<season>']`` (JSON, insertion-ordered): allocations (``qualification.allocate``,
  one per allocation stage: every entry with route, reason and basis), seeding values frozen at allocation, and per round
  its state, entrants, ties, groups, standings, winners/losers, byes and order. Matches are ordinary rows of the
  ``matches`` table (comp = the competition, stage = the round's index inside its competition), so the match engine,
  statistics, history and save/load work unchanged; a world saved mid-qualification or mid-group-stage resumes identically.
* Round types: ``ties`` (one or two legs; pairings ``seeded`` with country protection, ``same_assoc``, ``seeds_vs_rest``,
  ``ranked``, ``fixed``, ``slots``, ``bracket``, or the league-phase pairings ``lp_kpo``/``lp_r16``), ``league_phase``
  (Swiss model, ``swiss.py``), ``groups`` (pots, association separation, single or double round robin) and
  ``cross_league`` (each club meets clubs of the OTHER league only; one table per league: Leagues Cup).
* Flows are data: ``winners``/``losers`` -> round, league-phase ``places`` [a, b, round, kind] (``top``/``middle`` = UEFA),
  ``group_places`` [pos, round, kind] for groups and cross-league tables. A final may also have flows (a regional cup's
  finalists enter the Champions Cup). A round is drawn when every round feeding it is finished and its allocation stage ran.
* Knockout rules per round: extra time or straight to penalties (``extra_time``), away goals (``away_goals``: CAF), who
  hosts (``host``), neutral venue.
* Stage E4: zones (``reg['zones']`` + round ``zone``: AFC West/East; a title holder's round follows its zone,
  ``zone_rounds``; vacancies are filled inside the zone), ``best_places`` [pos, count, round, kind] (best runners-up across
  groups). Stage E5: rounds with a ``cycle`` [mod, rem] are played only in seasons with season % mod == rem (Club World
  Cup every four years; inactive rounds are closed at allocation), and the global body FIFA (``GLOBAL``: confed_id 0,
  entries ``champion_of`` / ``champions_of`` resolved from the confederations' simulated history or real data).
* Calendar: regulation dates per season (projected by whole weeks from the regulation's dated season, SYNTHETIC). A tie keeps
  its date if both clubs are free (rest day before/after); otherwise a domestic LEAGUE match is moved (``make_room``,
  logged), then the alternative dates, then the first free day before the next round. FIFA windows and the club's own
  confederation's tournament blocks are never used. ``date_deviation`` measures distances from official and projected dates.
* Draw constraints: prohibited pairs are NEVER drawn (a draw that cannot avoid them fails loudly); country protection is
  relaxed only when no valid draw exists, and every relaxation is logged with its reason.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import tables
from .ids import Kind

_DATA_DIR = Path(__file__).parent / "data"
CONFED_DATA = {"UEFA": "intl_uefa_v1.json", "CONMEBOL": "intl_conmebol_v1.json", "CONCACAF": "intl_concacaf_v1.json",
               "AFC": "intl_afc_v1.json", "CAF": "intl_caf_v1.json", "OFC": "intl_ofc_v1.json", "FIFA": "intl_fifa_v1.json"}
GLOBAL = "FIFA"            # the global body: competitions open to every confederation (confed_id 0, no confeds row)
WAITING, DRAWN, DONE = 0, 1, 2


class DrawFailed(RuntimeError):
    pass


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    return json.loads((_DATA_DIR / name).read_text(encoding="utf-8"))


def _by_version(version: str) -> dict:
    return next(load(n) for n in CONFED_DATA.values() if load(n)["version"] == version)


def regulation(w, confed: str) -> dict:
    return load(w.meta["intl"]["confeds"][confed]["data"])


def round_def(reg: dict, rid: str) -> dict:
    return _index(reg["version"])[0][rid]


def stage_index(reg: dict, rid: str) -> int:
    return _index(reg["version"])[1][rid]


def sources(reg: dict, rid: str) -> list:
    """[(round id, flow kind)] of the rounds feeding ``rid``."""
    return _index(reg["version"])[2].get(rid, [])


def flows(reg: dict, rid: str) -> list:
    """Normalised outgoing flows of a round: [(kind, target, push kind, spec)]."""
    return _index(reg["version"])[3].get(rid, [])


def _norm_flows(r: dict) -> list:
    out = []
    for k in ("winners", "losers"):
        if r.get(k):
            out.append((k, r[k], "in", None))
    if r.get("top"):
        out.append(("places", r["top"], "seeds", [1, 8]))
    if r.get("middle"):
        out.append(("places", r["middle"], "in", [9, 24]))
    for a, b, t, kind in r.get("places", []):
        out.append(("places", t, kind, [a, b]))
    for pos, t, kind in r.get("group_places", []):
        out.append(("group_places", t, kind, int(pos)))
    for pos, cnt, t, kind in r.get("best_places", []):
        out.append(("best_places", t, kind, [int(pos), int(cnt)]))
    return out


def active(r: dict, season: int) -> bool:
    """Is the round played in this edition (``cycle`` [mod, rem]: only seasons with season % mod == rem)?"""
    cyc = r.get("cycle")
    return not cyc or int(season) % int(cyc[0]) == int(cyc[1])


@lru_cache(maxsize=None)
def _index(version: str):
    reg = _by_version(version)
    by_id = {r["id"]: r for r in reg["rounds"]}
    si, cnt = {}, {}
    for r in reg["rounds"]:
        si[r["id"]] = cnt.get(r["comp"], 0)
        cnt[r["comp"]] = si[r["id"]] + 1
    src: dict = {}
    fl: dict = {}
    for r in reg["rounds"]:
        fl[r["id"]] = _norm_flows(r)
        for kind, t, _pk, _spec in fl[r["id"]]:
            if (r["id"], kind) not in src.setdefault(t, []):
                src[t].append((r["id"], kind))
    return by_id, si, src, fl


def is_intl_comp(w, comp: int) -> bool:
    return str(int(comp)) in w.meta.get("intl", {}).get("comp_index", {})


def _round_of(w, comp: int, stage: int):
    ci = w.meta.get("intl", {}).get("comp_index", {}).get(str(int(comp)))
    if not ci:
        return None
    reg = regulation(w, ci[0])
    return _round_by_stage(reg["version"], ci[1], int(stage))


@lru_cache(maxsize=None)
def _round_by_stage(version: str, comp_code: str, stage: int):
    reg = _by_version(version)
    k = 0
    for r in reg["rounds"]:
        if r["comp"] == comp_code:
            if k == stage:
                return r["id"]
            k += 1
    return None


def ko_format(w=None, comp: int = 0, stage: int = 0):
    """Knockout rule of one international round: extra time then penalties, or straight to penalties (``extra_time``)."""
    from .cups import KnockoutFormat
    et, ag = True, False
    if w is not None and comp:
        ci = w.meta["intl"]["comp_index"].get(str(int(comp)))
        rid = _round_of(w, comp, stage)
        if ci and rid:
            rr = round_def(regulation(w, ci[0]), rid)
            et, ag = bool(rr.get("extra_time", True)), bool(rr.get("away_goals", False))
    return KnockoutFormat("international club tie", extra_time=et, penalties=True, replay=False, away_goals=ag,
                          origin="regulation data (" + ("away goals, then " if ag else "no away goals; ") +
                                 ("extra time and penalties)" if et else "penalties, no extra time)"))


def no_extra_time_rows(w, rows: np.ndarray) -> np.ndarray:
    """Boolean mask: rows of international rounds whose regulation goes straight to penalties (no extra time)."""
    mt = w.tables["matches"]
    out = np.zeros(len(rows), dtype=bool)
    if not w.meta.get("intl"):
        return out
    cache: dict = {}
    for i, r in enumerate(np.asarray(rows).tolist()):
        key = (int(mt.cols["comp_id"][r]), int(mt.cols["stage"][r]))
        if key not in cache:
            cache[key] = is_intl_comp(w, key[0]) and not ko_format(w, *key).extra_time
        out[i] = cache[key]
    return out


# ------------------------------------------------------------------------------------------------------------- setup
def setup(w, cat=None, confeds=None) -> dict:
    """Attach the real regulations of ``confeds`` (default: every confederation with a data file) to a world: their
    competitions (the synthetic continental cups of that confederation are renamed and reused, missing ones created) and the
    initial title holders (resolved by external id through the catalog, never by name). The synthetic continental system
    keeps running for every other confederation."""
    confeds = tuple(confeds or CONFED_DATA)
    st = w.meta.setdefault("intl", {"version": 1, "confeds": {}, "editions": {}, "history": {}, "comp_index": {}, "skipped": []})
    ct, cf, cl = w.tables["comps"], w.tables["confeds"], w.tables["clubs"]
    report = {}
    for confed in confeds:
        data = CONFED_DATA[confed]
        if not (_DATA_DIR / data).exists():
            continue
        reg = load(data)
        if confed == GLOBAL:
            conf_id = 0
        elif confed not in list(cf.str_cols["code"]):
            continue
        else:
            conf_id = int(cf.ids()[list(cf.str_cols["code"]).index(confed)])
        comps = {}
        reused = set()
        for code, c in reg["competitions"].items():
            sel = [i for i in np.nonzero((ct.col("kind") == 2) & (ct.col("confed_id") == conf_id) & (ct.col("tier") == c["tier"]))[0].tolist()
                   if int(ct.id[i]) not in reused and str(int(ct.id[i])) not in st["comp_index"]] if conf_id else []
            if sel:
                cid = int(ct.id[sel[0]])
                ct.str_cols["name"][int(sel[0])] = c["name"]
            else:
                cid = int(w.ids.allocate_many(Kind.COMPETITION, 1)[0])
                ct.append(np.array([cid]), assoc_id=0, confed_id=conf_id, tier=c["tier"], kind=2, strength=80.0 - 6 * c["tier"],
                          origin=0, name=[c["name"]])
            reused.add(cid)
            comps[code] = cid
            st["comp_index"][str(cid)] = [confed, code]
        th = {}
        for code, t in reg["initial"].get("title_holders", {}).items():
            club = None
            if cat is not None and t.get("transfermarkt"):
                club = cat.resolve_ref("transfermarkt", "club", t["transfermarkt"])
            if club and cl.has(int(club)):
                th[code] = {"club": int(club), "basis": f"{t['status']}: {t['won']} (Transfermarkt id {t['transfermarkt']})"}
            else:
                th[code] = {"club": 0, "basis": "UNKNOWN",
                            "note": f"title holder {t['club']} (Transfermarkt id {t.get('transfermarkt')}) is not resolvable in this "
                                    "world (unknown, not absent): berth vacant and rebalanced"}
        known = {}
        for key, t in reg["initial"].get("champions", {}).items():
            club = cat.resolve_ref("transfermarkt", "club", t["transfermarkt"]) if cat is not None and t.get("transfermarkt") else None
            known[key] = {"club": int(club), "basis": f"{t['status']}: {t['won']} (real result before the world, Transfermarkt id "
                                                       f"{t['transfermarkt']})"} if club and cl.has(int(club)) else \
                {"club": 0, "basis": "UNKNOWN", "note": f"{t['club']} (Transfermarkt id {t.get('transfermarkt')}) is not resolvable in "
                                                       "this world (unknown, not absent)"}
        st["confeds"][confed] = {"data": data, "confed_id": conf_id, "comps": comps, "initial_title_holders": th}
        running = reg["initial"].get("running")
        if running:                                  # the edition under way on the day a mid-year world starts
            holders = {}
            for code, t in running.get("title_holders", {}).items():
                club = cat.resolve_ref("transfermarkt", "club", t["transfermarkt"]) if cat is not None else None
                if club and cl.has(int(club)):
                    holders[code] = {"club": int(club), "basis": f"{t['status']}: {t['won']} (Transfermarkt id {t['transfermarkt']})"}
            st["confeds"][confed]["running"] = {"season": int(running["season"]), "title_holders": holders,
                                                "participants_file": running.get("participants_file")}
        if known:
            st["confeds"][confed]["known_champions"] = known
        report[confed] = {"comps": comps, "title_holders": th, "regulation": reg["version"], "status": reg["status"]}
        w.log_event("IntlRegulationAttached", {"confed": confed, "regulation": reg["version"], "comps": comps})
    return report


def first_season(w, confed: str, reg: dict) -> int:
    """The first edition this world plays: the data's, or the one that was under way when the world started."""
    return int(w.meta["intl"]["confeds"][confed].get("first_season") or reg["initial"]["season"])


def open_running_editions(w) -> list:
    """Called before the elapsed part of the year is played: a competition whose edition of this calendar year had already
    begun is allocated and played up to the start date like any season in progress. Who took part comes from the local
    OpenFootball file where there is one; the results up to the start date are SIMULATED."""
    opened = []
    st = w.meta.get("intl")
    if not st:
        return opened
    for confed, c in st["confeds"].items():
        running = c.get("running")
        if not running or running["season"] != w.calendar.date.year or w.calendar.date.month < 3:
            continue
        c["first_season"] = running["season"]
        c["initial_title_holders"] = {**{code: {"club": 0, "basis": "UNKNOWN"} for code in c["initial_title_holders"]},
                                      **running["title_holders"]}
        if running.get("participants_file"):
            c["participants"] = _participants(w, c["confed_id"], running["participants_file"])
        opened.append(f"{confed}:{running['season']}")
    return opened


def _participants(w, confed_id: int, file: str) -> list:
    """Club ids named in an OpenFootball cup file ("Name (CCC)"), matched inside the country; unmatched names are left out."""
    from .db import openfootball, season_update
    path = openfootball.default_root() / file
    if not path.is_file():
        return []
    at, cl = w.tables["assocs"], w.tables["clubs"]
    text = path.read_text(encoding="utf-8")
    names = {}
    for line in text.splitlines():
        for side in re.split(r"\s+v\s+", re.sub(r"^\s*(\d{1,2}:\d{2})?\s*", "", line)):
            found = re.match(r"(.+?)\s+\(([A-Z]{3})\)", side.strip())
            if found:
                names[(found.group(1), found.group(2))] = None
    aliases = season_update._aliases()
    by_code = dict(zip(at.str_cols["code"], at.ids().tolist()))
    out = []
    for name, code in names:
        aid = by_code.get(code)
        if aid is None:
            continue
        rows = [i for i in np.nonzero((cl.col("assoc_id") == aid) & (cl.col("alive") == 1) & (cl.col("comp_id") != 0))[0].tolist()
                if cl.cols["team_type"][i] == 0]
        clubs = {int(cl.id[i]): (cl.str_cols["name"][i], 1) for i in rows}
        club = season_update.match(name, clubs, aliases)
        if club and club not in out:
            out.append(club)
    return out


# ------------------------------------------------------------------------------------------------------------ dates
def _base_date(md: str, season: int) -> _dt.date:
    y = season
    if md.startswith("+"):
        y, md = season + 1, md[1:]
    elif md.startswith("-"):
        y, md = season - 1, md[1:]
    m, d = (int(x) for x in md.split("-"))
    return _dt.date(y, m, d)


def dates_season(reg: dict) -> int:
    return int(reg.get("dates_season", reg["initial"]["season"]))


@lru_cache(maxsize=None)
def _round_days(version: str, rid: str, season: int) -> tuple:
    reg = _by_version(version)
    r = _index(version)[0][rid]
    s0 = dates_season(reg)
    weeks = int(round((season - s0) * 365.2425 / 7))
    spec = r["legs"] if r["type"] == "ties" else r["matchdays"]
    out = []
    floor = -10 ** 9
    if season != s0:
        # projected rounds keep the regulation's order: a round starts after the start of the last leg/matchday of every
        # round feeding it (+2), and each leg/matchday after the start of the previous one
        for src, _k in _index(version)[2].get(rid, []):
            if src != rid:
                floor = max(floor, min(_round_days(version, src, season)[-1]) + 2)
    for leg in spec:
        days = [(_base_date(x, s0) + _dt.timedelta(weeks=weeks)).toordinal() for x in leg]
        if season != s0:
            # a projected date inside an international window moves by whole weeks to the nearest week outside it that
            # keeps the order of legs, matchdays and rounds (never before the previous one)
            from . import nations
            shifts = [0, -7, 7, -14, 14, -21, 21] + [7 * k for k in range(4, 12)]
            for shift in shifts:
                if min(days) + shift >= floor and not any(nations.in_window(d + shift) for d in days):
                    days = [d + shift for d in days]
                    break
            floor = min(days) + 1
        out.append(tuple(days))
    return tuple(out)


def round_days(reg: dict, rid: str, season: int) -> list:
    """[[candidate days of leg/matchday 1], ...] for the edition of ``season``."""
    return [list(x) for x in _round_days(reg["version"], rid, int(season))]


def season_label(reg: dict, comp: str, season: int) -> str:
    """Label of one competition's edition: '2026/27' if its rounds cross the year, '2027' for a Champions Cup of the
    Concacaf 2026 cycle played in 2027, '2027' for a calendar-year competition."""
    years = set()
    for r in reg["rounds"]:
        if r["comp"] == comp:
            for leg in (r["legs"] if r["type"] == "ties" else r["matchdays"]):
                years.update(1 if str(x).startswith("+") else -1 if str(x).startswith("-") else 0 for x in leg)
    lo, hi = min(years, default=0), max(years, default=0)
    return str(season + lo) if lo == hi else f"{season + lo}/{(season + hi) % 100:02d}"


def official_dates(reg: dict, rid: str, season: int) -> bool:
    """Are this round's dates of ``season`` the regulation's own (not projected, not reconstructed as SYNTHETIC)?"""
    r = round_def(reg, rid)
    return season == dates_season(reg) and not str(r.get("dates_status", "")).startswith("SYNTHETIC")


def dates_status(reg: dict, season: int) -> str:
    if season == dates_season(reg):
        return reg["status"].get("dates") or reg["status"].get(f"dates_{season}") or reg["status"].get("dates_2026", "PARTIAL")
    return "SYNTHETIC (projected by whole weeks)"


@lru_cache(maxsize=None)
def _comp_days(version: str, season: int, assoc: str) -> frozenset:
    """Days of the international rounds of ``season`` whose competition may involve clubs of ``assoc``."""
    reg = _by_version(version)
    out = set()
    for r in reg["rounds"]:
        allowed = reg["competitions"][r["comp"]].get("assocs")
        if allowed and assoc not in allowed:
            continue
        if reg["competitions"][r["comp"]].get("league_avoid") is False or not active(r, season):
            continue
        for leg in _round_days(version, r["id"], season):
            out.update(leg)
    return frozenset(out)


def league_avoid_days(w, rt, clubs, tier, window) -> set:
    """Days (+-1) a top division keeps clear of the international club-competition dates its clubs may play."""
    st = w.meta.get("intl")
    if not st or tier != 1 or not len(clubs):
        return set()
    conf_ids = {rt.confed_of(int(c)) for c in clubs}
    codes = set(_assoc_of(w, [int(c) for c in clubs]).values())
    out: set = set()
    y0, y1 = _dt.date.fromordinal(int(window[0])).year, _dt.date.fromordinal(int(window[1])).year
    for confed, c in st["confeds"].items():
        if c["confed_id"] not in conf_ids and c["confed_id"] != 0:
            continue
        reg = regulation(w, confed)
        for s in range(y0 - 1, y1 + 1):
            for code in codes:
                for d in _comp_days(reg["version"], s, code):
                    if window[0] - 1 <= d <= window[1] + 1:
                        out.update((d - 1, d, d + 1))
    return out


# ------------------------------------------------------------------------------------------------------- reservations
def _potential(ed: dict, reg: dict, rid: str, memo: dict) -> set:
    if rid in memo:
        return memo[rid]
    rd = ed["rounds"][rid]
    s = set(rd["direct"]) | set(rd["in"]) | set(rd.get("seeds", []))
    memo[rid] = s
    for src, _k in sources(reg, rid):
        sr = ed["rounds"][src]
        if sr["state"] == DRAWN:
            s |= set(sr["entrants"])
        elif sr["state"] == WAITING:
            s |= _potential(ed, reg, src, memo)
    return s


def reservations(w) -> dict:
    """day -> clubs that may still play an international round on that day (rounds not drawn yet)."""
    st = w.meta.get("intl")
    out: dict = {}
    if not st:
        return out
    for ed in st["editions"].values():
        if ed.get("finished"):
            continue
        reg = regulation(w, ed["confed"])
        memo: dict = {}
        for r in reg["rounds"]:
            if ed["rounds"][r["id"]]["state"] != WAITING:
                continue
            pot = _potential(ed, reg, r["id"], memo)
            if not pot:
                continue
            for leg in round_days(reg, r["id"], ed["season"]):
                for d in leg:
                    out.setdefault(int(d), set()).update(pot)
    return out


# ------------------------------------------------------------------------------------------------------------- booking
def _free(rt, clubs, d) -> bool:
    cl = set(clubs)
    return not any(cl & rt.busy.get(x, set()) for x in (d - 1, d, d + 1))


def make_room(w, rt, clubs, d: int, strict: bool = False,
              reason: str = "international club-competition date has priority") -> bool:
    """Move the clubs' DOMESTIC LEAGUE matches pending on d-1..d+1 to another free day (the international date has
    priority, as in real calendars). Returns False (moving nothing) if a blocking match is not a movable league match.
    ``strict``: a match only moves to a day that keeps the rest rule; False if one cannot."""
    mt, ct = w.tables["matches"], w.tables["comps"]
    clubs = set(int(c) for c in clubs)
    rows = []
    for x in (d - 1, d, d + 1):
        lo = np.searchsorted(rt._pend_days, x, "left")
        hi = np.searchsorted(rt._pend_days, x, "right")
        for r in rt._pend_rows[lo:hi].tolist():
            if int(mt.cols["home"][r]) in clubs or int(mt.cols["away"][r]) in clubs:
                rows.append(int(r))
    if not rows:
        return False
    for r in rows:
        comp = int(mt.cols["comp_id"][r])
        if int(mt.cols["tie"][r]) != 0 or int(mt.cols["hrow"][r]) < 0 or int(ct.cols["kind"][ct.row(comp)]) != 0:
            return False
        if int(mt.cols["day"][r]) <= w.calendar.today + 1:
            return False
    added = clubs - rt.busy.get(d, set())
    rt.busy.setdefault(d, set()).update(added)                 # hold the international date while the league match moves
    try:
        for r in rows:
            old = int(mt.cols["day"][r])
            h, a = int(mt.cols["home"][r]), int(mt.cols["away"][r])
            rt.unbook(r)
            new = rt.free_day([h, a], old + 1, max_shift=60, waive=not strict)
            if new is None:
                rt.move_match(r, old)
                return False
            rt.move_match(r, new)
            w.log_event("MatchRescheduled", {"match_row": int(r), "comp_id": int(mt.cols["comp_id"][r]), "from": old, "to": int(new),
                                             "reason": reason})
    finally:
        rt.busy[d] -= added
    return True


def _book(w, rt, clubs, cands: list, earliest: int, limit: int, what: str) -> int:
    today = w.calendar.today
    closed = rt.blocker(clubs, windows_only=True)
    cands = [int(d) for d in cands if d >= earliest and d > today]
    for d in cands:
        if not closed(d) and _free(rt, clubs, d):
            return d
    for d in cands:
        if not closed(d) and make_room(w, rt, clubs, d) and _free(rt, clubs, d):
            return d
    start = max(cands[0] if cands else earliest, earliest, today + 1)
    # the regulation dates are gone (often because the round before was itself played late): the international match still
    # has priority over league matches, so look for the first day within two weeks that is free or can be freed
    for d in range(start, min(start + 14, max(limit, start + 7)) + 1):
        if not closed(d) and (_free(rt, clubs, d) or (make_room(w, rt, clubs, d) and _free(rt, clubs, d))):
            w.log_event("IntlMatchMoved", {"what": what, "planned": cands, "day": d, "reason": "clubs not free on the regulation dates"})
            return d
    for d in range(start, max(limit, start) + 1):
        if not closed(d) and _free(rt, clubs, d):
            w.log_event("IntlMatchMoved", {"what": what, "planned": cands, "day": d, "reason": "clubs not free on the regulation dates"})
            return d
    d = rt.free_day(clubs, max(limit, start))
    w.log_event("IntlMatchMoved", {"what": what, "planned": cands, "day": d, "reason": "no free day before the next round"})
    return d


# -------------------------------------------------------------------------------------------------------------- daily
def _stages(reg: dict) -> list:
    return reg.get("allocation") or [{"id": "main", "date": reg["allocation_cutoff"]}]


def daily(w, rt) -> None:
    """Allocate a new edition (and its later allocation stages) on their dates, draw every round whose feeders are
    finished, close finished rounds."""
    st = w.meta.get("intl")
    if not st:
        return
    today = w.calendar.today
    year = _dt.date.fromordinal(today).year
    for confed in st["confeds"]:
        reg = regulation(w, confed)
        s0 = first_season(w, confed, reg)
        stg = _stages(reg)
        for season in (year - 1, year, year + 1):
            if season < s0:
                continue
            key = f"{confed}:{season}"
            if key in st["editions"] or key in st["skipped"]:
                continue
            if season != s0 and today < _base_date(stg[0]["date"], season).toordinal():
                continue
            act = [r for r in reg["rounds"] if active(r, season)]
            firsts = [r for r in act if r.get("alloc", stg[0]["id"]) == stg[0]["id"]] or act
            first = min(min(leg) for r in firsts for leg in round_days(reg, r["id"], season))
            if today > first - 2:
                st["skipped"].append(key)
                w.log_event("IntlEditionSkipped", {"edition": key, "reason": "the world reached this season after its first round"})
                continue
            _allocate(w, rt, confed, season, stg[0]["id"])
    for ed in st["editions"].values():
        if ed.get("finished"):
            continue
        reg = regulation(w, ed["confed"])
        for s in _stages(reg)[1:]:
            if s["id"] not in ed["alloc_done"] and today >= _base_date(s["date"], ed["season"]).toordinal():
                _allocate(w, rt, ed["confed"], ed["season"], s["id"])
        _advance(w, rt, ed)


def _title_holders(w, confed: str, season: int, reg: dict) -> dict:
    st = w.meta["intl"]
    if season == first_season(w, confed, reg):
        return st["confeds"][confed]["initial_title_holders"]
    out = {}
    for code in reg["competitions"]:
        h = [x for x in st["history"].get(f"{confed}:{code}", []) if x[0] == season - 1]
        out[code] = {"club": int(h[0][1]), "basis": f"simulated: won the {season - 1} final"} if h else \
            {"club": 0, "basis": "UNKNOWN", "note": f"no {code} final of {season - 1} in the world: berth vacant"}
    return out


def _finalists(w, confed: str, season: int, reg: dict) -> dict:
    """{comp: [association codes of the previous edition's two finalists]} (initial edition: from the data)."""
    if season == first_season(w, confed, reg):
        return dict(reg["initial"].get("previous_finalists", {}))
    out = {}
    for code in reg["competitions"]:
        h = [x for x in w.meta["intl"]["history"].get(f"{confed}:{code}", []) if x[0] == season - 1]
        if h:
            out[code] = sorted(set(v for v in _assoc_of(w, [c for c in h[0][1:] if c]).values()))
    return out


def _held(ed: dict, reg: dict, pending_only: bool = False) -> dict:
    """group -> {club: round} of the places held in the edition (allocations and flows). ``pending_only``: only places in
    rounds not drawn yet (a club moving on from a finished round is progressing, not qualifying twice)."""
    from .qualification import _comp_group
    out: dict = {}
    for e in ed["entries"]:
        if e["club"] and (not pending_only or ed["rounds"][e["round"]]["state"] == WAITING):
            out.setdefault(_comp_group(reg, round_def(reg, e["round"])["comp"]), {})[int(e["club"])] = e["round"]
    for rid, rd in ed["rounds"].items():
        if pending_only and rd["state"] != WAITING:
            continue
        g = _comp_group(reg, round_def(reg, rid)["comp"])
        for c in rd["in"] + rd.get("seeds", []) + rd["entrants"]:
            out.setdefault(g, {}).setdefault(int(c), rid)
    return out


def _allocate(w, rt, confed: str, season: int, stage: str) -> None:
    from . import qualification
    reg = regulation(w, confed)
    initial = season == first_season(w, confed, reg)
    key = f"{confed}:{season}"
    ed = w.meta["intl"]["editions"].get(key)
    prior = _held(ed, reg) if ed else {}
    alloc = qualification.allocate(w, confed, season, reg, _title_holders(w, confed, season, reg), initial, stage, prior,
                                   _finalists(w, confed, season, reg))
    if ed is None:
        _complete_fields(w, reg, alloc, confed, season, initial)
        ed = {"confed": confed, "season": season, "regulation": reg["version"],
              "status": "PARTIAL" if season <= reg["valid_seasons"][1] else f"PARTIAL ({reg['regulation']} rules carried forward)",
              "dates": dates_status(reg, season), "allocated_on": w.calendar.today, "initial": initial,
              "ranking": alloc["ranking"], "ranking_status": alloc["ranking_status"], "entries": [], "excluded": [], "moves": [],
              "seed_coef": {}, "out": [], "finished": False, "alloc_done": [],
              "rounds": {r["id"]: {"state": WAITING if active(r, season) else DONE, "direct": [], "in": [], "entrants": [], "byes": [],
                                   "ties": [], "winners": [], "losers": [], "order": [], **({} if active(r, season) else {"inactive": True})}
                         for r in reg["rounds"]}}
        w.meta["intl"]["editions"][key] = ed
    ed["entries"] += alloc["entries"]
    ed["excluded"] += alloc["excluded"]
    ed["moves"] += alloc["moves"]
    ed["seed_coef"].update(alloc["seed_coef"])
    for rid, lst in alloc["direct"].items():
        ed["rounds"][rid]["direct"] += [int(c) for c in lst]
    ed["alloc_done"].append(stage)
    w.log_event("IntlEditionAllocated", {"edition": key, "stage": stage, "entries": sum(1 for e in alloc["entries"] if e["club"]),
                                        "vacant": sum(1 for e in alloc["entries"] if not e["club"]), "ranking_status": alloc["ranking_status"],
                                        "initial": initial})
    rt.reserved = _all_reservations(w)


def _group_sizes(m: int, g: int) -> list:
    return [m // g + (1 if i < m % g else 0) for i in range(g)] if g else []


def projected_sizes(reg: dict, direct: dict) -> dict:
    """Round sizes implied by the direct entries and the flows (an odd tie round sends its top seed through on a bye)."""
    size = {r["id"]: len(direct.get(r["id"], [])) for r in reg["rounds"]}
    for r in reg["rounds"]:
        m = size[r["id"]]
        for kind, t, _pk, spec in flows(reg, r["id"]):
            if kind == "winners":
                n = (m + 1) // 2 if r["type"] == "ties" else 0
            elif kind == "losers":
                n = m // 2
            elif kind == "places":
                a, b = spec
                n = max(0, min(b, m) - (a - 1))
            elif kind == "best_places":
                n = int(spec[1])
            else:                                     # group_places: one club per group (or per league side) at that position
                parts = _group_sizes(m, int(r.get("groups", len(r.get("sides", [])) or 1)))
                n = sum(1 for s in parts if s >= spec)
            size[t] += n
    return size


def _complete_fields(w, reg: dict, alloc: dict, confed: str, season: int, initial: bool) -> None:
    """(UEFA-type regulations) A league phase short of its regulation size (berths left vacant: data missing, unfilled
    specials) gets the missing places from the next league clubs of the best-ranked associations (labelled SYNTHETIC
    replacement entries)."""
    from . import coefficients, qualification
    if coefficients.ranking_type(reg) != "uefa":
        return
    _, id_of = qualification._code_maps(w)
    for r in reg["rounds"]:
        if r["type"] != "league_phase":
            continue
        need = r["size"] - projected_sizes(reg, alloc["direct"])[r["id"]]
        if need <= 0:
            continue
        taken = {e["club"] for e in alloc["entries"] if e["club"]}
        added = []
        for code, _v in alloc["ranking"]:
            if need <= 0:
                break
            if code in reg.get("suspended_associations", {}) or code not in id_of:
                continue
            order, basis = qualification.league_order(w, id_of[code], season - 1, initial)
            for c in order:
                if need <= 0:
                    break
                if c in taken or not qualification.eligibility(w, c, id_of[code])[0]:
                    continue
                taken.add(c)
                added.append(c)
                alloc["direct"][r["id"]].append(c)
                alloc["entries"].append({"club": int(c), "round": r["id"], "assoc": code, "route": "replacement",
                                         "basis": f"SYNTHETIC replacement ({basis})",
                                         "reason": f"{r['id']} short of {r['size']} clubs (vacant berths); next club of the best-ranked association"})
                need -= 1
        alloc["seed_coef"].update({str(c): v for c, v in coefficients.club_coefficients(w, confed, season - 1, added).items()})
        w.log_event("IntlReplacementEntries", {"confed": confed, "season": season, "round": r["id"], "clubs": added})


def _advance(w, rt, ed: dict) -> None:
    reg = regulation(w, ed["confed"])
    first = _stages(reg)[0]["id"]
    progressed = True
    while progressed:
        progressed = False
        for r in reg["rounds"]:
            rd = ed["rounds"][r["id"]]
            if rd["state"] == DRAWN and _round_finished(w, ed, reg, r):
                _complete(w, rt, ed, reg, r)
                progressed = True
            elif rd["state"] == WAITING and r.get("alloc", first) in ed["alloc_done"] and \
                    all(ed["rounds"][s]["state"] == DONE for s, _ in sources(reg, r["id"])):
                _draw(w, rt, ed, reg, r)
                progressed = True
    if all(rd["state"] == DONE for rd in ed["rounds"].values()):
        ed["finished"] = True
        w.log_event("IntlEditionFinished", {"edition": f"{ed['confed']}:{ed['season']}"})


# --------------------------------------------------------------------------------------------------------------- draw
def _assoc_of(w, clubs) -> dict:
    cl, at = w.tables["clubs"], w.tables["assocs"]
    code = {int(at.id[i]): at.str_cols["code"][i] for i in range(at.n)}
    return {int(c): code[int(cl.cols["assoc_id"][cl.row(int(c))])] for c in clubs}


def _seed_sorted(w, ed, clubs) -> list:
    """Seed order: seeding value frozen at allocation, then reputation (labelled tie-break), then id."""
    cl = w.tables["clubs"]
    sc = ed["seed_coef"]
    return sorted(set(int(c) for c in clubs), key=lambda c: (-sc.get(str(c), 0.0), -int(cl.cols["reputation"][cl.row(c)]), c))


def _rng(w):
    return w.rng.get("intl")


def _comp(w, ed, r) -> int:
    return int(w.meta["intl"]["confeds"][ed["confed"]]["comps"][r["comp"]])


def _ekey(ed) -> str:
    return f"{ed['confed']}:{ed['season']}"


def _draw(w, rt, ed, reg, r) -> None:
    rd = ed["rounds"][r["id"]]
    ent = []
    for c in rd["direct"] + rd["in"] + rd.get("seeds", []):
        if int(c) not in ent:
            ent.append(int(c))
    rd["entrants"] = ent
    if not ent:
        rd["state"] = DONE
        w.log_event("IntlRoundEmpty", {"edition": _ekey(ed), "round": r["id"]})
        return
    rd["state"] = DRAWN
    rd["drawn_on"] = w.calendar.today
    if r["type"] == "league_phase":
        _draw_league_phase(w, rt, ed, reg, r, rd)
    elif r["type"] == "groups":
        _draw_groups(w, rt, ed, reg, r, rd)
    elif r["type"] == "cross_league":
        _draw_cross_league(w, rt, ed, reg, r, rd)
    else:
        _draw_ties(w, rt, ed, reg, r, rd)
    rt.reserved = _all_reservations(w)


def _match(top: list, bottom: list, ok, rng, budget: int = 200000):
    """A perfect matching of ``top`` to ``bottom`` with ok(a, b) for every pair (randomised backtracking), or None."""
    cand = {a: [bottom[i] for i in rng.permutation(len(bottom))] for a in top}
    order = sorted(top, key=lambda a: sum(1 for b in bottom if ok(a, b)))       # most constrained first
    res, used, left = {}, set(), [budget]

    def go(i):
        left[0] -= 1
        if left[0] < 0:
            return False
        if i == len(order):
            return True
        a = order[i]
        for b in cand[a]:
            if b not in used and ok(a, b):
                used.add(b); res[a] = b
                if go(i + 1):
                    return True
                used.discard(b); del res[a]
        return False

    return [(a, res[a]) for a in top] if go(0) else None


def _general_matching(clubs: list, ok, rng, budget: int = 200000):
    """Pair all ``clubs`` (even count) with ok(a, b) (no seeded/unseeded split), or None."""
    free = set(clubs)
    res, left = [], [budget]

    def go():
        left[0] -= 1
        if left[0] < 0:
            return False
        if not free:
            return True
        a = min(free, key=lambda x: (sum(1 for y in free if y != x and ok(x, y)), x))
        free.discard(a)
        cands = sorted(y for y in free if ok(a, y))
        for j in rng.permutation(len(cands)).tolist():
            b = cands[j]
            free.discard(b); res.append((a, b))
            if go():
                return True
            free.add(b); res.pop()
        free.add(a)
        return False

    return res if go() else None


def _pairs_protected(w, ed, reg, r, top, bottom):
    """Pairs under the regulation's draw constraints. Prohibited pairs: NEVER (DrawFailed if unavoidable). Country
    protection (when the round has it): relaxed only if no valid draw exists, then the seeded split is dropped before
    same-association pairs are allowed; each step is logged with its reason. Returns (pairs, same-association pairs)."""
    rng = _rng(w)
    assoc = _assoc_of(w, top + bottom)
    bad = {frozenset(p) for p in reg.get("prohibited_pairs", [])}
    protect = r.get("country_protection", True)
    hard = lambda a, b: frozenset((assoc[a], assoc[b])) not in bad          # noqa: E731
    full = lambda a, b: hard(a, b) and (not protect or assoc[a] != assoc[b])   # noqa: E731
    pairs = _match(top, bottom, full, rng)
    if pairs is None and protect:
        pairs = _general_matching(top + bottom, full, rng)
        if pairs is not None:
            w.log_event("IntlDrawConstraintRelaxed", {"edition": _ekey(ed), "round": r["id"], "relaxed": "seeded/unseeded split",
                                                      "reason": "no draw with country protection inside the seeding split"})
    if pairs is None:
        pairs = _match(top, bottom, hard, rng) or _general_matching(top + bottom, hard, rng)
        if pairs is None:
            raise DrawFailed(f"{_ekey(ed)} {r['id']}: no draw avoids the prohibited pairs")
        if protect:
            w.log_event("IntlDrawConstraintRelaxed", {"edition": _ekey(ed), "round": r["id"], "relaxed": "country protection",
                                                      "reason": "no draw without a same-association tie exists for this field"})
    same = sum(1 for a, b in pairs if assoc[a] == assoc[b])
    return pairs, same if protect else 0


def _orient(w, r, a, b, seed_rank: dict, rng):
    """(first-leg host, second-leg host) of a tie; for one leg the first is the home club. ``host``: 'draw' (default),
    'higher_seed' (the better seed hosts the second leg, or the single match)."""
    if r.get("host") == "higher_seed":
        hi, lo = (a, b) if seed_rank.get(a, 1e9) < seed_rank.get(b, 1e9) else (b, a)
        return (hi, lo) if len(r["legs"]) == 1 else (lo, hi)
    return (a, b) if rng.random() < 0.5 else (b, a)


def _prohibited_ties(w, reg, ties) -> list:
    """Ties of the list that are prohibited pairs of the regulation ([[a, b], ...])."""
    bad = {frozenset(p) for p in reg.get("prohibited_pairs", [])}
    if not bad or not ties:
        return []
    assoc = _assoc_of(w, [c for t in ties for c in (t["a"], t["b"])])
    return [[int(t["a"]), int(t["b"])] for t in ties if frozenset((assoc[t["a"]], assoc[t["b"]])) in bad]


def _ties_seeded(w, ed, reg, r, ent):
    order = _seed_sorted(w, ed, ent)
    byes = []
    if len(order) % 2:
        byes = [order.pop(0)]                         # odd field: the top seed advances (labelled approximation)
    h = len(order) // 2
    pairs, viol = _pairs_protected(w, ed, reg, r, order[:h], order[h:])
    rank = {c: i for i, c in enumerate(order)}
    rng = _rng(w)
    ties = []
    for a, b in pairs:
        x, y = _orient(w, r, a, b, rank, rng)
        ties.append({"a": int(x), "b": int(y)})
    return ties, byes, viol


def _ties_same_assoc(w, ed, reg, r, ent):
    """Ties between clubs of the same association (Sudamericana first stage); a club left over in an association with an
    odd number of entrants is paired across associations (logged)."""
    rng = _rng(w)
    assoc = _assoc_of(w, ent)
    by: dict = {}
    for c in _seed_sorted(w, ed, ent):
        by.setdefault(assoc[c], []).append(c)
    ties, left = [], []
    rank = {c: i for i, c in enumerate(_seed_sorted(w, ed, ent))}
    for code in sorted(by):
        lst = by[code]
        if len(lst) % 2:
            left.append(lst.pop())
        h = len(lst) // 2
        top, bottom = lst[:h], [lst[h + i] for i in rng.permutation(len(lst) - h)]
        for a, b in zip(top, bottom):
            x, y = _orient(w, r, a, b, rank, rng)
            ties.append({"a": int(x), "b": int(y)})
    byes = []
    if len(left) % 2:
        byes = [left.pop(0)]
    for i in range(0, len(left), 2):
        x, y = _orient(w, r, left[i], left[i + 1], rank, rng)
        ties.append({"a": int(x), "b": int(y)})
    if left:
        w.log_event("IntlDrawConstraintRelaxed", {"edition": _ekey(ed), "round": r["id"], "relaxed": "same-association pairing",
                                                  "reason": "an association has an odd number of entrants (vacant berths)", "clubs": left})
    return ties, byes


def _ranked(ed, clubs: list) -> list:
    """Clubs best first by the record they brought from their group/league stage (points, goal difference, goals)."""
    st = ed.get("stats", {})
    return sorted(clubs, key=lambda c: tuple(-x for x in st.get(str(c), [0, 0, 0])) + (c,))


def _ties_seeds_vs_rest(w, ed, reg, r, rd):
    """The round's seeds (e.g. group winners) host the second leg against the other entrants: drawn ('draw'), or ranked
    best seed v worst other ('ranked', no draw)."""
    seeds = [int(c) for c in rd.get("seeds", [])]
    rest = [int(c) for c in rd["direct"] + rd["in"] if int(c) not in seeds]
    rng = _rng(w)
    if len(seeds) != len(rest):
        return None
    if r.get("pairing") == "ranked":
        s, o = _ranked(ed, seeds), _ranked(ed, rest)
        pairs = list(zip(s, reversed(o)))
    else:
        pairs, _ = _pairs_protected(w, ed, reg, dict(r, country_protection=r.get("country_protection", False)), seeds, rest)
    ties = []
    for s_, o_ in pairs:
        ties.append({"a": int(o_), "b": int(s_)} if len(r["legs"]) > 1 else {"a": int(s_), "b": int(o_)})
    return ties


def _ties_slots(w, ed, reg, r):
    """Fixed pairings by group/league position ('A1' = position 1 of group/side A); the first slot hosts (one leg) or
    hosts the second leg (two legs)."""
    src = ed["rounds"][r["slot_source"]]
    table = src.get("standing", [])
    ties = []
    for x, y in r["slots"]:
        def club(s):
            g, p = ord(s[0]) - ord("A"), int(s[1:]) - 1
            return int(table[g][p]) if g < len(table) and p < len(table[g]) else 0
        a, b = club(x), club(y)
        if not a or not b:
            return None
        ties.append({"a": a, "b": b} if len(r["legs"]) == 1 else {"a": b, "b": a})
    return ties


def _ties_kpo(w, rd):
    mid = [int(c) for c in rd["in"]]
    if len(mid) != 16:
        return None
    rng = _rng(w)
    blocks = [((0, 1), (14, 15)), ((2, 3), (12, 13)), ((4, 5), (10, 11)), ((6, 7), (8, 9))]   # 9/10 v 23/24 ... 15/16 v 17/18
    ties = []
    for b, (s, u) in enumerate(blocks):
        un = [mid[u[0]], mid[u[1]]]
        if rng.random() < 0.5:
            un.reverse()
        for k in range(2):
            ties.append({"a": un[k], "b": mid[s[k]], "block": b})      # the seeded club hosts the second leg
    return ties


def _ties_r16(w, ed, reg, rd, r):
    seeds = [int(c) for c in rd.get("seeds", [])]
    kpo = next((s for s, k in sources(reg, r["id"]) if k == "winners"), None)
    kr = ed["rounds"].get(kpo) if kpo else None
    if len(seeds) != 8 or not kr or len(kr["ties"]) != 8 or len(kr["winners"]) != 8:
        return None
    rng = _rng(w)
    win_of_block: dict = {}
    for t in kr["ties"]:
        win_of_block.setdefault(t["block"], []).append(int(t["winner"]))
    pair_block = {0: 3, 1: 2, 2: 1, 3: 0}            # seeds 1/2 meet the 15/16 v 17/18 winners ... 7/8 the 9/10 v 23/24 winners
    halves: dict = {0: [], 1: []}
    for p in range(4):
        sp = [seeds[2 * p], seeds[2 * p + 1]]
        ws = list(win_of_block[pair_block[p]])
        if rng.random() < 0.5:
            ws.reverse()
        if rng.random() < 0.5:
            sp.reverse()
        for k in range(2):
            halves[k].append({"a": ws[k], "b": sp[k], "pair": p})   # the league-phase seed hosts the second leg
    order = [0, 3, 1, 2]                             # per half: 1/2-pair v 7/8-pair, then 3/4-pair v 5/6-pair (bracket(8))
    return [halves[0][p] for p in order] + [halves[1][p] for p in order]


def _draw_ties(w, rt, ed, reg, r, rd) -> None:
    pairing = r.get("pairing", "seeded")
    ent = rd["entrants"]
    ties, byes, viol = None, [], 0
    rng = _rng(w)
    if pairing in ("lp_kpo", "lp_r16"):
        for _ in range(200):                          # the random parts of the bracket draw are redrawn until no prohibited pair
            ties = _ties_kpo(w, rd) if pairing == "lp_kpo" else _ties_r16(w, ed, reg, rd, r)
            if ties is None or not _prohibited_ties(w, reg, ties):
                break
        if ties is not None and _prohibited_ties(w, reg, ties):
            raise DrawFailed(f"{_ekey(ed)} {r['id']}: the bracket draw cannot avoid a prohibited pair")
    elif pairing in ("seeds_vs_rest", "ranked"):
        ties = _ties_seeds_vs_rest(w, ed, reg, r, rd)
    elif pairing == "slots":
        ties = _ties_slots(w, ed, reg, r)
    elif pairing == "same_assoc":
        ties, byes = _ties_same_assoc(w, ed, reg, r, ent)
    elif pairing == "fixed":
        if len(ent) == 2:
            ties = [{"a": ent[1], "b": ent[0]}]        # the first listed entrant hosts the second leg (or the single match)
            if len(r["legs"]) == 1:
                ties = [{"a": ent[0], "b": ent[1]}]
    elif pairing == "bracket":
        src = next((s for s, k in sources(reg, r["id"]) if k == "winners"), None)
        win = [int(c) for c in ed["rounds"][src]["winners"]] if src else list(ent)
        if sorted(win) == sorted(ent) and len(win) % 2 == 0:
            rank = {c: i for i, c in enumerate(_seed_sorted(w, ed, win))}
            ties = []
            for i in range(0, len(win), 2):
                a, b = _orient(w, r, win[i], win[i + 1], rank, rng)
                ties.append({"a": a, "b": b})
    if ties is None:
        if pairing != "seeded":
            w.log_event("IntlPairingFallback", {"edition": _ekey(ed), "round": r["id"],
                                                "reason": "field does not match the regulation's pairing scheme; seeded draw used"})
        ties, byes, viol = _ties_seeded(w, ed, reg, r, ent)
    bad = _prohibited_ties(w, reg, ties)
    if bad:
        if pairing in ("bracket", "slots", "ranked", "fixed"):
            # not a draw: the pairing is fixed by results; no draw restriction can apply (recorded, never silent)
            w.log_event("IntlProhibitedPairByResults", {"edition": _ekey(ed), "round": r["id"], "pairs": bad,
                                                        "reason": "pairing fixed by sporting results, not drawn"})
        else:
            raise DrawFailed(f"{_ekey(ed)} {r['id']}: a drawn tie is a prohibited pair {bad}")
    rd["byes"] = byes
    comp = _comp(w, ed, r)
    si = stage_index(reg, r["id"])
    rnd = 100 * si
    days = round_days(reg, r["id"], ed["season"])
    mt = w.tables["matches"]
    neutral = 1 if r.get("neutral") else 0
    legs = len(days)
    for t in ties:
        tie = int(w.ids.allocate_many(Kind.RECORD, 1)[0])
        t["tie"] = tie
        prev = -10 ** 9
        for k in range(legs):
            h, a = (t["a"], t["b"]) if k % 2 == 0 else (t["b"], t["a"])
            limit = (days[k + 1][0] - 3) if k + 1 < legs else days[k][-1] + 10
            d = _book(w, rt, [h, a], days[k], prev + 3, limit, f"{r['id']} {h} v {a}")
            prev = d
            m0 = mt.n
            mt.append(w.ids.allocate_many(Kind.MATCH, 1), comp_id=comp, season=ed["season"], round=rnd, day=d, home=h, away=a, hg=0,
                      ag=0, status=0, hrow=-1, arow=-1, tie=tie, leg=k + 1, legs=legs, neutral=neutral, stage=si)
            rt.add_pending(np.array([m0]), np.array([d]))
            rt.register_ties(comp, ed["season"], rnd, np.array([tie]), np.array([m0]))
    rd["ties"] = ties
    w.log_event("IntlRoundDrawn", {"edition": _ekey(ed), "round": r["id"], "ties": len(ties), "byes": byes,
                                   "pairing": pairing, "country_protection_violations": viol})


def _book_schedule(w, rt, ed, reg, r, rounds_of_pairs: list, row_of: dict, what: str) -> None:
    """Book matchday k of a group/league schedule on the round's matchday k candidates (``rounds_of_pairs[k]``)."""
    comp = _comp(w, ed, r)
    si = stage_index(reg, r["id"])
    mt = w.tables["matches"]
    days = round_days(reg, r["id"], ed["season"])
    prev: dict = {}
    for k, pairs in enumerate(rounds_of_pairs):
        kk = min(k, len(days) - 1)
        cands = days[kk] if k < len(days) else [days[-1][-1] + 7 * (k - len(days) + 1)]
        limit = (days[k + 1][0] - 3) if k + 1 < len(days) else cands[-1] + 10
        for j, (h, a) in enumerate(pairs):
            rot = cands[j % len(cands):] + cands[:j % len(cands)]
            # minimum rest: one free day between two matches of a club (tournaments at one venue play every other day)
            d = _book(w, rt, [h, a], rot, max(prev.get(h, -10 ** 9), prev.get(a, -10 ** 9)) + 2, limit, f"{r['id']} {what}{k + 1} {h} v {a}")
            prev[h] = prev[a] = d
            m0 = mt.n
            mt.append(w.ids.allocate_many(Kind.MATCH, 1), comp_id=comp, season=ed["season"], round=100 * si + k + 1, day=d, home=h,
                      away=a, hg=0, ag=0, status=0, hrow=row_of[h], arow=row_of[a], stage=si, neutral=1 if r.get("neutral") else 0)
            rt.add_pending(np.array([m0]), np.array([d]))


def _draw_league_phase(w, rt, ed, reg, r, rd) -> None:
    from . import swiss
    rng = _rng(w)
    ent = _seed_sorted(w, ed, rd["entrants"])
    holders = [e["club"] for e in ed["entries"] if e["club"] and e["route"] == f"title_holder:{r['comp']}"]
    if holders and holders[0] in ent:                # the title holder heads pot 1
        ent.remove(holders[0]); ent.insert(0, holders[0])
    pots, per_pot = int(r["pots"]), int(r["per_pot"])
    n_md = len(r["matchdays"])
    # a field short of the regulation size (vacant berths, a world without those clubs) keeps every club it can: the largest
    # field with equal pots that the Swiss model can draw (per_pot 2: pots of at least 3; per_pot 1: even pots); a field too
    # small for the regulation's pots is played with fewer pots (fewer matchdays). Both are logged, never silent.
    min_size = 3 if per_pot == 2 else 2
    while pots > 1 and len(ent) < pots * min_size:
        pots -= 1
    keep = len(ent)
    while keep > 0 and (keep % pots or keep % 2 or (per_pot == 1 and (keep // pots) % 2) or keep // pots < min_size):
        keep -= 1
    if keep < len(ent):
        cut, ent = ent[keep:], ent[:keep]
        ed["out"] += cut
        w.log_event("IntlLeaguePhaseFieldCut", {"edition": _ekey(ed), "round": r["id"], "dropped": cut})
    if pots != int(r["pots"]):
        n_md = pots * per_pot
        w.log_event("IntlLeaguePhaseFormatReduced", {"edition": _ekey(ed), "round": r["id"], "pots": pots, "matchdays": n_md,
                                                     "reason": f"only {len(ent)} clubs: too few for {r['pots']} pots"})
    assoc = _assoc_of(w, ent)
    ent = _feasible_pots(w, ed, r, ent, assoc, pots)
    matches, ms = swiss.draw(rng, ent, assoc, pots, per_pot, 2, reg.get("prohibited_pairs", []))
    mds = swiss.matchdays(rng, matches, n_md)
    if ms != 2:
        w.log_event("IntlDrawConstraintRelaxed", {"edition": _ekey(ed), "round": r["id"], "max_same_association": ms,
                                                  "reason": "no league-phase draw with at most 2 opponents per association exists for these pots"})
    comp = _comp(w, ed, r)
    si = stage_index(reg, r["id"])
    sd = w.tables["standings"]
    s0 = sd.n
    sd.append(w.ids.allocate_many(Kind.RECORD, len(ent)), comp_id=comp, season=ed["season"], club_id=np.array(ent, dtype=np.int64), grp=0, stage=si)
    row = {c: s0 + i for i, c in enumerate(ent)}
    _book_schedule(w, rt, ed, reg, r, [[matches[e] for e in md] for md in mds], row, "MD")
    rd["entrants"] = ent
    size = len(ent) // pots
    rd["pots"] = [ent[i * size:(i + 1) * size] for i in range(pots)]
    w.log_event("IntlLeaguePhaseDrawn", {"edition": _ekey(ed), "round": r["id"], "clubs": len(ent),
                                         "matches": len(matches), "max_same_association": ms})


def _feasible_pots(w, ed, r, ent: list, assoc: dict, pots: int) -> list:
    """Country protection needs at most half of a pot from one association (a club meets pot-mates only from other
    associations). Real coefficients never break this; the ESTIMATED initial club coefficients (equal floors for a whole
    association) can. Then the lowest seed of the over-represented association swaps with the best seed of the next pot
    from another association (logged as an adjustment, never silent)."""
    size = len(ent) // pots
    cap = size // 2
    ent = list(ent)
    for p in range(pots - 1):
        for _guard in range(size * pots + 1):          # bounded: a swap never re-creates an excess (checked below)
            pot = ent[p * size:(p + 1) * size]
            cnt: dict = {}
            for c in pot:
                cnt[assoc[c]] = cnt.get(assoc[c], 0) + 1
            over = sorted((a for a, k in cnt.items() if k > cap), key=lambda a: (-cnt[a], a))
            if not over:
                break
            a = over[0]
            x = max((i for i in range(p * size, (p + 1) * size) if assoc[ent[i]] == a))
            # the club coming up must not make its own association over-represented (2026-12-04: small pots of 3 swapped
            # the same two clubs forever, the event log grew without bound -> MemoryError)
            ys = [i for i in range((p + 1) * size, (p + 2) * size) if assoc[ent[i]] != a and cnt.get(assoc[ent[i]], 0) < cap]
            if not ys:
                break
            y = ys[0]
            w.log_event("IntlPotAdjusted", {"edition": _ekey(ed), "round": r["id"], "down": ent[x], "up": ent[y],
                                            "pot": p + 1, "reason": f"more than {cap} clubs of {a} in one pot (estimated coefficients)"})
            ent[x], ent[y] = ent[y], ent[x]
    return ent


def round_robin(clubs: list, double: bool) -> list:
    """Circle-method schedule: [[(home, away), ...] per matchday]; an odd field gives one club a rest per matchday."""
    lst = list(clubs) + ([None] if len(clubs) % 2 else [])
    m = len(lst)
    out = []
    for k in range(m - 1):
        pairs = []
        for i in range(m // 2):
            a, b = lst[i], lst[m - 1 - i]
            if a is None or b is None:
                continue
            pairs.append((a, b) if (k + i) % 2 == 0 else (b, a))
        out.append(pairs)
        lst = [lst[0], lst[-1]] + lst[1:-1]
    if double:
        out += [[(b, a) for a, b in md] for md in out]
    return out


def _assign_groups(w, ed, r, pots: list, n_groups: int, assoc: dict, max_same: int, bad: set):
    """Place pot by pot, one club per group, with at most ``max_same`` clubs of one association per group and NEVER two
    clubs of a prohibited pair of associations (``bad``) in one group (randomised backtracking over the whole draw), or
    None. The title holder (``r['_holder']``) is drawn first, into group A."""
    rng = _rng(w)
    groups = [[] for _ in range(n_groups)]
    budget = [100000]
    holder = r.get("_holder")
    slots = []
    for p, pot in enumerate(pots):
        order = [pot[i] for i in rng.permutation(len(pot)).tolist()]
        if holder in order:
            order.remove(holder); order.insert(0, holder)
        slots.extend((p, c) for c in order)

    def go(i):
        budget[0] -= 1
        if budget[0] < 0:
            return False
        if i == len(slots):
            return True
        p, c = slots[i]
        opts = [g for g in range(n_groups) if len(groups[g]) == p]
        if holder is not None and c == holder:
            opts = [0] if 0 in opts else opts
        for j in rng.permutation(len(opts)).tolist():
            g = opts[j]
            if sum(1 for x in groups[g] if assoc[x] == assoc[c]) >= max_same:
                continue
            if bad and any(frozenset((assoc[x], assoc[c])) in bad for x in groups[g]):
                continue
            groups[g].append(c)
            if go(i + 1):
                return True
            groups[g].pop()
        return False

    return groups if go(0) else None


def _draw_groups(w, rt, ed, reg, r, rd) -> None:
    """Group stage: pots by seeding (flow entrants after direct entrants when ``flow_entrants_last``), the title holder in
    group A, at most one club per association in a group (relaxed only if impossible, logged), round robin in each group."""
    G = int(r["groups"])
    direct = _seed_sorted(w, ed, [c for c in rd["entrants"] if c in rd["direct"]])
    rest = _seed_sorted(w, ed, [c for c in rd["entrants"] if c not in rd["direct"]])
    ent = direct + rest if r.get("flow_entrants_last") else _seed_sorted(w, ed, rd["entrants"])
    holders = [e["club"] for e in ed["entries"] if e["club"] and e["route"] == f"title_holder:{r['comp']}" and e["round"] == r["id"]]
    holder = holders[0] if holders and holders[0] in ent else None
    if holder is not None:
        ent.remove(holder); ent.insert(0, holder)
    pots = [ent[i:i + G] for i in range(0, len(ent), G)]
    assoc = _assoc_of(w, ent)
    r2 = dict(r, _holder=holder)
    bad = {frozenset(p) for p in reg.get("prohibited_pairs", [])}
    groups, used = None, 1
    for ms in (1, 2, 3, 99):                         # country protection relaxed step by step; prohibited pairs never
        groups = _assign_groups(w, ed, r2, pots, G, assoc, ms, bad)
        if groups is not None:
            used = ms
            break
    if groups is None:
        raise DrawFailed(f"{_ekey(ed)} {r['id']}: no group draw keeps the prohibited pairs apart")
    if used != 1:
        cnt: dict = {}
        for c in ent:
            cnt[assoc[c]] = cnt.get(assoc[c], 0) + 1
        w.log_event("IntlDrawConstraintRelaxed", {"edition": _ekey(ed), "round": r["id"], "max_same_association_per_group": used,
                                                  "reason": "no group draw with one club per association found for this field",
                                                  "largest_association": max(cnt.values()), "groups": G})
    comp = _comp(w, ed, r)
    si = stage_index(reg, r["id"])
    sd = w.tables["standings"]
    row: dict = {}
    for g, lst in enumerate(groups):
        if not lst:
            continue
        s0 = sd.n
        sd.append(w.ids.allocate_many(Kind.RECORD, len(lst)), comp_id=comp, season=ed["season"], club_id=np.array(lst, dtype=np.int64),
                  grp=g, stage=si)
        row.update({c: s0 + i for i, c in enumerate(lst)})
    double = r.get("legs_per_pair", 2) == 2
    per_group = [round_robin(lst, double) for lst in groups]
    n_md = max((len(x) for x in per_group), default=0)
    mds = [[p for sched in per_group if k < len(sched) for p in sched[k]] for k in range(n_md)]
    _book_schedule(w, rt, ed, reg, r, mds, row, "MD")
    rd["groups"] = groups
    w.log_event("IntlGroupsDrawn", {"edition": _ekey(ed), "round": r["id"], "groups": [len(x) for x in groups],
                                    "max_same_association_per_group": used})


def _draw_cross_league(w, rt, ed, reg, r, rd) -> None:
    """Every club plays ``games`` matches against clubs of the OTHER league only (one table per league). Sides are the
    associations listed per side; the larger side's lowest seeds drop out if the sides differ in size (logged)."""
    rng = _rng(w)
    assoc = _assoc_of(w, rd["entrants"])
    sides = [_seed_sorted(w, ed, [c for c in rd["entrants"] if assoc[c] in set(codes)]) for codes in r["sides"]]
    n = min(len(s) for s in sides)
    for i, s in enumerate(sides):
        if len(s) > n:
            ed["out"] += s[n:]
            w.log_event("IntlLeaguePhaseFieldCut", {"edition": _ekey(ed), "round": r["id"], "dropped": s[n:],
                                                    "reason": "the two leagues must field the same number of clubs"})
            sides[i] = s[:n]
    games = min(int(r["games"]), n)
    a_side, b_side = sides
    perm = [b_side[i] for i in rng.permutation(n)]
    step = max(1, n // max(1, games))
    mds = []
    for j in range(games):
        md = []
        for i in range(n):
            x, y = a_side[i], perm[(i + j * step) % n]
            md.append((x, y) if (i + j) % 2 == 0 else (y, x))
        mds.append(md)
    comp = _comp(w, ed, r)
    si = stage_index(reg, r["id"])
    sd = w.tables["standings"]
    row: dict = {}
    for g, lst in enumerate(sides):
        s0 = sd.n
        sd.append(w.ids.allocate_many(Kind.RECORD, len(lst)), comp_id=comp, season=ed["season"], club_id=np.array(lst, dtype=np.int64),
                  grp=g, stage=si)
        row.update({c: s0 + i for i, c in enumerate(lst)})
    _book_schedule(w, rt, ed, reg, r, mds, row, "MD")
    rd["groups"] = sides
    rd["entrants"] = sides[0] + sides[1]
    w.log_event("IntlGroupsDrawn", {"edition": _ekey(ed), "round": r["id"], "groups": [len(x) for x in sides], "cross_league": True})


# ----------------------------------------------------------------------------------------------------------- complete
def round_matches(w, ed, reg, r) -> np.ndarray:
    mt = w.tables["matches"]
    if not mt.n:
        return np.zeros(0, dtype=np.int64)
    comp = _comp(w, ed, r)
    return np.nonzero((mt.col("comp_id") == comp) & (mt.col("season") == ed["season"]) & (mt.col("stage") == stage_index(reg, r["id"])))[0]


def _round_finished(w, ed, reg, r) -> bool:
    idx = round_matches(w, ed, reg, r)
    return bool((w.tables["matches"].col("status")[idx] == 1).all()) if len(idx) else True


def _push(w, ed, reg, target, clubs, kind="in"):
    """Clubs reach ``target``. A club already holding a place in the target's exclusive group (it qualified twice) does
    not take a second one: the slot is left to the regulation's replacement (logged)."""
    if not target:
        ed["out"] += [int(c) for c in clubs]
        return
    from .qualification import _comp_group
    held = _held(ed, reg, pending_only=True).get(_comp_group(reg, round_def(reg, target)["comp"]), {})
    rd = ed["rounds"][target]
    rd.setdefault(kind, [])
    for c in clubs:
        c = int(c)
        if c in held and held[c] != target:
            w.log_event("IntlDoubleQualification", {"edition": _ekey(ed), "club": c, "round": target, "already": held[c],
                                                    "reason": "already holds a place in this competition group; slot not duplicated"})
            continue
        if c not in rd[kind]:
            rd[kind].append(c)


def _table_order(w, ed, reg, r, rows) -> list:
    sd = w.tables["standings"]
    o = tables.order(w, rows, r.get("tiebreak") or reg["tiebreak"], _comp(w, ed, r), ed["season"], stage_index(reg, r["id"]))
    return [int(sd.cols["club_id"][x]) for x in o.tolist()]


def _record_stats(w, ed, rows) -> None:
    sd = w.tables["standings"]
    st = ed.setdefault("stats", {})
    for x in np.asarray(rows).tolist():
        gf, ga = int(sd.cols["gf"][x]), int(sd.cols["ga"][x])
        st[str(int(sd.cols["club_id"][x]))] = [int(sd.cols["pts"][x]), gf - ga, gf]


def _complete(w, rt, ed, reg, r) -> None:
    from .cups import tie_result
    rd = ed["rounds"][r["id"]]
    key = _ekey(ed)
    if r["type"] in ("league_phase", "groups", "cross_league"):
        si = stage_index(reg, r["id"])
        sd = w.tables["standings"]
        comp = _comp(w, ed, r)
        base = (sd.col("comp_id") == comp) & (sd.col("season") == ed["season"]) & (sd.col("stage") == si)
        if r["type"] == "league_phase":
            rows = np.nonzero(base)[0]
            order = _table_order(w, ed, reg, r, rows)
            _record_stats(w, ed, rows)
            rd["order"] = order
            placed = set()
            for kind, t, pk, spec in flows(reg, r["id"]):
                if kind == "places":
                    a, b = spec
                    _push(w, ed, reg, t, order[a - 1:b], pk)
                    placed |= set(order[a - 1:b])
            ed["out"] += [c for c in order if c not in placed]
            rd["state"] = DONE
            w.log_event("IntlLeaguePhaseFinished", {"edition": key, "round": r["id"], "top8": order[:8]})
            return
        standing = []
        for g in range(len(rd.get("groups", []))):
            rows = np.nonzero(base & (sd.col("grp") == g))[0]
            standing.append(_table_order(w, ed, reg, r, rows) if len(rows) else [])
            _record_stats(w, ed, rows)
        rd["standing"] = standing
        placed = set()
        for kind, t, pk, pos in flows(reg, r["id"]):
            if kind == "group_places":
                clubs = [g[pos - 1] for g in standing if len(g) >= pos]
                _push(w, ed, reg, t, _ranked(ed, clubs) if r.get("rank_places") else clubs, pk)
                placed |= set(clubs)
            elif kind == "best_places":                 # the best clubs at one position across the groups (record)
                p_, n_ = pos
                clubs = _ranked(ed, [g[p_ - 1] for g in standing if len(g) >= p_])[:n_]
                _push(w, ed, reg, t, clubs, pk)
                placed |= set(clubs)
        ed["out"] += [c for g in standing for c in g if c not in placed]
        rd["order"] = [c for g in standing for c in g]
        rd["state"] = DONE
        w.log_event("IntlGroupStageFinished", {"edition": key, "round": r["id"], "winners": [g[0] for g in standing if g]})
        return
    winners, losers = [], []
    for t in rd["ties"]:
        wnr, lsr, _ga, _gb, how = tie_result(w, rt, int(t["tie"]))
        t["winner"], t["how"] = int(wnr), how
        winners.append(int(wnr)); losers.append(int(lsr))
    winners += [int(c) for c in rd["byes"]]
    rd["winners"], rd["losers"] = winners, losers
    rd["state"] = DONE
    if r.get("final"):
        if rd["ties"]:
            win, lose = winners[0], losers[0]
            comp = _comp(w, ed, r)
            w.meta["intl"]["history"].setdefault(f"{ed['confed']}:{r['comp']}", []).append([ed["season"], win, lose])
            w.tables["season_results"].append(w.ids.allocate_many(Kind.RECORD, 2), comp_id=comp, season=ed["season"],
                                              club_id=np.array([win, lose]), pos=np.array([1, 2]), pts=0, gf=0, ga=0, move=0)
            w.log_event("IntlTitleWon", {"edition": key, "comp": r["comp"], "winner": win, "runner_up": lose, "decided_by": rd["ties"][0]["how"]})
        elif winners:
            w.meta["intl"]["history"].setdefault(f"{ed['confed']}:{r['comp']}", []).append([ed["season"], winners[0], 0])
    if not r.get("final") or r.get("winners") or r.get("losers"):
        _push(w, ed, reg, r.get("winners"), winners)
        _push(w, ed, reg, r.get("losers"), losers)
    w.log_event("IntlRoundFinished", {"edition": key, "round": r["id"], "winners": len(winners), "losers": len(losers)})


def _all_reservations(w) -> dict:
    from . import stages
    return stages.reservations(w)


def table_coefficient(w, comp: int, season: int, club: int) -> float:
    """Seeding value used as a table tie-break: the value frozen at the edition's allocation."""
    st = w.meta.get("intl", {})
    ci = st.get("comp_index", {}).get(str(int(comp)))
    if not ci:
        return 0.0
    ed = st["editions"].get(f"{ci[0]}:{int(season)}")
    return float(ed["seed_coef"].get(str(int(club)), 0.0)) if ed else 0.0


# ------------------------------------------------------------------------------------------------------------ metrics
def date_deviation(w) -> dict:
    """Per confederation and date kind ('official' = dates of the regulation's own dated season; 'synthetic' = later
    seasons projected by whole weeks, or rounds whose dates the data marks SYNTHETIC): matches, matches on a candidate date, mean / max distance in days to the nearest candidate."""
    st = w.meta.get("intl", {})
    mt = w.tables["matches"]
    out: dict = {}
    for ed in st.get("editions", {}).values():
        reg = regulation(w, ed["confed"])
        for r in reg["rounds"]:
            idx = round_matches(w, ed, reg, r)
            if not len(idx):
                continue
            days = round_days(reg, r["id"], ed["season"])
            kind = "official" if official_dates(reg, r["id"], ed["season"]) else "synthetic"
            acc = out.setdefault(f"{ed['confed']}:{kind}", {"matches": 0, "on_date": 0, "sum_abs": 0, "max_abs": 0})
            for i in idx.tolist():
                k = (int(mt.cols["leg"][i]) - 1) if r["type"] == "ties" else (int(mt.cols["round"][i]) % 100 - 1)
                cands = days[min(max(k, 0), len(days) - 1)]
                dev = min(abs(int(mt.cols["day"][i]) - c) for c in cands)
                acc["matches"] += 1
                acc["on_date"] += dev == 0
                acc["sum_abs"] += dev
                acc["max_abs"] = max(acc["max_abs"], dev)
    for acc in out.values():
        acc["mean_abs_days"] = round(acc.pop("sum_abs") / max(1, acc["matches"]), 2)
    return out
