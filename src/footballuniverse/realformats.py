"""Real competition formats (subphase D): the pilot regulations of ``data/competition_formats_v1.json`` applied to a real
world. Every competition carries per-section statuses (VERIFIED / PARTIAL / UNKNOWN / SYNTHETIC); the competition's overall
status is COMPUTED here, never written by hand: VERIFIED only if every section is VERIFIED, UNKNOWN only if all are.

``apply(w)`` (called when a real/hybrid world is created) assigns formats (``stages.assign``) and pyramids
(``pyramid.assign``) to the competitions it finds by association code + name, sets association calendars and club regions
given by the data, and records a report in ``w.meta['real_formats']``: per competition its season, sources, statuses,
whether the format was applied, and the MISMATCHES between the world's data and the chosen season (participant counts,
calendar, missing lower divisions). Competitions not listed keep the labelled engine default.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np

from . import formats, pyramid, stages

_DATA = Path(__file__).parent / "data" / "competition_formats_v1.json"
SECTIONS = ("participants", "stages", "ranking", "points", "movement", "qualification", "restrictions")
STATUSES = ("VERIFIED", "PARTIAL", "UNKNOWN", "SYNTHETIC")


def load() -> dict:
    return json.loads(_DATA.read_text(encoding="utf-8"))


def status(sections: dict) -> str:
    vals = [sections.get(k, "UNKNOWN") for k in SECTIONS]
    bad = [v for v in vals if v not in STATUSES]
    if bad:
        raise ValueError(f"unknown status {bad}")
    if all(v == "VERIFIED" for v in vals):
        return "VERIFIED"
    if all(v == "UNKNOWN" for v in vals):
        return "UNKNOWN"
    return "PARTIAL"


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch)).lower().strip()


def _comp_by_name(w, aid: int) -> dict:
    ct = w.tables["comps"]
    ids = ct.ids()[(ct.col("assoc_id") == aid) & (ct.col("kind") == 0)]
    return {_norm(ct.str_cols["name"][ct.row(int(c))]): int(c) for c in ids.tolist()}


def apply(w, data: dict | None = None) -> dict:
    data = data or load()
    at, ct, cl = w.tables["assocs"], w.tables["comps"], w.tables["clubs"]
    codes = list(at.str_cols["code"])
    report = {"version": data["version"], "checked_on": data["checked_on"], "competitions": [], "pyramids": [], "calendars": []}
    for a in data["associations"]:
        if a["code"] not in codes:
            report["competitions"].append({"assoc": a["code"], "applied": False, "why": "association not in the world"})
            continue
        ar = codes.index(a["code"])
        aid = int(at.id[ar])
        by_name = _comp_by_name(w, aid)
        cal = a.get("calendar")
        if cal:
            old = int(at.cols["start_month"][ar])
            entry = {"assoc": a["code"], "start_month": cal["start_month"], "world_had": old, "status": cal["status"], "note": cal["note"]}
            if old != cal["start_month"] and int(at.cols["state"][ar]) == 0:
                from .calendars import next_start_on_or_after
                at.cols["start_month"][ar] = cal["start_month"]
                at.cols["next_start"][ar] = next_start_on_or_after(w.calendar.today, cal["start_month"], int(at.cols["start_offset"][ar]))[0]
                entry["applied"] = True
            else:
                entry["applied"] = old == cal["start_month"]
            if cal.get("season_end"):                  # last day of the season (play-offs included), "MM-DD" of the next year
                w.meta.setdefault("season_end", {})[a["code"]] = cal["season_end"]
                entry["season_end"] = cal["season_end"]
            report["calendars"].append(entry)
        for c in a["competitions"]:
            rec = {"assoc": a["code"], "name": c["name"], "season": a["season"], "tier": c["tier"],
                   "status": status(c["sections"]), "sections": c["sections"], "sources": [data["sources"][s] | {"id": s} for s in c["sources"]],
                   "notes": c.get("notes", ""), "mismatches": []}
            cid = by_name.get(_norm(c["name"]))
            if cid is None:
                rec.update(applied=False, why="competition not in the world")
                report["competitions"].append(rec)
                continue
            n = int(((cl.col("comp_id") == cid) & (cl.col("alive") == 1)).sum())
            if n != c["participants"]:
                rec["mismatches"].append(f"world has {n} clubs, the {a['season']} season has {c['participants']}")
            for code, names in (c.get("regions") or {}).items():
                want = {_norm(x) for x in names}
                hit = 0
                for k in np.nonzero(cl.col("comp_id") == cid)[0].tolist():
                    if _norm(cl.str_cols["name"][k]) in want:
                        cl.cols["region"][k] = int(code); hit += 1
                if hit != len(names):
                    rec["mismatches"].append(f"region {code}: {hit} of {len(names)} listed clubs found by name")
            spec = copy.deepcopy(c["format"])
            spec.setdefault("status", rec["status"])
            try:
                stages.assign(w, cid, spec)
                rec.update(applied=True, comp_id=cid, format_key=spec["key"])
            except formats.FormatError as e:
                rec.update(applied=False, why=f"format rejected by the engine: {e}")
            report["competitions"].append(rec)
        py = a.get("pyramid")
        if py:
            spec = copy.deepcopy(py)
            prec = {"assoc": a["code"], "key": spec["key"], "status": spec.get("status", "UNKNOWN"), "mismatches": [],
                    "season": a["season"], "sources": [data["sources"][s] | {"id": s} for s in spec.pop("sources", None) or
                                sorted({x for c in a["competitions"] for x in c["sources"]})]}
            keep = {}
            for k, d in spec["divisions"].items():
                cid = by_name.get(_norm(d["comp"]))
                if cid is None:
                    prec["mismatches"].append(f"division {d['comp']} not in the world")
                    continue
                keep[k] = dict(d, comp=cid)
                if d.get("participants"):
                    n = int(((cl.col("comp_id") == cid) & (cl.col("alive") == 1)).sum())
                    if n != d["participants"]:
                        prec["mismatches"].append(f"division {d['comp']}: world has {n} clubs, real {d['participants']} (incomplete coverage)")
                    del keep[k]["participants"]
            spec["divisions"] = keep
            dropped = [m["id"] for m in spec["movements"] if any(x not in keep for x in _touched(m))]
            spec["movements"] = [m for m in spec["movements"] if m["id"] not in dropped]
            if dropped:
                prec["mismatches"].append(f"movements not applied (division missing): {dropped}")
            try:
                pyramid.assign(w, aid, spec)
                prec["applied"] = True
            except (pyramid.PyramidError, formats.FormatError) as e:
                prec.update(applied=False, why=str(e))
            report["pyramids"].append(prec)
    w.meta["real_formats"] = report
    w.version += 1
    w.log_event("RealFormatsApplied", {"competitions": sum(1 for r in report["competitions"] if r.get("applied")),
                                       "pyramids": sum(1 for r in report["pyramids"] if r.get("applied"))})
    return report


def _touched(m: dict) -> list:
    if m["type"] == "direct":
        return [m["from"]] + (m["to"] if isinstance(m["to"], list) else [m["to"]])
    return [m["upper"]] + (m["lower"] if isinstance(m["lower"], list) else [m["lower"]]) + [p["division"] for p in m["participants"]]
