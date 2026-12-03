"""Job queue runner: discovery and import jobs over an adapter, resumable item by item (a restart repeats nothing that is done)."""
from __future__ import annotations

import threading
from typing import Dict, Optional

from .adapters import Adapter
from .http import AccessRefused
from .store import Store


class Runner:
    def __init__(self, store: Store, adapters: Dict[str, Adapter]):
        self.store, self.adapters = store, adapters
        self._thread: Optional[threading.Thread] = None
        self._wake = threading.Event()
        self._stop = False

    # ---- creating jobs
    def enqueue_discovery(self, adapter: str, countries: list) -> int:
        return self.store.job_create(adapter, "discover", {"countries": sorted(countries)}, sorted(countries))

    def enqueue_import(self, adapter: str, comp_uids: list) -> int:
        return self.store.job_create(adapter, "import", {"competitions": sorted(comp_uids)}, sorted(comp_uids))

    # ---- running
    def run_job(self, jid: int) -> dict:
        job = self.store.job_get(jid)
        ad = self.adapters[job["adapter"]]
        self.store.job_set_status(jid, "running")
        while True:
            key = self.store.job_next_pending_item(jid)
            if key is None:
                break
            try:
                if job["kind"] == "discover":
                    for c in ad.discover(key):
                        self.store.upsert_competition(c)
                else:
                    self._import_competition(ad, key)
                self.store.job_item_done(jid, key)
            except AccessRefused as e:                       # the source said no: stop the whole job, keep what is done, no retry loop
                self.store.job_item_done(jid, key, str(e))
                self.store.job_set_status(jid, "paused", f"access refused or not permitted: {e}")
                return self.store.job_get(jid)
            except Exception as e:                           # one bad item must not kill the job
                self.store.job_item_done(jid, key, f"{type(e).__name__}: {e}")
        failed = self.store.job_failed_items(jid)
        self.store.job_set_status(jid, "completed_with_errors" if failed else "completed", None)
        return self.store.job_get(jid)

    def _import_competition(self, ad: Adapter, uid: str) -> None:
        with self.store.lock:
            r = self.store.conn.execute("SELECT uid,source,ext_id,country,name,tier,season,retrieved,licence FROM competitions WHERE uid=?", (uid,)).fetchone()
        if r is None:
            raise KeyError(f"unknown competition {uid}: run discovery first")
        comp = dict(zip(("uid", "source", "ext_id", "country", "name", "tier", "season", "retrieved", "licence"), r))
        for c in ad.fetch(comp):
            self.store.add_club(comp["source"], c["ext_id"], c["name"], comp["country"], uid, comp["season"] or "", comp["retrieved"] or "", comp["licence"] or "")

    def resume_all(self) -> None:
        for jid in self.store.jobs_resumable():
            self.run_job(jid)

    # ---- background worker
    def start(self) -> None:
        if self._thread:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def kick(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop:
            self._wake.wait(timeout=5)
            self._wake.clear()
            try:
                self.resume_all()
            except Exception:
                pass
