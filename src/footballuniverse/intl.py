"""International club competitions (stage E1 architecture, E2 UEFA pilot): ONE generic orchestrator driven by
per-confederation regulation data (``data/intl_<confed>_v1.json``). Nothing here names a confederation.

Model
* An edition = one season of a confederation's club competitions (e.g. UEFA 2026 = UCL + UEL + UECL 2026/27). It lives in
  ``w.meta['intl']['editions']['UEFA:2026']`` (JSON, insertion-ordered): the allocation (``qualification.allocate``: every
  entry with route, reason and basis), the seeding coefficients frozen at allocation, and per round its state, entrants,
  ties, winners/losers, byes and (league phase) final order. Matches are ordinary rows of the ``matches`` table
  (comp = the competition, stage = the round's index inside its competition), so the match engine, statistics, history and
  save/load work unchanged; a world saved mid-qualification or mid-tournament resumes identically.
* Rounds are data: ``ties`` (one or two legs; seeded draw with country protection and prohibited pairings, or the
  league-phase pairings lp_kpo / lp_r16, or a fixed bracket) and ``league_phase`` (Swiss model, ``swiss.py``).
  Flows between rounds and competitions are data too: ``winners`` -> round, ``losers`` -> round (e.g. UCL Q1 losers ->
  UECL Q2), league phase ``top`` / ``middle``. A round is drawn as soon as every round feeding it is finished.
* Calendar: regulation dates are fixed per season (projected by whole weeks for later seasons, SYNTHETIC). A tie keeps its
  date if both clubs are free (rest day before/after); otherwise a domestic LEAGUE match of a club is moved
  (``make_room``, logged), then the alternative dates, then the first free day before the next round. International
  windows and the club's own confederation's tournament blocks are never used. Domestic cups avoid the reserved dates of
  every club still alive in the edition (``reservations``); top divisions avoid the dates when planned
  (``league_avoid_days``).
* Coefficients: ``coefficients.py``; qualification: ``qualification.py``.
"""
from __future__ import annotations

import datetime as _dt
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import tables
from .ids import Kind

_DATA_DIR = Path(__file__).parent / "data"
CONFED_DATA = {"UEFA": "intl_uefa_v1.json"}
WAITING, DRAWN, DONE = 0, 1, 2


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
    """[(round id, 'winners'|'losers'|'top'|'middle')] of the rounds feeding ``rid``."""
    return _index(reg["version"])[2].get(rid, [])


@lru_cache(maxsize=None)
def _index(version: str):
    reg = _by_version(version)
    by_id = {r["id"]: r for r in reg["rounds"]}
    si, cnt = {}, {}
    for r in reg["rounds"]:
        si[r["id"]] = cnt.get(r["comp"], 0)
        cnt[r["comp"]] = si[r["id"]] + 1
    src: dict = {}
    for r in reg["rounds"]:
        for k in ("winners", "losers", "top", "middle"):
            if r.get(k):
                src.setdefault(r[k], []).append((r["id"], k))
    return by_id, si, src


def is_intl_comp(w, comp: int) -> bool:
    return str(int(comp)) in w.meta.get("intl", {}).get("comp_index", {})


def ko_format():
    from .cups import KnockoutFormat
    return KnockoutFormat("international club tie", extra_time=True, penalties=True, replay=False,
                          origin="regulation data (no away goals; extra time and penalties)")


# ------------------------------------------------------------------------------------------------------------- setup
def setup(w, cat=None, confeds=("UEFA",)) -> dict:
    """Attach the real regulations of ``confeds`` to a world: their competitions (the synthetic continental cups of that
    confederation are renamed and reused, missing ones created) and the initial title holders (resolved by external id
    through the catalog, never by name). The synthetic continental system keeps running for every other confederation."""
    st = w.meta.setdefault("intl", {"version": 1, "confeds": {}, "editions": {}, "history": {}, "comp_index": {}, "skipped": []})
    ct, cf, cl = w.tables["comps"], w.tables["confeds"], w.tables["clubs"]
    report = {}
    for confed in confeds:
        data = CONFED_DATA[confed]
        reg = load(data)
        conf_id = int(cf.ids()[list(cf.str_cols["code"]).index(confed)])
        comps = {}
        for code, c in reg["competitions"].items():
            sel = np.nonzero((ct.col("kind") == 2) & (ct.col("confed_id") == conf_id) & (ct.col("tier") == c["tier"]))[0]
            if len(sel):
                cid = int(ct.id[sel[0]])
                ct.str_cols["name"][int(sel[0])] = c["name"]
            else:
                cid = int(w.ids.allocate_many(Kind.COMPETITION, 1)[0])
                ct.append(np.array([cid]), assoc_id=0, confed_id=conf_id, tier=c["tier"], kind=2, strength=80.0 - 6 * c["tier"],
                          origin=0, name=[c["name"]])
            comps[code] = cid
            st["comp_index"][str(cid)] = [confed, code]
        th = {}
        for code, t in reg["initial"]["title_holders"].items():
            club = None
            if cat is not None and t.get("transfermarkt"):
                club = cat.resolve_ref("transfermarkt", "club", t["transfermarkt"])
            if club and cl.has(int(club)):
                th[code] = {"club": int(club), "basis": f"{t['status']}: {t['won']} (Transfermarkt id {t['transfermarkt']})"}
            else:
                th[code] = {"club": 0, "basis": "UNKNOWN",
                            "note": f"title holder {t['club']} (Transfermarkt id {t.get('transfermarkt')}) is not resolvable in this "
                                    "world (unknown, not absent): berth vacant and rebalanced"}
        st["confeds"][confed] = {"data": data, "confed_id": conf_id, "comps": comps, "initial_title_holders": th}
        report[confed] = {"comps": comps, "title_holders": th, "regulation": reg["version"], "status": reg["status"]}
        w.log_event("IntlRegulationAttached", {"confed": confed, "regulation": reg["version"], "comps": comps})
    return report


# ------------------------------------------------------------------------------------------------------------ dates
def _base_date(md: str, season: int) -> _dt.date:
    plus = md.startswith("+")
    m, d = (int(x) for x in md.lstrip("+").split("-"))
    return _dt.date(season + (1 if plus else 0), m, d)


@lru_cache(maxsize=None)
def _round_days(version: str, rid: str, season: int) -> tuple:
    reg = _by_version(version)
    r = _index(version)[0][rid]
    s0 = int(reg["initial"]["season"])
    weeks = int(round((season - s0) * 365.2425 / 7))
    spec = r["legs"] if r["type"] == "ties" else r["matchdays"]
    out = []
    for leg in spec:
        days = [(_base_date(x, s0) + _dt.timedelta(weeks=weeks)).toordinal() for x in leg]
        if season != s0:
            # a projected date inside an international window moves by whole weeks to the nearest week outside it
            from . import nations
            for shift in (0, -7, 7, -14, 14, -21, 21):
                if not any(nations.in_window(d + shift) for d in days):
                    days = [d + shift for d in days]
                    break
        out.append(tuple(days))
    return tuple(out)


def round_days(reg: dict, rid: str, season: int) -> list:
    """[[candidate days of leg/matchday 1], ...] for the edition of ``season``."""
    return [list(x) for x in _round_days(reg["version"], rid, int(season))]


def dates_status(reg: dict, season: int) -> str:
    return reg["status"]["dates_2026"] if season == int(reg["initial"]["season"]) else "SYNTHETIC (projected by whole weeks)"


@lru_cache(maxsize=None)
def _season_days(version: str, season: int) -> frozenset:
    reg = _by_version(version)
    out = set()
    for r in reg["rounds"]:
        for leg in _round_days(version, r["id"], season):
            out.update(leg)
    return frozenset(out)


def league_avoid_days(w, rt, clubs, tier, window) -> set:
    """Days (+-1) a top division keeps clear of its confederation's international club-competition dates."""
    st = w.meta.get("intl")
    if not st or tier != 1:
        return set()
    conf_ids = {rt.confed_of(int(c)) for c in clubs}
    out: set = set()
    y0, y1 = _dt.date.fromordinal(int(window[0])).year, _dt.date.fromordinal(int(window[1])).year
    for confed, c in st["confeds"].items():
        if c["confed_id"] not in conf_ids:
            continue
        reg = regulation(w, confed)
        for s in range(y0 - 1, y1 + 1):
            for d in _season_days(reg["version"], s):
                if window[0] - 1 <= d <= window[1] + 1:
                    out.update((d - 1, d, d + 1))
    return out


# ------------------------------------------------------------------------------------------------------- reservations
def _potential(ed: dict, reg: dict, rid: str, memo: dict) -> set:
    if rid in memo:
        return memo[rid]
    rd = ed["rounds"][rid]
    s = set(rd["direct"]) | set(rd["in"]) | set(rd.get("seeds", []))
    for src, _k in sources(reg, rid):
        sr = ed["rounds"][src]
        if sr["state"] == DRAWN:
            s |= set(sr["entrants"])
        elif sr["state"] == WAITING:
            s |= _potential(ed, reg, src, memo)
    memo[rid] = s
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


def make_room(w, rt, clubs, d: int) -> bool:
    """Move the clubs' DOMESTIC LEAGUE matches pending on d-1..d+1 to another free day (the international date has
    priority, as in real calendars). Returns False (moving nothing) if a blocking match is not a movable league match."""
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
            new = rt.free_day([h, a], old + 1, max_shift=60)
            rt.move_match(r, new)
            w.log_event("MatchRescheduled", {"match_row": int(r), "comp_id": int(mt.cols["comp_id"][r]), "from": old, "to": int(new),
                                             "reason": "international club-competition date has priority"})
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
    for d in range(start, max(limit, start) + 1):
        if not closed(d) and _free(rt, clubs, d):
            w.log_event("IntlMatchMoved", {"what": what, "planned": cands, "day": d, "reason": "clubs not free on the regulation dates"})
            return d
    d = rt.free_day(clubs, max(limit, start))
    w.log_event("IntlMatchMoved", {"what": what, "planned": cands, "day": d, "reason": "no free day before the next round"})
    return d


# -------------------------------------------------------------------------------------------------------------- daily
def daily(w, rt) -> None:
    """Allocate a new edition at its cutoff, draw every round whose feeders are finished, close finished rounds."""
    st = w.meta.get("intl")
    if not st:
        return
    today = w.calendar.today
    year = _dt.date.fromordinal(today).year
    for confed in st["confeds"]:
        reg = regulation(w, confed)
        key = f"{confed}:{year}"
        if key in st["editions"] or key in st["skipped"]:
            continue
        m, d = (int(x) for x in reg["allocation_cutoff"].split("-"))
        first = min(min(leg) for r in reg["rounds"] for leg in round_days(reg, r["id"], year))
        if today < _dt.date(year, m, d).toordinal() and year != int(reg["initial"]["season"]):
            continue
        if today > first - 2:
            st["skipped"].append(key)
            w.log_event("IntlEditionSkipped", {"edition": key, "reason": "the world reached this season after its first round"})
            continue
        _allocate(w, rt, confed, year)
    for ed in st["editions"].values():
        if not ed.get("finished"):
            _advance(w, rt, ed)


def _title_holders(w, confed: str, season: int, reg: dict) -> dict:
    st = w.meta["intl"]
    if season == int(reg["initial"]["season"]):
        return st["confeds"][confed]["initial_title_holders"]
    out = {}
    for code in reg["competitions"]:
        h = [x for x in st["history"].get(f"{confed}:{code}", []) if x[0] == season - 1]
        out[code] = {"club": int(h[0][1]), "basis": f"simulated: won the {season - 1} final"} if h else \
            {"club": 0, "basis": "UNKNOWN", "note": f"no {code} final of {season - 1} in the world: berth vacant"}
    return out


def _allocate(w, rt, confed: str, season: int) -> None:
    from . import qualification
    reg = regulation(w, confed)
    initial = season == int(reg["initial"]["season"])
    alloc = qualification.allocate(w, confed, season, reg, _title_holders(w, confed, season, reg), initial)
    _complete_fields(w, reg, alloc, confed, season, initial)
    ed = {"confed": confed, "season": season, "regulation": reg["version"],
          "status": "PARTIAL" if season <= reg["valid_seasons"][1] else "PARTIAL (2024-27 rules carried forward)",
          "dates": dates_status(reg, season), "allocated_on": w.calendar.today, "initial": initial,
          "ranking": alloc["ranking"], "ranking_status": alloc["ranking_status"], "entries": alloc["entries"],
          "excluded": alloc["excluded"], "moves": alloc["moves"], "seed_coef": alloc["seed_coef"], "out": [], "finished": False,
          "rounds": {r["id"]: {"state": WAITING, "direct": list(alloc["direct"][r["id"]]), "in": [], "entrants": [], "byes": [],
                               "ties": [], "winners": [], "losers": [], "order": []} for r in reg["rounds"]}}
    w.meta["intl"]["editions"][f"{confed}:{season}"] = ed
    w.log_event("IntlEditionAllocated", {"edition": f"{confed}:{season}", "entries": sum(1 for e in alloc["entries"] if e["club"]),
                                        "vacant": sum(1 for e in alloc["entries"] if not e["club"]), "ranking_status": alloc["ranking_status"],
                                        "initial": initial})
    rt.reserved = _all_reservations(w)


def projected_sizes(reg: dict, direct: dict) -> dict:
    """Round sizes implied by the direct entries and the flows (an odd tie round sends its top seed through on a bye)."""
    size: dict = {}
    for r in reg["rounds"]:
        n = len(direct[r["id"]])
        for src, k in sources(reg, r["id"]):
            m = size[src]
            ties = round_def(reg, src)["type"] == "ties"
            if k == "winners":
                n += (m + 1) // 2 if ties else 0
            elif k == "losers":
                n += m // 2
            elif k == "top":
                n += min(8, m)
            elif k == "middle":
                n += max(0, min(24, m) - 8)
        size[r["id"]] = n
    return size


def _complete_fields(w, reg: dict, alloc: dict, confed: str, season: int, initial: bool) -> None:
    """A league phase short of its regulation size (berths left vacant: data missing, unfilled specials) gets the missing
    places from the next league clubs of the best-ranked associations (labelled SYNTHETIC replacement entries)."""
    from . import coefficients, qualification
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
    progressed = True
    while progressed:
        progressed = False
        for r in reg["rounds"]:
            rd = ed["rounds"][r["id"]]
            if rd["state"] == DRAWN and _round_finished(w, ed, reg, r):
                _complete(w, rt, ed, reg, r)
                progressed = True
            elif rd["state"] == WAITING and all(ed["rounds"][s]["state"] == DONE for s, _ in sources(reg, r["id"])):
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
    """Seed order: club coefficient frozen at allocation, then reputation (labelled tie-break), then id."""
    cl = w.tables["clubs"]
    sc = ed["seed_coef"]
    return sorted(set(int(c) for c in clubs), key=lambda c: (-sc.get(str(c), 0.0), -int(cl.cols["reputation"][cl.row(c)]), c))


def _rng(w):
    return w.rng.get("intl")


def _comp(w, ed, r) -> int:
    return int(w.meta["intl"]["confeds"][ed["confed"]]["comps"][r["comp"]])


def _draw(w, rt, ed, reg, r) -> None:
    rd = ed["rounds"][r["id"]]
    ent = []
    for c in rd["direct"] + rd["in"] + rd.get("seeds", []):
        if int(c) not in ent:
            ent.append(int(c))
    rd["entrants"] = ent
    if not ent:
        rd["state"] = DONE
        w.log_event("IntlRoundEmpty", {"edition": f"{ed['confed']}:{ed['season']}", "round": r["id"]})
        return
    rd["state"] = DRAWN
    rd["drawn_on"] = w.calendar.today
    if r["type"] == "league_phase":
        _draw_league_phase(w, rt, ed, reg, r, rd)
    else:
        _draw_ties(w, rt, ed, reg, r, rd)
    rt.reserved = _all_reservations(w)


def _ties_seeded(w, ed, reg, ent):
    rng = _rng(w)
    order = _seed_sorted(w, ed, ent)
    byes = []
    if len(order) % 2:
        byes = [order.pop(0)]                         # odd field: the top seed advances (labelled approximation of UEFA rebalancing)
    h = len(order) // 2
    seeded, unseeded = order[:h], order[h:]
    assoc = _assoc_of(w, order)
    bad = {frozenset(p) for p in reg.get("prohibited_pairs", [])}
    ok = lambda a, b: assoc[a] != assoc[b] and frozenset((assoc[a], assoc[b])) not in bad     # noqa: E731
    from .stages import _constrained_pairs
    pairs = _constrained_pairs(seeded, unseeded, ok, rng)
    violations = sum(1 for a, b in pairs if not ok(a, b))
    ties = []
    for a, b in pairs:
        first, second = (a, b) if rng.random() < 0.5 else (b, a)      # the draw decides who hosts the first leg
        ties.append({"a": int(first), "b": int(second)})
    return ties, byes, violations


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
    if pairing == "lp_kpo":
        ties = _ties_kpo(w, rd)
    elif pairing == "lp_r16":
        ties = _ties_r16(w, ed, reg, rd, r)
    elif pairing == "bracket":
        src = next((s for s, k in sources(reg, r["id"]) if k == "winners"), None)
        win = [int(c) for c in ed["rounds"][src]["winners"]] if src else list(ent)
        if sorted(win) == sorted(ent) and len(win) % 2 == 0:
            rng = _rng(w)
            ties = []
            for i in range(0, len(win), 2):
                a, b = (win[i], win[i + 1]) if rng.random() < 0.5 else (win[i + 1], win[i])
                ties.append({"a": a, "b": b})
    if ties is None:
        if pairing != "seeded":
            w.log_event("IntlPairingFallback", {"edition": f"{ed['confed']}:{ed['season']}", "round": r["id"],
                                                "reason": "field does not match the regulation's pairing scheme; seeded draw used"})
        ties, byes, viol = _ties_seeded(w, ed, reg, ent)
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
    w.log_event("IntlRoundDrawn", {"edition": f"{ed['confed']}:{ed['season']}", "round": r["id"], "ties": len(ties), "byes": byes,
                                   "pairing": pairing, "country_protection_violations": viol})


def _draw_league_phase(w, rt, ed, reg, r, rd) -> None:
    from . import swiss
    rng = _rng(w)
    ent = _seed_sorted(w, ed, rd["entrants"])
    holders = [e["club"] for e in ed["entries"] if e["club"] and e["route"] == f"title_holder:{r['comp']}"]
    if holders and holders[0] in ent:                # the title holder heads pot 1
        ent.remove(holders[0]); ent.insert(0, holders[0])
    pots, per_pot = int(r["pots"]), int(r["per_pot"])
    n_md = len(r["matchdays"])
    unit = pots if (len(ent) // pots) % 2 == 0 or per_pot == 2 else 2 * pots
    if len(ent) % unit or len(ent) % 2:
        # the field could not be completed to the regulation size: the lowest seeds drop out (logged, never silent)
        keep = len(ent) - len(ent) % (2 * pots)
        cut, ent = ent[keep:], ent[:keep]
        ed["out"] += cut
        w.log_event("IntlLeaguePhaseFieldCut", {"edition": f"{ed['confed']}:{ed['season']}", "round": r["id"], "dropped": cut})
    assoc = _assoc_of(w, ent)
    ent = _feasible_pots(w, ed, r, ent, assoc, pots)
    matches, ms = swiss.draw(rng, ent, assoc, pots, per_pot, 2, reg.get("prohibited_pairs", []))
    mds = swiss.matchdays(rng, matches, n_md)
    if ms != 2:
        w.log_event("IntlDrawConstraintRelaxed", {"edition": f"{ed['confed']}:{ed['season']}", "round": r["id"], "max_same_association": ms})
    comp = _comp(w, ed, r)
    si = stage_index(reg, r["id"])
    sd, mt = w.tables["standings"], w.tables["matches"]
    s0 = sd.n
    sd.append(w.ids.allocate_many(Kind.RECORD, len(ent)), comp_id=comp, season=ed["season"], club_id=np.array(ent, dtype=np.int64), grp=0, stage=si)
    row = {c: s0 + i for i, c in enumerate(ent)}
    days = round_days(reg, r["id"], ed["season"])
    prev = {c: -10 ** 9 for c in ent}
    for k, md in enumerate(mds):
        cands = days[k]
        limit = (days[k + 1][0] - 3) if k + 1 < len(days) else days[k][-1] + 10
        for j, e in enumerate(md):
            h, a = matches[e]
            rot = cands[j % len(cands):] + cands[:j % len(cands)]           # spread a matchday over its days
            d = _book(w, rt, [h, a], rot, max(prev[h], prev[a]) + 3, limit, f"{r['id']} MD{k + 1} {h} v {a}")
            prev[h] = prev[a] = d
            m0 = mt.n
            mt.append(w.ids.allocate_many(Kind.MATCH, 1), comp_id=comp, season=ed["season"], round=100 * si + k + 1, day=d, home=h, away=a,
                      hg=0, ag=0, status=0, hrow=row[h], arow=row[a], stage=si)
            rt.add_pending(np.array([m0]), np.array([d]))
    rd["entrants"] = ent
    size = len(ent) // pots
    rd["pots"] = [ent[i * size:(i + 1) * size] for i in range(pots)]
    w.log_event("IntlLeaguePhaseDrawn", {"edition": f"{ed['confed']}:{ed['season']}", "round": r["id"], "clubs": len(ent),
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
        while True:
            pot = ent[p * size:(p + 1) * size]
            cnt: dict = {}
            for c in pot:
                cnt[assoc[c]] = cnt.get(assoc[c], 0) + 1
            over = sorted((a for a, k in cnt.items() if k > cap), key=lambda a: (-cnt[a], a))
            if not over:
                break
            a = over[0]
            x = max((i for i in range(p * size, (p + 1) * size) if assoc[ent[i]] == a))
            ys = [i for i in range((p + 1) * size, (p + 2) * size) if assoc[ent[i]] != a]
            if not ys:
                break
            y = ys[0]
            w.log_event("IntlPotAdjusted", {"edition": f"{ed['confed']}:{ed['season']}", "round": r["id"], "down": ent[x], "up": ent[y],
                                            "pot": p + 1, "reason": f"more than {cap} clubs of {a} in one pot (estimated coefficients)"})
            ent[x], ent[y] = ent[y], ent[x]
    return ent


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


def _push(ed, target, clubs, kind="in"):
    if target:
        ed["rounds"][target].setdefault(kind, [])
        ed["rounds"][target][kind] += [int(c) for c in clubs]
    else:
        ed["out"] += [int(c) for c in clubs]


def _complete(w, rt, ed, reg, r) -> None:
    from .cups import tie_result
    rd = ed["rounds"][r["id"]]
    key = f"{ed['confed']}:{ed['season']}"
    if r["type"] == "league_phase":
        si = stage_index(reg, r["id"])
        sd = w.tables["standings"]
        comp = _comp(w, ed, r)
        rows = np.nonzero((sd.col("comp_id") == comp) & (sd.col("season") == ed["season"]) & (sd.col("stage") == si))[0]
        o = tables.order(w, rows, reg["tiebreak"], comp, ed["season"], si)
        order = [int(sd.cols["club_id"][x]) for x in o.tolist()]
        rd["order"] = order
        _push(ed, r.get("top"), order[:8], "seeds")
        _push(ed, r.get("middle"), order[8:24])
        ed["out"] += order[24:]
        rd["state"] = DONE
        w.log_event("IntlLeaguePhaseFinished", {"edition": key, "round": r["id"], "top8": order[:8]})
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
        return
    _push(ed, r.get("winners"), winners)
    _push(ed, r.get("losers"), losers)
    w.log_event("IntlRoundFinished", {"edition": key, "round": r["id"], "winners": len(winners), "losers": len(losers)})


def _all_reservations(w) -> dict:
    from . import stages
    return stages.reservations(w)


def table_coefficient(w, comp: int, season: int, club: int) -> float:
    """Club coefficient used as a league-phase tie-break: the value frozen at the edition's allocation."""
    st = w.meta.get("intl", {})
    ci = st.get("comp_index", {}).get(str(int(comp)))
    if not ci:
        return 0.0
    ed = st["editions"].get(f"{ci[0]}:{int(season)}")
    return float(ed["seed_coef"].get(str(int(club)), 0.0)) if ed else 0.0
