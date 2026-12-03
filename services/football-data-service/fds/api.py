"""v2 endpoints of the Football Data Service (the original /competitions, /clubs, /players routes are untouched)."""
from __future__ import annotations

import json
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .adapters import PackAdapter
from .jobs import Runner
from .store import Store


class DiscoverBody(BaseModel):
    adapter: str
    countries: List[str]


class ImportBody(BaseModel):
    adapter: str
    competitions: Optional[List[str]] = None       # default: every discovered competition of the adapter that has a tier or is a pack/file


def make_router(store: Store, runner: Runner, background: bool = True) -> APIRouter:
    r = APIRouter(prefix="/v2", tags=["football-data-service"])

    @r.get("/sources")
    def sources():
        return {"sources": [a.describe() for a in runner.adapters.values()],
                "rate_limit_state": store.source_states(),
                "policy": "No source is crawled beyond its terms; refusals (403/429/CAPTCHA) pause the job and are never bypassed."}

    @r.post("/competitions/discover")
    def discover(b: DiscoverBody):
        if b.adapter not in runner.adapters:
            raise HTTPException(404, f"unknown adapter {b.adapter}")
        jid = runner.enqueue_discovery(b.adapter, b.countries)
        runner.kick() if background else runner.run_job(jid)
        return store.job_get(jid)

    @r.get("/competitions")
    def competitions(source: Optional[str] = None, country: Optional[str] = None):
        q, p = "SELECT uid,source,country,name,tier,season,status,licence,note FROM competitions WHERE 1=1", []
        if source:
            q += " AND source=?"; p.append(source)
        if country:
            q += " AND country=?"; p.append(country)
        with store.lock:
            rows = store.conn.execute(q + " ORDER BY country, tier, name", p).fetchall()
        return [dict(zip(("uid", "source", "country", "name", "tier", "season", "status", "licence", "note"), x)) for x in rows]

    @r.post("/imports")
    def start_import(b: ImportBody):
        if b.adapter not in runner.adapters:
            raise HTTPException(404, f"unknown adapter {b.adapter}")
        uids = b.competitions
        if uids is None:
            with store.lock:
                uids = [x[0] for x in store.conn.execute("SELECT uid FROM competitions WHERE source=?", (b.adapter,))]
        jid = runner.enqueue_import(b.adapter, uids)
        runner.kick() if background else runner.run_job(jid)
        return store.job_get(jid)

    @r.get("/jobs/{jid}")
    def job(jid: int):
        j = store.job_get(jid)
        if not j:
            raise HTTPException(404, "no such job")
        j["failed_items"] = store.job_failed_items(jid)
        return j

    @r.post("/jobs/{jid}/resume")
    def resume(jid: int):
        j = store.job_get(jid)
        if not j:
            raise HTTPException(404, "no such job")
        store.job_set_status(jid, "queued")
        runner.kick() if background else runner.run_job(jid)
        return store.job_get(jid)

    @r.get("/cache/stats")
    def cache_stats():
        return store.cache_stats()

    @r.get("/reports/coverage")
    def report():
        return store.report()

    @r.get("/export/clubs")
    def export_clubs():
        """Normalised, deduplicated clubs with all source ids and provenance, as a checksummed database pack for the offline simulation."""
        clubs = [{"name": c["name"], "country": c["country"], "ext_id": c["sources"][0]["ext_id"], "competition": c["sources"][0]["competition"], "sources": c["sources"]}
                 for c in store.export_clubs()]
        return {"manifest": {"name": "fds-export", "version": "1", "licence": "mixed - see per-club source licences", "source": "football-data-service"},
                "clubs": clubs, "sha256": PackAdapter.checksum(clubs)}

    return r
