"""Wyscout "Soccer match event dataset" (Pappalardo et al., figshare, CC BY 4.0): per-player aggregation.

Season 2017/18 of England, Spain, Italy, Germany, France, plus Euro 2016 and World Cup 2018. These are HISTORICAL
observations of playing style, never a current ability. Raw files and the aggregate stay in ``data/wyscout`` (not in Git);
attribution and file checksums are in ``data/wyscout/SOURCE.json``.

CLI:  python -m footballuniverse.db.wyscout aggregate
"""
from __future__ import annotations

import json
import os
import re
import zipfile
from collections import defaultdict
from pathlib import Path

SOURCE = "wyscout-open"
ATTRIBUTION = ("Wyscout soccer match event dataset: L. Pappalardo, P. Cintia, A. Rossi, E. Massucco et al., figshare "
               "collection 4415000, CC BY 4.0 (Pappalardo et al., Scientific Data 6:236, 2019).")
ACCURATE, WON, KEY_PASS, ASSIST, GOAL, INTERCEPTION, HEAD, RED, YELLOW = 1801, 703, 302, 301, 101, 1401, 403, 1701, 1702
TAKE_ON = (503, 504)


def data_dir() -> Path:
    return Path(os.environ.get("FU_WYSCOUT_DIR") or Path(__file__).resolve().parents[3] / "data" / "wyscout")


def text(s) -> str:
    """Names in the dataset are partly double-escaped ('Alav\\\\u00e9s')."""
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s or "")


def match_minutes(match: dict) -> dict:
    """{player id: minutes} from line-ups, substitutions and red cards (a match counts 90 or 120 minutes)."""
    full = 120 if match.get("duration") in ("ExtraTime", "Penalties") else 90
    out: dict = {}
    for td in match["teamsData"].values():
        f = td.get("formation") or {}
        for p in f.get("lineup") or []:
            out[p["playerId"]] = full
        subs = f.get("substitutions")
        for s in subs if isinstance(subs, list) else []:
            minute = min(int(s["minute"]), full)
            if s["playerOut"] in out:
                out[s["playerOut"]] = minute
            out[s["playerIn"]] = max(1, full - minute)
    return out


def count_event(c: dict, e: dict) -> None:
    """Add one event to a player's counters."""
    ev, sub = e["eventId"], e.get("subEventId")
    tags = {t["id"] for t in e.get("tags", [])}
    pos = e.get("positions") or [{}]
    x = pos[0].get("x", 50)
    ok = ACCURATE in tags
    if ev == 8:                                                     # pass
        c["passes"] += 1; c["passes_ok"] += ok
        if sub == 80:
            c["crosses"] += 1; c["crosses_ok"] += ok
        elif sub in (83, 84):
            c["long"] += 1; c["long_ok"] += ok
        elif sub == 86:
            c["smart"] += 1; c["smart_ok"] += ok
        if len(pos) > 1 and pos[1].get("x", 0) - x > 25:
            c["progressive"] += 1
    elif ev == 10:                                                  # shot
        c["shots"] += 1; c["shots_ok"] += ok; c["goals"] += GOAL in tags
        c["headed_shots"] += HEAD in tags
        c["long_shots"] += x < 83
        c["box_shots"] += x >= 83
    elif ev == 1:                                                   # duel
        won = WON in tags
        kind = {10: "air", 11: "attack", 12: "defend", 13: "loose"}.get(sub)
        if kind:
            c[kind] += 1; c[kind + "_won"] += won
        if sub == 11 and tags & set(TAKE_ON):
            c["take_on"] += 1; c["take_on_won"] += won
    elif ev == 7:
        c["touches"] += sub == 72; c["clearances"] += sub == 71; c["accelerations"] += sub == 70
    elif ev == 2:
        c["fouls"] += 1; c["yellow"] += YELLOW in tags; c["red"] += RED in tags
    elif ev == 3:
        c["set_pieces"] += sub in (30, 31, 32, 33, 35)
        c["goals"] += sub in (33, 35) and GOAL in tags
        c["goal_kicks"] += sub == 34
    elif ev == 9:                                                   # save attempt: goal tag = conceded
        c["save_tries"] += 1; c["saves"] += GOAL not in tags
    elif ev == 4:
        c["gk_leaving"] += 1; c["gk_leaving_ok"] += ok
    c["interceptions"] += INTERCEPTION in tags
    c["key_passes"] += KEY_PASS in tags
    c["assists"] += ASSIST in tags


def aggregate(raw: Path | None = None) -> dict:
    """{"players": {wyId: {"profile": ..., "halves": [counters of odd matches, counters of even matches]}}}.
    The two halves allow a held-out check of the statistical model."""
    raw = raw or data_dir() / "raw"
    players = {int(p["wyId"]): p for p in json.loads((raw / "players.json").read_text(encoding="utf-8"))}
    halves: dict = defaultdict(lambda: [defaultdict(float), defaultdict(float)])
    played: dict = defaultdict(int)
    last: dict = {}
    with zipfile.ZipFile(raw / "matches.zip") as mz, zipfile.ZipFile(raw / "events.zip") as ez:
        for name in sorted(mz.namelist()):
            matches = sorted(json.load(mz.open(name)), key=lambda m: m["dateutc"])
            half_of: dict = {}
            for m in matches:
                for pid, minutes in match_minutes(m).items():
                    k = played[pid] % 2
                    played[pid] += 1
                    half_of[(m["wyId"], pid)] = k
                    halves[pid][k]["minutes"] += minutes
                    halves[pid][k]["matches"] += 1
                    last[pid] = max(last.get(pid, ""), m["dateutc"][:10])
            for e in json.load(ez.open(name.replace("matches_", "events_"))):
                k = half_of.get((e["matchId"], e["playerId"]))
                if k is not None:
                    count_event(halves[e["playerId"]][k], e)
    ranks: dict = defaultdict(lambda: [0.0, 0.0, defaultdict(float)])
    pr = raw / "playerank.json"
    if pr.exists():
        for r in json.loads(pr.read_text(encoding="utf-8")):
            a = ranks[r["playerId"]]
            a[0] += r["playerankScore"] * r["minutesPlayed"]
            a[1] += r["minutesPlayed"]
            a[2][r["roleCluster"]] += r["minutesPlayed"]
    out = {}
    for pid, h in halves.items():
        p = players.get(pid)
        if not p:
            continue
        rk = ranks.get(pid)
        out[str(pid)] = {
            "profile": {"short": text(p.get("shortName")), "first": text(p.get("firstName")), "middle": text(p.get("middleName")),
                        "last": text(p.get("lastName")), "birth": p.get("birthDate"), "height": p.get("height"), "foot": p.get("foot"),
                        "role": (p.get("role") or {}).get("code2"), "passport": text((p.get("passportArea") or {}).get("name")),
                        "birth_area": text((p.get("birthArea") or {}).get("name"))},
            "halves": [dict(h[0]), dict(h[1])], "last_match": last[pid],
            "playerank": rk[0] / rk[1] if rk and rk[1] else None,
            "cluster": max(rk[2], key=rk[2].get) if rk and rk[2] else None}
    return {"source": SOURCE, "attribution": ATTRIBUTION, "players": out}


def total(entry: dict) -> dict:
    a, b = entry["halves"]
    return {k: a.get(k, 0) + b.get(k, 0) for k in set(a) | set(b)}


def load() -> dict | None:
    p = data_dir() / "aggregate.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main(argv=None) -> int:
    agg = aggregate()
    out = data_dir() / "aggregate.json"
    out.write_text(json.dumps(agg, ensure_ascii=False), encoding="utf-8")
    print(f"{len(agg['players'])} players aggregated -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
