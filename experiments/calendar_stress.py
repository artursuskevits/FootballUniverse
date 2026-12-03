"""Calendar stress: saturated seasons (largest league that fits + a second division + an inter-division play-off + the
national cup with replays + continental/national-team dates), measured over two seasons.

Reports per scenario: whether the season fit (or was rejected explicitly with ScheduleInfeasible), calendar conflicts,
delayed season starts, and how much the future-stage RESERVATIONS block: reserved club-days vs the club-days those
clubs actually played on reserved dates (a reservation that is never used blocks a club for nothing).
Usage: .venv/Scripts/python.exe experiments/calendar_stress.py [out.json]"""
import json
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "tests"))

from footballuniverse import pyramid, schedule, stages                       # noqa: E402
from footballuniverse.competition_checks import check_competition_consistency  # noqa: E402
from footballuniverse.schedule import ScheduleInfeasible                     # noqa: E402
from footballuniverse.sim import Simulation                                  # noqa: E402
from test_pyramid import pyramid_world, with_comps, PLAYOFF                  # noqa: E402


class ReservationMeter:
    """Samples rt.reserved every day: club-days reserved, and of those, club-days on which the club then played."""

    def __init__(self):
        self.reserved = {}            # (club, day) -> True

    def sample(self, w):
        for d, clubs in w.rt.reserved.items():                # every future day held for a stage not started yet
            for c in clubs:
                self.reserved[(int(c), int(d))] = True

    def report(self, w):
        mt = w.tables["matches"]
        played = set()
        for h, a, d in zip(mt.col("home").tolist(), mt.col("away").tolist(), mt.col("day").tolist()):
            played.add((int(h), int(d))); played.add((int(a), int(d)))
        used = sum(1 for k in self.reserved if k in played)
        clubs = {c for c, _ in self.reserved}
        return {"reserved_club_days": len(self.reserved), "used_club_days": used, "clubs_with_reservations": len(clubs),
                "reserved_days_per_club": round(len(self.reserved) / len(clubs), 1) if clubs else 0,
                "unused_share": round(1 - used / len(self.reserved), 3) if self.reserved else 0.0}


def scenario(name, top, second, seasons=2, seed=5, code="ENG"):
    w, arow, comps = pyramid_world({"P": (1, top, 0), "C": (2, second, 0)}, code=code, seed=seed)
    aid = int(w.tables["assocs"].id[arow])
    pyramid.assign(w, aid, with_comps(PLAYOFF, comps))
    at = w.tables["assocs"]
    sim, meter = Simulation(w), ReservationMeter()
    t0 = time.perf_counter()
    out = {"scenario": name, "top": top, "second": second}
    closed = 0
    try:
        started = False
        for _ in range(400 * seasons + 200):
            sim.step_day()
            if w.calendar.today % 3 == 0:
                meter.sample(w)
            if at.cols["state"][arow] == 1:
                started = True
            elif started:
                closed += 1
                started = False
                if closed >= seasons:
                    break
    except ScheduleInfeasible as e:
        out["infeasible"] = str(e)
    ev = [e for e in w.events.pending()]
    out.update({"seasons_closed": closed, "violations": check_competition_consistency(w),
                "season_start_delayed": sum(1 for e in ev if e.type == "SeasonStartDelayed" and e.payload["assoc_id"] == aid),
                "replays": sum(1 for e in ev if e.type == "ReplaysScheduled"), "rest_waived": sum(1 for e in ev if e.type == "MinimumRestWaived"),
                "matches": int(w.tables["matches"].n), "seconds": round(time.perf_counter() - t0, 1)})
    out.update(meter.report(w))
    return out


def main(out=None):
    s = schedule.season_start_day(2026, 8, 0)
    first, last = schedule.season_window(2026, 8, 0, s)
    nmax = schedule.max_double_round_robin(first, last, 8, 1)
    res = {"window": [first, last], "capacity_rounds": schedule.capacity(first, last, 8, 1), "max_double_round_robin": nmax,
           "runs": [scenario("typical 20+24", 20, 24), scenario("saturated top flight", nmax - 2, 24),
                    scenario("top flight at capacity + play-off (must be rejected)", nmax, 24, seasons=1),
                    scenario("over capacity (must be rejected)", nmax + 2, 24, seasons=1)]}
    print(json.dumps(res, indent=1))
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
