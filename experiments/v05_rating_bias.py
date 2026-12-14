"""Where does the public rating lean? Mean error (public estimate - truth, ability points) and the prior's error, by age,
playing time and club standing. Read only.

    python experiments/v05_rating_bias.py synthetic:<days> | <saved world dir>
"""
import sys
from pathlib import Path

import numpy as np

from footballuniverse import knowledge as K
from footballuniverse.db.generator import generate_world
from footballuniverse.persistence import load_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER


def measure(w, label):
    pt, ct = w.tables["persons"], w.tables["clubs"]
    rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != 0))[0]
    truth = pt.cols["ability"][rows].astype(float)
    mu = K.public(w, rows)[0]
    levels = K._squad_levels(w)[0]
    level = levels[K.club_rows(w, pt.cols["club_id"][rows])]
    age = K.ages(w, rows)
    played = K.playing_share(w, rows) if hasattr(K, "playing_share") else None
    ids, minutes, _ = K._exposure(w)
    mins = np.zeros(len(rows))
    if len(ids):
        at = np.minimum(np.searchsorted(ids, pt.id[rows]), len(ids) - 1)
        mins = np.where(ids[at] == pt.id[rows], minutes[at], 0.0)
    vis = K.visibility(w, rows)
    print(f"== {label}: {len(rows)} players, mean error {float((mu - truth).mean()):+.1f}, mae {float(np.abs(mu - truth).mean()):.1f}")
    groups = {"age<19": age < 19, "19-20": (age >= 19) & (age < 21), "21-23": (age >= 21) & (age < 24), "24-30": (age >= 24) & (age < 31), "31+": age >= 31,
              "vis low": vis < 0.3, "vis mid": (vis >= 0.3) & (vis < 0.55), "vis high": vis >= 0.55}
    if mins.max() > 0:
        groups.update({"min 0": mins == 0, "min <900": (mins > 0) & (mins < 900), "min <2700": (mins >= 900) & (mins < 2700), "min 2700+": mins >= 2700})
    for name, g in groups.items():
        if g.sum() < 30:
            continue
        print(f"  {name:10s} n={int(g.sum()):7d}  rating-truth {float((mu[g] - truth[g]).mean()):+6.1f}   truth-squad level {float((truth[g] - level[g]).mean()):+6.1f}")


def main():
    for arg in sys.argv[1:]:
        if arg.startswith("synthetic:"):
            days = int(arg.split(":")[1])
            w = generate_world("small", seed=3)[0]
            if days:
                Simulation(w).run_days(days)
        else:
            w = load_world(Path(arg))
        measure(w, arg)


if __name__ == "__main__":
    main()
