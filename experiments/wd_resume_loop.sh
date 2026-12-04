#!/bin/bash
# Resume the paused Wikidata season discovery at most every 30 min (far beyond the source's Retry-After); bounded to 16 rounds.
# Stops as soon as the discovery job reports "completed" (also "completed_with_errors": the failed items are listed in the job and are
# not retried in a loop) or nothing is missing. Exit 0 = completed, 2 = rounds exhausted without completion.
# Earlier version (2026-12-03, kept only in data/fds/) waited for "done", a status the job never writes, and idled to round 16 with exit 1.
cd "$(dirname "$0")/.." || exit 1
ROUNDS=${WD_ROUNDS:-16}
WAIT=${WD_WAIT_S:-1800}
for i in $(seq 1 "$ROUNDS"); do
  sleep "$WAIT"
  cool=$(.venv/Scripts/python.exe -c "from footballuniverse.db import net; print(net.store().source_states().get('wikidata',{}).get('cooling_down'))")
  [ "$cool" = "True" ] && { echo "$(date -Iseconds) round $i: cooling down, skipped" >> data/fds/wd_resume.log; continue; }
  .venv/Scripts/python.exe -m footballuniverse.db.discovery run seasons > data/fds/wd_discovery.out 2>&1
  status=$(grep -o '"status": "[a-z_]*"' data/fds/wd_discovery.out | head -1 | cut -d'"' -f4)
  echo "$(date -Iseconds) round $i: $(grep -o '"fetched_this_run": [0-9]*' data/fds/wd_discovery.out) status=$status" >> data/fds/wd_resume.log
  case "$status" in completed|completed_with_errors) exit 0 ;; esac
  grep -q '"missing_after": 0' data/fds/wd_discovery.out && exit 0
done
exit 2
