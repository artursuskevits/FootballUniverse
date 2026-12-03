"""Universal discovery of the real football world, as resumable jobs on the Football Data Service job queue.

Chain: confederation -> association -> competitions -> seasons -> participants (-> teams -> players by the squad importers).
Per association it caches the Wikidata answers the core importer reads (``seasons_<ISO>.json``: dated season participants;
``clubs_<ISO>.json``: current undated membership). No third infrastructure: jobs, items and resume are ``fds.store.Store`` (the
same tables the FDS service uses), the network is ``db/net.py`` (shared limiter, refusals never retried).

Rules: an item that is already cached is done without a request; a refusal (403/429/503/CAPTCHA) pauses the job and leaves the
item pending, so ``resume`` continues exactly there after the cool-down; a transient failure marks only that item failed.
A source that is not live-enabled pauses the job too (nothing is downloaded). Transfermarkt/Sofascore are not used here: their
automated use is not confirmed (docs/DATA_SERVICE_AUDIT_2026-12.md).

CLI:  python -m footballuniverse.db.discovery run seasons [ISO ...]   (default: every association without a cache file)
      python -m footballuniverse.db.discovery status
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import net, wikidata

ADAPTER = "core:wikidata"
KINDS = {"seasons": "seasons_{}.json", "clubs": "clubs_{}.json"}


def missing(kind: str, cache_dir=None, isos=None) -> list:
    d = Path(cache_dir) if cache_dir else wikidata.default_dir()
    return sorted(i for i in (isos or wikidata.ISO_TO_FIFA) if not (d / KINDS[kind].format(i)).exists())


def _open_job(st, kind: str, items: list) -> int:
    with st.lock:
        rows = st.conn.execute("SELECT id, params FROM jobs WHERE adapter=? AND kind=? AND status IN ('queued','running','paused') ORDER BY id",
                               (ADAPTER, "cache-" + kind)).fetchall()
    for jid, params in rows:                                       # resume the open job of this kind; new associations are added to it
        with st.tx():
            st.conn.executemany("INSERT OR IGNORE INTO job_items VALUES (?,?,?,NULL)", [(jid, k, "pending") for k in items])
            n = st.conn.execute("SELECT COUNT(*) FROM job_items WHERE job_id=?", (jid,)).fetchone()[0]
            st.conn.execute("UPDATE jobs SET total=? WHERE id=?", (n, jid))
        return int(jid)
    return st.job_create(ADAPTER, "cache-" + kind, {"kind": kind}, items)


def run(kind: str = "seasons", isos=None, cache_dir=None, log=print) -> dict:
    st = net.store()
    jid = _open_job(st, kind, missing(kind, cache_dir, isos) if isos is None else sorted(isos))
    st.job_set_status(jid, "running")
    fetched = 0
    while True:
        iso = st.job_next_pending_item(jid)
        if iso is None:
            break
        try:
            out = wikidata.fetch_country(iso, cache_dir, kind=kind)
            fetched += 1
            st.job_item_done(jid, iso)
            log(f"{iso}: {len(out['rows'])} rows" + (" (restricted to chained leagues)" if out.get("restricted_to_chained_leagues") else ""))
        except (net.AccessRefused, net.LiveNotAllowed) as e:       # stop; the item stays pending for resume
            st.job_set_status(jid, "paused", f"{type(e).__name__}: {e}")
            log(f"{iso}: PAUSED: {e}")
            return {**st.job_get(jid), "fetched_this_run": fetched}
        except (RuntimeError, net.Transient, OSError) as e:
            st.job_item_done(jid, iso, f"{type(e).__name__}: {e}")
            log(f"{iso}: failed: {e}")
    failed = st.job_failed_items(jid)
    st.job_set_status(jid, "completed_with_errors" if failed else "completed")
    return {**st.job_get(jid), "fetched_this_run": fetched, "failed": failed}


def status() -> dict:
    st = net.store()
    with st.lock:
        jobs = [st.job_get(r[0]) for r in st.conn.execute("SELECT id FROM jobs WHERE adapter=? ORDER BY id", (ADAPTER,))]
    return {"jobs": jobs, "sources": st.source_states(), "missing": {k: len(missing(k)) for k in KINDS}}


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] == "status":
        print(json.dumps(status(), indent=1, default=str))
        return 0
    if a[0] == "run":
        kind = a[1] if len(a) > 1 else "seasons"
        res = run(kind, a[2:] or None)
        print(json.dumps(res, indent=1, default=str))
        return 0 if res["status"].startswith("completed") else 3
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
