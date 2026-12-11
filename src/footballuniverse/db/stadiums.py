"""Stadium names and capacities. First choice: the pinned local snapshot (club profiles); second: Wikidata (CC0), cached on
disk by ``python -m footballuniverse.db.stadiums fetch`` (one query). Building a world reads local files only. A club with
neither gets an estimated capacity when its accounts are opened (``finance.ensure``)."""
from __future__ import annotations

import json
import sys
import time

from . import net, wikidata

SOURCE = "Transfermarkt club profiles (pinned local snapshot, local use only)"
SOURCE_WD = "Wikidata P115 home venue and P1083 capacity (CC0), joined by Transfermarkt id P7223"
QUERY = """SELECT ?tm ?venueLabel ?capacity WHERE {
  ?club wdt:P7223 ?tm; wdt:P115 ?venue. ?venue wdt:P1083 ?capacity.
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }"""
FILE = "tm_stadiums.json"


def cache_path():
    return wikidata.default_dir() / FILE


def fetch(log=print) -> dict:
    body = net.fetch("wikidata", wikidata.ENDPOINT, form={"query": QUERY}, headers={"Accept": "application/sparql-results+json"},
                     user_agent=wikidata.USER_AGENT, timeout=300)
    rows = [{k: v["value"] for k, v in r.items()} for r in json.loads(body)["results"]["bindings"]]
    data = {"retrieved": time.strftime("%Y-%m-%d"), "source": wikidata.ENDPOINT, "licence": "CC0-1.0 (Wikidata)", "rows": rows}
    cache_path().parent.mkdir(parents=True, exist_ok=True)
    cache_path().write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    log(f"stadiums: {len(rows)} rows")
    return data


def cached() -> dict:
    """{Transfermarkt club id: (venue name, capacity)}; of several listed venues the largest."""
    f = cache_path()
    if not f.exists():
        return {}
    out: dict = {}
    for r in json.loads(f.read_text(encoding="utf-8"))["rows"]:
        try:
            seats = int(float(r["capacity"]))
        except (KeyError, ValueError):
            continue
        if 100 <= seats <= 135_000 and seats > out.get(r["tm"], ("", 0))[1]:
            out[r["tm"]] = (r.get("venueLabel", ""), seats)
    return out


def apply(w, cat, layer) -> dict:
    """Set ``clubs.capacity`` and remember the stadium name of every club a source knows."""
    report = {"source": SOURCE, "source_wikidata": SOURCE_WD, "from_snapshot": 0, "from_wikidata": 0, "with_name": 0}
    names: dict = {}
    ct = w.tables["clubs"]
    open_data = cached()
    done: set = set()
    refs = cat.conn.execute("SELECT external_id, internal_id FROM external_refs WHERE provider='transfermarkt' AND entity_type='club'").fetchall()
    for external, club_id in refs:
        club_id = int(club_id)
        if club_id in done or not ct.has(club_id):
            continue
        profile = (layer.profiles.get(str(external)) if layer is not None else None) or {}
        seats, name = profile.get("stadiumSeats"), profile.get("stadiumName")
        key = "from_snapshot"
        if not (isinstance(seats, (int, float)) and 100 <= seats <= 135_000):
            venue = open_data.get(str(external))
            if venue is None:
                if name:
                    names[str(club_id)] = str(name)
                continue
            name, seats, key = name or venue[0], venue[1], "from_wikidata"
        ct.cols["capacity"][ct.row(club_id)] = int(seats)
        report[key] += 1
        done.add(club_id)
        if name:
            names[str(club_id)] = str(name)
    report["with_name"] = len(names)
    w.meta["stadiums"] = names
    w.meta["stadium_data"] = report
    return report


if __name__ == "__main__":
    if sys.argv[1:] == ["fetch"]:
        fetch()
    else:
        print("usage: python -m footballuniverse.db.stadiums fetch")
