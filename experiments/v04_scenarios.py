"""v0.4 gameplay scenarios A-F on a saved world, through the HTTP API the interface uses. Nothing is edited by hand.

Usage: python experiments/v04_scenarios.py <saved world dir> <scenario A-F> <out.json>
Every step records what the game answered, refusals included; a refusal is a result, not an error of the script.
"""
import json
import sys
import os
import time
from pathlib import Path

from fastapi.testclient import TestClient

from footballuniverse import dealing
from footballuniverse import director as D
from footballuniverse.api.app import create_app
from footballuniverse.invariants import check_invariants

CLUBS = {"A": "JK Trans Narva", "B": "Ajax Amsterdam", "C": "Real Madrid", "D": "CR Flamengo", "E": None, "F": None}
NO_STOPS = {k: False for k in ("offer", "negotiation", "offer_expiry", "coach", "owner", "injury", "contract", "job",
                               "sack_threat", "finance", "youth", "window", "scouting")}


class Game:
    def __init__(self, client, log):
        self.c, self.log = client, log

    def get(self, url, **params):
        r = self.c.get(url, params=params)
        return r.json() if r.status_code == 200 else {"refused": r.json().get("detail")}

    def post(self, url, body=None, note=None):
        r = self.c.post(url, json=body or {})
        out = r.json()
        if r.status_code != 200:
            out = {"refused": out.get("detail")}
        if note:
            self.log.append({"step": note, "answer": {k: out[k] for k in ("message", "refused", "deal_id") if k in out} or "ok"})
        return out

    def advance(self, days):
        r = self.c.post("/api/time/advance", json={"days": days})
        if r.status_code != 200:
            raise RuntimeError(r.text)
        while True:
            job = self.c.get("/api/time/job").json()
            job = job.get("job", job) or {}
            if job.get("state") != "running":
                if job.get("state") == "failed" or job.get("error"):
                    raise RuntimeError(job.get("error"))
                return
            time.sleep(0.5)

    def work_talks(self):
        """Answer whatever the open talks ask for, as a director would."""
        for n in self.get("/api/director/negotiations"):
            if not n.get("needs"):
                continue
            x = self.get(f"/api/director/negotiation/{n['id']}")
            if x.get("needs") == "answer_counter":
                self.post(f"/api/director/negotiation/{n['id']}/counter", {"action": "accept"}, f"accept counter for {x.get('player', {})}")
            elif x.get("needs") == "terms":
                wage = int(x["hints"]["typical_wage"] * 1.3)
                self.post(f"/api/director/negotiation/{n['id']}/terms",
                          {"terms": {"wage": wage, "years": 3, "role": 3, "promises": ["playing time"]}}, f"offer contract, wage {wage}")
            elif x.get("needs") == "answer_offer":
                self.post(f"/api/director/negotiation/{n['id']}/answer", {"action": "accept"}, "accept an offer for our player")


def club_id(w, name):
    ct = w.tables["clubs"]
    for i in range(ct.n):
        if ct.str_cols["name"][i] == name and ct.cols["alive"][i] and ct.cols["team_type"][i] == 0:
            return int(ct.id[i])
    raise SystemExit(f"no club {name}")


def semi_pro(w):
    """A small club outside the top divisions with a thin budget."""
    ct = w.tables["clubs"]
    rows = [i for i in range(ct.n) if ct.cols["alive"][i] and ct.cols["team_type"][i] == 0 and not ct.cols["borrowed"][i] and ct.cols["comp_id"][i]]
    rows.sort(key=lambda i: (ct.cols["reputation"][i], ct.id[i]))
    return int(ct.id[rows[len(rows) // 10]])


def squad_facts(g):
    sc = g.get("/api/director/scouting")
    out = g.get("/api/director/plan/outlook")
    return {"scouts": len(sc.get("scouts", [])), "studied": sc.get("studied_total"), "network_countries": len(sc.get("network", [])),
            "outlook": [{k: s.get(k) for k in ("season", "players", "wages", "needs")} for s in out.get("seasons", [])][:2]}


def shortlist(g, max_value=None, max_age=25, min_age=18):
    """Young players the scouts have watched, best first by what the scouts believe."""
    rows = [r for r in g.get("/api/director/scouting").get("studied", []) if min_age <= r["age"] <= max_age and r.get("club")]
    if max_value:
        rows = [r for r in rows if r["value"] <= max_value]
    rows.sort(key=lambda r: -(r["range"][0] + r["range"][1]))
    return rows


def market_round(g, log, scout_days=60, spend_share=0.8):
    priced = os.environ.get("FU_SCENARIO_PRICED") == "1"          # tasks limited to what the club can pay
    limits = {}
    if priced:
        cid = D.user_club_id(g.c.app.state.session.world)
        w = g.c.app.state.session.world
        crow = w.tables["clubs"].row(cid)
        limits = {"value_max": int(max(float(w.tables["clubs"].cols["transfer_budget"][crow]) * 0.8, 200_000)),
                  "wage_max": int(max(dealing._wage_room(w, cid, crow), 0))}
    g.post("/api/director/scouting/automation", {"on": not priced}, "idle scouts look for cover by themselves")
    sc = g.get("/api/director/scouting")
    for scout in sc.get("scouts", [])[:3]:
        g.post("/api/director/scouting/assign", {"scout": scout["id"], "kind": "profile", "weeks": 8, "filters": {"age_min": 18, "age_max": 23, **limits}},
               f"scout {scout['name']}: young players")
    g.advance(scout_days)
    over = g.get("/api/director/workspace")
    budget = (over.get("club") or {}).get("transfer_budget") or (over.get("budgets") or {}).get("transfer")
    if budget is None:
        budget = (g.get("/api/director/owner").get("budgets") or {}).get("transfer", 0)
    found = shortlist(g, max_value=max(budget * spend_share, 200_000) if budget else 2_000_000)
    log.append({"step": "shortlist", "answer": {"studied": len(g.get("/api/director/scouting").get("studied", [])), "candidates": len(found),
                                                "budget": budget}})
    if len(found) >= 2:
        both = g.get("/api/director/compare", ids=f"{found[0]['id']},{found[1]['id']}")
        log.append({"step": "compare two reports", "answer": "refused" if "refused" in both else "ok"})
    done = None
    for cand in found[:8]:
        reg = g.get(f"/api/director/plan/registration/{cand['id']}")
        r = g.post("/api/director/offer", {"player_id": cand["id"], "terms": {"type": "transfer", "fee": int(cand["value"] * 1.25)}},
                   f"offer {int(cand['value'] * 1.25)} for {cand['name']} ({cand['age']}, {cand['club']})")
        if "deal_id" in r:
            log.append({"step": "registration view", "answer": {k: reg[k] for k in list(reg)[:6]}})
            done = cand
            break
    for _ in range(6):
        g.advance(5)
        g.work_talks()
    return done


def sell(g, log):
    outlook = g.get("/api/director/plan/outlook")
    players = outlook.get("players", [])
    if players and isinstance(players[0], list):
        players = players[0]
    older = sorted((p for p in players if p.get("age", 0) >= 27), key=lambda p: -p.get("wage", 0))[:4]
    for p in older:
        g.post("/api/director/list", {"player_id": p["id"]}, f"list {p.get('name')} for sale")
    for _ in range(8):
        g.advance(5)
        g.work_talks()


def main():
    world_dir, which, out = sys.argv[1], sys.argv[2], sys.argv[3]
    t0 = time.time()
    folder = Path(world_dir).resolve()
    app = create_app(saves_dir=folder.parent)
    log = []
    with TestClient(app) as client:
        r = client.post("/api/world/load", json={"name": folder.name})
        assert r.status_code == 200, r.text
        w = app.state.session.world
        g = Game(client, log)
        cid = semi_pro(w) if which == "E" else (club_id(w, CLUBS[which]) if CLUBS[which] else None)
        body = {"name": f"Scenario {which}", "age": 40, "nation": "ENG", "experience": "scout", "club_id": cid}
        g.post("/api/career/new", body, "start the career")
        g.post("/api/career/settings", {"stops": NO_STOPS})
        facts = {"club": CLUBS[which] or cid}
        if which in "ABCDE" and cid:
            facts["start"] = squad_facts(g)
            signed = market_round(g, log, scout_days=45 if which != "E" else 30)
            facts["signing_attempted"] = signed["name"] if signed else None
            if which == "A":
                sell(g, log)
                g.post("/api/director/plan/policy", {"policies": ["develop_youth"]}, "plan next season: develop youth")
            facts["end"] = squad_facts(g)
            facts["objectives"] = g.get("/api/director/goals").get("objectives")
            facts["academy"] = {k: v for k, v in g.get("/api/director/academy").items() if k in ("counts", "teams")}
        else:                                                   # F: no job
            g.advance(30)
            for round_ in range(6):
                jobs = g.get("/api/director/jobs")
                for offer in jobs.get("offers", []):
                    g.post("/api/director/jobs/accept", {"club_id": offer["club_id"]}, "accept a job offer")
                if g.get("/api/career").get("club"):
                    break
                for job in (jobs.get("openings") or [])[:4]:
                    g.post("/api/director/jobs/apply", {"club_id": job.get("club_id")}, f"apply to {job.get('club')}")
                g.advance(20)
            career = g.get("/api/career")
            facts["employed"] = career.get("club")
            if career.get("club"):
                facts["goals"] = g.get("/api/director/goals").get("objectives")
                g.advance(30)
                g.post("/api/director/resign", {}, "leave the club")
                g.advance(30)
                for job in (g.get("/api/director/jobs").get("openings") or [])[:5]:
                    g.post("/api/director/jobs/apply", {"club_id": job.get("club_id")}, f"apply to {job.get('club')}")
                g.advance(30)
        life = g.get("/api/director/life")
        facts["career_record"] = [{k: s.get(k) for k in ("club", "bought", "sold", "spent", "income")} for s in life.get("career", {}).get("spells", [])]
        facts["tasks"] = life.get("tasks")
        facts["news_rows"] = len(life.get("news", {}).get("rows", []))
        facts["negotiations_closed"] = [{k: n.get(k) for k in ("player", "status", "stage", "result", "reason")}
                                        for n in g.get("/api/director/negotiations", closed=True)][:12]
    facts["invariant_problems"] = len(check_invariants(app.state.session.world) or [])
    facts["minutes"] = round((time.time() - t0) / 60, 1)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"facts": facts, "log": log}, f, indent=1, ensure_ascii=False, default=str)
    print(json.dumps(facts, ensure_ascii=False, default=str)[:3000])
    for line in log:
        print(json.dumps(line, ensure_ascii=False, default=str)[:300])


if __name__ == "__main__":
    main()
