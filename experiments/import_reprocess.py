"""Subphase C/D data reprocessing of the LOCAL caches (no network): how many real clubs and divisions the real world
simulates now that regional parallel divisions and large dated tables are supported. Usage:
.venv/Scripts/python.exe experiments/import_reprocess.py [out.json]"""
import json
import sys
from collections import Counter

import numpy as np

from footballuniverse.db.modes import create_world


def main(out=None):
    w, cat, rep = create_world("real")
    wd = rep["wikidata"]
    cl, ct = w.tables["clubs"], w.tables["comps"]
    alive = cl.col("alive") == 1
    in_div = alive & np.isin(cl.col("comp_id"), ct.ids()[ct.col("kind") == 0])
    res = {"clubs": int(alive.sum()), "clubs_in_a_simulated_division": int(in_div.sum()), "clubs_without_division": int((alive & ~in_div).sum()),
           "league_divisions": int((ct.col("kind") == 0).sum()),
           "wikidata_divisions": wd["divisions"],
           "regional_groups_simulated": wd.get("regional_groups_simulated", []), "large_tables_simulated": wd.get("large_tables_simulated", []),
           "regional_groups_not_simulated": wd["regional_groups_not_simulated"], "multi_group_divisions_not_simulated": wd["multi_group_divisions_not_simulated"],
           "calendar_infeasible_not_simulated": wd["calendar_infeasible_not_simulated"],
           "unplaced_leagues": len(wd["unplaced_leagues"]),
           "unplaced_by_reason": dict(Counter(u[3].split(":")[0][:90] for u in wd["unplaced_leagues"]).most_common()),
           "japan": sorted((ct.str_cols["name"][r], int(ct.cols["tier"][r]), int(((cl.col("comp_id") == ct.id[r]) & alive).sum()))
                           for r in np.nonzero(ct.col("assoc_id") == int(w.tables["assocs"].id[list(w.tables["assocs"].str_cols["code"]).index("JPN")]))[0].tolist() if ct.cols["kind"][r] == 0),
           "nigeria": sorted((ct.str_cols["name"][r], int(ct.cols["tier"][r]), int(((cl.col("comp_id") == ct.id[r]) & alive).sum()))
                             for r in np.nonzero(ct.col("assoc_id") == int(w.tables["assocs"].id[list(w.tables["assocs"].str_cols["code"]).index("NGA")]))[0].tolist() if ct.cols["kind"][r] == 0)}
    print(json.dumps(res, indent=1, ensure_ascii=False))
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
