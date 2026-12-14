"""Why did scenarios A (Narva) and E (semi-professional) buy nobody? Replays their scouting on a saved world and counts,
over every player under contract elsewhere, what stands in the way. Read only: nothing is saved.

    python experiments/v04_affordability.py <saved world dir> A|E out.json
"""
import json
import sys
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
import v04_scenarios as S  # noqa: E402
from footballuniverse import contracts, dealing, knowledge, market  # noqa: E402
from footballuniverse.api.app import create_app  # noqa: E402
from footballuniverse.state import ACTIVE, ROLE_PLAYER  # noqa: E402


def main():
    world_dir, which, out = Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3]
    with TestClient(create_app(saves_dir=world_dir.parent)) as client:
        assert client.post("/api/world/load", json={"name": world_dir.name}).status_code == 200
        w = client.app.state.session.world
        g = S.Game(client, [])
        cid = S.semi_pro(w) if which == "E" else S.club_id(w, S.CLUBS[which])
        g.post("/api/career/new", {"name": f"Scenario {which}", "age": 40, "nation": "ENG", "experience": "scout", "club_id": cid})
        g.post("/api/career/settings", {"stops": S.NO_STOPS})
        g.post("/api/director/scouting/automation", {"on": True})
        for scout in g.get("/api/director/scouting").get("scouts", [])[:3]:
            g.post("/api/director/scouting/assign", {"scout": scout["id"], "kind": "profile", "weeks": 8,
                                                     "filters": {"age_min": 18, "age_max": 23}})
        g.advance(45 if which == "A" else 30)
        pt, ct = w.tables["persons"], w.tables["clubs"]
        crow = ct.row(cid)
        _, squads = dealing._squads(w)
        own = squads.get(cid, np.zeros(0, dtype=np.int64))
        budget, room = float(ct.cols["transfer_budget"][crow]), dealing._wage_room(w, cid, crow)
        level = np.sort(knowledge.perceived(w, cid, own))[::-1]
        bar = float(level[min(14, len(level) - 1)])                  # would at least be among the first fifteen
        age = (w.calendar.today - pt.cols["birth_day"][:pt.n]) / 365.25
        rows = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER) & (pt.col("club_id") != cid)
                          & (age >= 18) & (age <= 25))[0]
        mu = knowledge.estimate(w, cid, rows)["mu"]
        rows = rows[mu >= bar]
        free = pt.cols["club_id"][rows] == 0
        value = market.market_value(w, rows)
        fee_ok = free | (value * 1.25 <= budget)
        demand = contracts.demand(w, rows, np.full(len(rows), crow))
        wage_ok = demand <= room
        rng = np.random.default_rng(1)

        def sample(idx, n=1500):
            return idx if len(idx) <= n else rng.choice(idx, n, replace=False)

        def registrable(idx):
            return np.array([market.may_register(w, int(rows[i]), crow, squads) for i in idx], dtype=bool)

        def willing(idx):
            res = []
            for i in idx:
                offer = min(1.3 * dealing._typical_wage(w, int(rows[i]), crow), max(room, 0))
                score = offer / max(demand[i], 1.0) - 1.0 + market._attraction(w, int(rows[i]), crow, 3)
                res.append(score >= -0.12)
            return np.array(res, dtype=bool)

        each = sample(np.arange(len(rows)))
        money = np.nonzero(fee_ok & wage_ok)[0]
        money_s = sample(money)
        reg = registrable(money_s)
        will = willing(money_s)
        both = money_s[reg & will]
        studied = set(knowledge.studied(w, cid))
        shown = {r["id"] for r in g.get("/api/director/scouting").get("studied", [])}
        ids = pt.id[rows]
        result = {
            "club": str(ct.str_cols["name"][crow]), "transfer_budget": int(budget), "wage_room": int(room), "squad": int(len(own)),
            "level_needed": round(bar, 1), "players_good_enough_18_25": int(len(rows)), "of_them_free_agents": int(free.sum()),
            "blocked_each_on_its_own_share": {
                "transfer fee above budget": round(float((~fee_ok).mean()), 3),
                "wage demand above wage room": round(float((~wage_ok).mean()), 3),
                "registration rule": round(float((~registrable(each)).mean()), 3),
                "would not come": round(float((~willing(each)).mean()), 3)},
            "affordable_fee_and_wage": int(len(money)), "of_those_sampled": int(len(money_s)),
            "registrable_share": round(float(reg.mean()), 3) if len(reg) else None,
            "willing_share": round(float(will.mean()), 3) if len(will) else None,
            "all_four_gates_estimate": int(round(len(money) * (len(both) / max(len(money_s), 1)))),
            "median_value": int(np.median(value)) if len(value) else 0, "median_wage_demand": int(np.median(demand)) if len(demand) else 0,
            "studied_total": len(studied), "shown_in_studied_list": len(shown),
            "studied_and_passing_money": int(sum(int(ids[i]) in studied for i in money)),
            "shown_and_passing_money": int(sum(int(ids[i]) in shown for i in money)),
        }
    Path(out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
