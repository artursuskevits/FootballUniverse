"""StatsBomb Open Data: download and per-player aggregation (men's matches since mid-2021).

Terms (StatsBomb Public Data User Agreement, read in full 2026-12-07, copy in ``data/statsbomb/licence``): research use; the
data may not be distributed, reproduced for third parties, edited for redistribution or commercially exploited; published
analysis must carry the StatsBomb logo. Therefore NOTHING derived from it goes into Git: raw files, aggregate and calibration
stay in ``data/statsbomb``, and ``FU_STATSBOMB=off`` builds a world without it (required for any distributed or commercial use).

CLI:  python -m footballuniverse.db.statsbomb download | aggregate      (download needs FU_LIVE_ALLOWED=statsbomb)
"""
from __future__ import annotations

import gzip
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

SOURCE = "statsbomb-open"
ATTRIBUTION = "Data: StatsBomb Open Data (StatsBomb Public Data User Agreement: research use, no redistribution)."
BASE = "https://raw.githubusercontent.com/hudl/open-data/master/data/"
SINCE = "2021-06-01"


def data_dir() -> Path:
    return Path(os.environ.get("FU_STATSBOMB_DIR") or Path(__file__).resolve().parents[3] / "data" / "statsbomb")


def _read(p: Path):
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def _get(path: str, fetcher=None):
    """Local copy first; one polite request otherwise."""
    p = data_dir() / "raw" / (path.replace("/", "__") + ".gz")
    if not p.exists():
        from . import net
        body = (fetcher or (lambda u: net.fetch("statsbomb", u)))(BASE + path)
        json.loads(body)                                            # a broken answer is not stored
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            f.write(body)
        tmp.replace(p)
    return _read(p)


def download(fetcher=None, log=print) -> dict:
    seasons = [c for c in _get("competitions.json", fetcher) if c.get("competition_gender") == "male"]
    matches = {}
    for c in seasons:
        if str(c["season_name"])[:4] < "2020":
            continue
        for m in _get(f"matches/{c['competition_id']}/{c['season_id']}.json", fetcher):
            if m.get("match_date", "") >= SINCE:
                matches[m["match_id"]] = m
    log(f"{len(matches)} matches since {SINCE}")
    for n, mid in enumerate(sorted(matches), 1):
        _get(f"lineups/{mid}.json", fetcher)
        _get(f"events/{mid}.json", fetcher)
        if n % 50 == 0:
            log(f"  {n}/{len(matches)}")
    index = sorted(({"id": i, "date": m["match_date"], "home": m["home_team"]["home_team_name"],
                     "away": m["away_team"]["away_team_name"], "competition": m["competition"]["competition_name"],
                     "season": m["season"]["season_name"]} for i, m in matches.items()), key=lambda m: (m["date"], m["id"]))
    (data_dir() / "matches.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    return {"matches": len(index)}


def _clock(s: str) -> float:
    m, sec = s.split(":")[:2]
    return int(m) + int(sec) / 60.0


def position_of(name: str) -> tuple:
    """(role code, cluster) in the vocabulary of ``dna_stats.source_role``."""
    if name == "Goalkeeper":
        return "GK", ""
    if "Center Back" in name:
        return "DF", "CB"
    if name.endswith("Back"):
        return "DF", "left MF"
    if name in ("Left Midfield", "Right Midfield", "Left Wing", "Right Wing"):
        return ("MD" if "Midfield" in name else "FW"), "left MF"
    if "Midfield" in name:
        return "MD", "central MF"
    return "FW", "central FW"


def count_event(c: dict, e: dict) -> None:
    """Add one event to a player's counters (same counter names as the Wyscout aggregation; definitions differ per source)."""
    kind = e["type"]["name"]
    x = (e.get("location") or [60, 40])[0]
    body = e.get(kind.lower().replace(" ", "_").replace("*", "")) or {}
    name = lambda k: (body.get(k) or {}).get("name", "")            # noqa: E731
    if body.get("aerial_won"):
        c["air"] += 1; c["air_won"] += 1
    if kind == "Pass":
        ok = "outcome" not in body
        c["passes"] += 1; c["passes_ok"] += ok
        if body.get("cross"):
            c["crosses"] += 1; c["crosses_ok"] += ok
        if body.get("length", 0) >= 35:
            c["long"] += 1; c["long_ok"] += ok
        if name("technique") == "Through Ball":
            c["smart"] += 1; c["smart_ok"] += ok
        if ok and (body.get("end_location") or [x])[0] - x > 30:
            c["progressive"] += 1
        c["key_passes"] += bool(body.get("shot_assist") or body.get("goal_assist"))
        c["assists"] += bool(body.get("goal_assist"))
        c["set_pieces"] += name("type") in ("Corner", "Free Kick")
    elif kind == "Shot":
        c["shots"] += 1; c["goals"] += name("outcome") == "Goal"
        c["shots_ok"] += name("outcome") in ("Goal", "Saved", "Saved To Post")
        c["headed_shots"] += name("body_part") == "Head"
        c["long_shots" if x < 100 else "box_shots"] += 1
        c["set_pieces"] += name("type") in ("Free Kick", "Penalty")
    elif kind == "Duel":
        if name("type") == "Aerial Lost":
            c["air"] += 1
        elif name("type") == "Tackle":
            c["defend"] += 1; c["defend_won"] += name("outcome") in ("Won", "Success", "Success In Play", "Success Out")
    elif kind == "Dribble":
        won = name("outcome") == "Complete"
        c["attack"] += 1; c["attack_won"] += won; c["take_on"] += 1; c["take_on_won"] += won
    elif kind == "50/50":
        won = ((e.get("50_50") or {}).get("outcome") or {}).get("name", "").startswith(("Won", "Success"))
        c["loose"] += 1; c["loose_won"] += won
    elif kind == "Ball Recovery":
        c["loose"] += 1; c["loose_won"] += not body.get("recovery_failure")
    elif kind == "Interception":
        c["interceptions"] += 1
    elif kind in ("Foul Committed", "Bad Behaviour"):
        card = name("card")
        c["fouls"] += kind == "Foul Committed"
        c["yellow"] += card == "Yellow Card"; c["red"] += card in ("Red Card", "Second Yellow")
    elif kind == "Carry":
        c["accelerations"] += (body.get("end_location") or [x])[0] - x > 15
    elif kind == "Goal Keeper":
        t = name("type")
        if t in ("Shot Saved", "Shot Saved to Post", "Penalty Saved", "Goal Conceded", "Penalty Conceded"):
            c["save_tries"] += 1; c["saves"] += "Saved" in t
        elif t in ("Keeper Sweeper", "Collected"):
            c["gk_leaving"] += 1


def aggregate() -> dict:
    """{"players": {id: entry}} in the format of ``db.wyscout.aggregate`` plus ``teams`` (national team appearances)."""
    index = json.loads((data_dir() / "matches.json").read_text(encoding="utf-8"))
    raw = data_dir() / "raw"
    halves: dict = defaultdict(lambda: [defaultdict(float), defaultdict(float)])
    profile, played, last, positions = {}, Counter(), {}, defaultdict(Counter)
    national: dict = defaultdict(lambda: defaultdict(float))
    seen: set = set()
    for m in index:
        key = (m["date"], m["home"], m["away"])
        if key in seen:
            continue
        seen.add(key)
        events = _read(raw / f"events__{m['id']}.json.gz")
        end = max((e["minute"] + e["second"] / 60.0 for e in events if e["period"] <= 4), default=90.0)
        half_of = {}
        for team in _read(raw / f"lineups__{m['id']}.json.gz"):
            for p in team["lineup"]:
                spells = p.get("positions") or []
                minutes = sum(max(0.0, (_clock(s["to"]) if s.get("to") else end) - _clock(s["from"])) for s in spells
                              if s.get("from_period", 1) <= 4)
                if minutes <= 0:
                    continue
                pid = p["player_id"]
                for s in spells:
                    positions[pid][s["position"]] += 1
                k = played[pid] % 2
                played[pid] += 1
                half_of[pid] = k
                halves[pid][k]["minutes"] += round(minutes)
                halves[pid][k]["matches"] += 1
                last[pid] = max(last.get(pid, ""), m["date"])
                profile[pid] = {"short": p.get("player_nickname") or "", "first": p["player_name"], "middle": "", "last": "",
                                "birth": None, "height": 0, "foot": "", "passport": (p.get("country") or {}).get("name"), "birth_area": None}
                if team["team_name"] == (p.get("country") or {}).get("name"):
                    national[pid][team["team_name"]] += round(minutes)
        for e in events:
            pid = (e.get("player") or {}).get("id")
            if pid in half_of and e["period"] <= 4:
                count_event(halves[pid][half_of[pid]], e)
    out = {}
    for pid, h in halves.items():
        code, cluster = position_of(positions[pid].most_common(1)[0][0])
        out[str(pid)] = {"profile": {**profile[pid], "role": code}, "halves": [dict(h[0]), dict(h[1])], "last_match": last[pid],
                         "playerank": None, "cluster": cluster, "national": dict(national.get(pid, {}))}
    return {"source": SOURCE, "attribution": ATTRIBUTION, "matches": len(seen), "players": out}


def load() -> dict | None:
    if os.environ.get("FU_STATSBOMB", "").lower() == "off":
        return None
    p = data_dir() / "aggregate.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def calibration() -> dict | None:
    p = data_dir() / "calibration.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main(argv=None) -> int:
    cmd = (argv or sys.argv[1:] or ["aggregate"])[0]
    if cmd == "download":
        print(download(log=lambda s: print(s, flush=True)))
        return 0
    from .. import dna_stats
    agg = aggregate()
    (data_dir() / "aggregate.json").write_text(json.dumps(agg, ensure_ascii=False), encoding="utf-8")
    cal = dna_stats.calibrate(agg, min_minutes=270)
    (data_dir() / "calibration.json").write_text(json.dumps(cal, indent=1, sort_keys=True), encoding="utf-8")
    import numpy as np
    print(f"{agg['matches']} matches, {len(agg['players'])} players")
    for r, v in cal["roles"].items():
        gain = [1 - s["heldout"]["shrunk"] / s["heldout"]["role_mean"] for s in v["features"].values() if s["heldout"]["role_mean"] > 0]
        print(f"{r}: {v['players']} players, {v['regulars']} regulars; held-out error vs role mean {np.median(gain):+.0%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
