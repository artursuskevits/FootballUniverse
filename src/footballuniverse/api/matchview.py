"""The match page: only what a spectator sees (score, line-ups, timeline, statistics, ratings). No attribute, hidden trait
or fatigue value leaves the engine through here."""
from __future__ import annotations

import numpy as np

from .. import archive, matchengine as E, tactics as T
from ..calendar import format_day
from ..competitions import season_label_for
from ..dna import ROLES

_SHOWN = ("goals", "assists", "shots", "sot", "xg", "xa", "passes", "passes_ok", "key_passes", "dribbles", "dribbles_ok",
          "tackles", "interceptions", "duels", "duels_won", "fouls", "yellow", "red", "saves", "conceded", "offsides")


def _num(name: str, value) -> float | int:
    return round(float(value), 2) if name in ("xg", "xa") else int(value)


def match_profile(w, mid: int) -> dict:
    from .queries import _club_name
    mt = archive.view(w, "matches", where=lambda c: c["id"] == mid)
    found = np.nonzero(mt.ids() == mid)[0]
    if not len(found):
        raise KeyError("match")
    i = int(found[0])
    c = lambda n: int(mt.cols[n][i])                                      # noqa: E731
    ct, pt = w.tables["comps"], w.tables["persons"]
    comp, season, played = c("comp_id"), c("season"), c("status") == 1
    out = {"id": mid, "date": format_day(c("day")), "round": c("round"), "season": season,
           "label": season_label_for(w, comp, season), "comp_id": comp, "competition": ct.str_cols["name"][ct.row(comp)],
           "home_id": c("home"), "home": _club_name(w, c("home")), "away_id": c("away"), "away": _club_name(w, c("away")),
           "neutral": bool(c("neutral")), "played": played, "hg": c("hg") if played else None, "ag": c("ag") if played else None,
           "extra_time": bool(c("et")), "pens": [c("hpen"), c("apen")] if (c("hpen") or c("apen")) else None,
           "stats": None, "formations": None, "players": [], "events": [], "note": None}
    if not played:
        out["note"] = "Not played yet."
        return out
    ms = archive.view(w, "mstats", where=lambda c: c["match_id"] == mid)
    s = np.nonzero(ms.col("match_id") == mid)[0]
    if not len(s):
        out["note"] = "Played before match statistics were recorded: only the score is known."
        return out
    j = int(s[0])
    side = lambda p: {n: (round(float(ms.cols[f"{p}_{n}"][j]), 2) if n == "xg" else int(ms.cols[f"{p}_{n}"][j])) for n in E.TEAM}  # noqa: E731
    out["stats"] = {"home": side("h"), "away": side("a")}
    out["formations"] = {"home": T.FORM_NAMES[int(ms.cols["h_form"][j])], "away": T.FORM_NAMES[int(ms.cols["a_form"][j])]}
    name = lambda pid: pt.str_cols["name"][pt.row(pid)] if pid else None   # noqa: E731

    def records(table: str, kind: str):
        t = w.tables[table]
        sel = t.col("match_id") == mid
        if sel.any():
            return {k: t.col(k)[sel] for k in t.cols}
        return archive.match_rows(w, kind, mid, c("day"))

    mp = records("mplayers", "lines")
    if mp is not None:
        for r in np.lexsort((mp["slot"], mp["side"])).tolist():
            pid = int(mp["person_id"][r])
            out["players"].append({"person_id": pid, "name": name(pid), "side": int(mp["side"][r]),
                                   "role": ROLES[int(mp["role"][r])], "started": bool(mp["started"][r]),
                                   "on": int(mp["on_min"][r]), "off": int(mp["off_min"][r]),
                                   "minutes": int(mp["minutes"][r]), "rating": round(int(mp["rating"][r]) / 10, 1),
                                   **{n: _num(n, mp[n][r]) for n in _SHOWN}})
    ev = records("mevents", "events")
    if ev is not None:
        for r in range(len(ev["minute"])):
            p1, p2 = int(ev["person_id"][r]), int(ev["person2_id"][r])
            out["events"].append({"minute": int(ev["minute"][r]), "type": E.EVENT_NAMES[int(ev["kind"][r])],
                                  "side": int(ev["side"][r]), "person_id": p1, "name": name(p1),
                                  "other_id": p2 or None, "other": name(p2)})
    out["events"].sort(key=lambda e: e["minute"])
    if mp is None:
        out["note"] = "Player lines and the timeline of this match were not kept (played before the match archive)."
    return out
