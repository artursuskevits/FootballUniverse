"""Practical scenarios A-D of the Football Director v1 (headless, same code the API calls). Usage: director_scenarios.py [scale] [seed] [out.json]
A small club, B mid-table club, C big club, D unemployed director. Each plays one year with a simple player-like policy:
look at the inbox, answer what waits, shop for a player, scout, ask the owner once. Prints measurements; never edits the world by hand."""
import json
import sys
import time

import numpy as np

from footballuniverse import dealing as DL, director as D, relations as RL, scouting as SC
from footballuniverse.api import search as SR
from footballuniverse.db.modes import create_world
from footballuniverse.sim import Simulation
from footballuniverse.state import ACTIVE, ROLE_PLAYER
from footballuniverse.invariants import check_invariants


def pick_club(w, which):
    ct = w.tables["clubs"]
    rows = np.nonzero((ct.col("alive") == 1) & (ct.col("team_type") == 0) & (ct.col("borrowed") == 0))[0]
    order = rows[np.argsort(ct.cols["reputation"][rows], kind="stable")]
    return int(ct.id[{"small": order[len(order) // 20], "mid": order[len(order) // 2], "big": order[-3]}[which]])


def play(w, sim, days, log):
    pt = w.tables["persons"]
    end = w.calendar.today + days
    while w.calendar.today < end:
        sim.step_day()
        for n in DL.negotiations(w, False):
            if not n["needs"]:
                continue
            need = DL.negotiation(w, n["id"])["needs"]
            if need == "answer_counter":
                try:
                    DL.respond_counter(w, n["id"], "accept"); log["counters_accepted"] += 1
                except D.DirectorError:
                    DL.respond_counter(w, n["id"], "reject")
            elif need == "terms":
                x = DL.negotiation(w, n["id"])
                wage = int(max(x["player_terms"].get("wanted_wage") or 0, x["hints"]["typical_wage"] * 1.2))
                try:
                    DL.player_terms(w, n["id"], {"wage": wage, "years": 3, "role": 3}); log["terms_sent"] += 1
                except D.DirectorError as e:
                    log["errors"].append(str(e))
                    if "wage budget" in str(e):                      # what a director does: ask the owner for room, else walk away
                        try:
                            ct = w.tables["clubs"]
                            RL.request(w, "wage_budget", int(ct.cols["wage_budget"][ct.row(D.user_club_id(w))] * 0.3), "a signing needs room"); log["wage_requests"] = log.get("wage_requests", 0) + 1
                            DL.player_terms(w, n["id"], {"wage": wage, "years": 3, "role": 3}); log["terms_sent"] += 1
                        except D.DirectorError:
                            DL.withdraw(w, n["id"]); log["walked_away"] = log.get("walked_away", 0) + 1
            elif need == "answer_offer":
                DL.respond_offer(w, n["id"], "reject"); log["offers_rejected"] += 1


def scenario(which, scale, seed):
    t0 = time.time()
    w = create_world("synthetic", scale, seed=seed)[0]
    sim = Simulation(w)
    log = {"scenario": which, "counters_accepted": 0, "terms_sent": 0, "offers_rejected": 0, "errors": []}
    if which == "unemployed":
        D.create(w, "Free Director", 45, "ENG", "scout", None)
        start = w.calendar.today
        sim.run_days(10)
        ops = RL.jobs_view(w)["openings"]
        log["openings"] = len(ops)
        for o in sorted(ops, key=lambda o: {"good": 0, "possible": 1, "unlikely": 2}[o["chance"]])[:5]:
            try:
                RL.apply(w, o["club_id"])
            except D.DirectorError:
                pass                                              # an approach from this club is already waiting
        for _ in range(120):
            offers = RL.jobs_view(w)["offers"]
            if not offers:
                play(w, sim, 7, log)
            offers = RL.jobs_view(w)["offers"]
            if offers:
                RL.accept_offer(w, offers[0]["club_id"]); log["hired_after_days"] = int(w.calendar.today - start); break
        log["employed"] = bool(D.summary(w)["club"])
    else:
        cid = pick_club(w, which)
        D.create(w, "Scenario Director", 44, "ENG", "scout", cid)
        sim.run_days(14)
        # scout the league, search, buy one player the policy can afford, sell nobody
        me = D.user_person_id(w)
        SC.assign(w, "profile", me, pos="MID", age_max=24, weeks=4)
        r = SR.search(w, {"status": "free", "sort": "rating"}, size=5)
        log["free_agents_seen"] = r["total"]
        for x in r["rows"][:1]:
            try:
                log["free_deal"] = bool(DL.free_terms(w, x["id"], {})["deal_id"])
            except D.DirectorError as e:
                log["errors"].append(str(e))
        pt = w.tables["persons"]
        ct = w.tables["clubs"]
        for _ in range(240):                                       # wait for a window like a player would
            if D.window_state(w, cid):
                break
            sim.step_day()
        sent = False
        room = DL._wage_room(w, cid, ct.row(cid))
        budget = float(ct.cols["transfer_budget"][ct.row(cid)])
        found = SR.search(w, {"employed_only": True, "wage_max": room / 1.4, "value_max": budget * 0.7, "sort": "rating", "order": "desc", "status": "employed"}, size=40)
        log["affordable_targets"] = found["total"]
        for x in found["rows"]:
            a = DL.availability(w, x["id"])
            if a["status"] == "open to offers" and a["fee"] < budget * 0.8 and a["wage_hint"] * 1.3 < a["wage_room"]:
                try:
                    DL.make_offer(w, x["id"], {"kind": "transfer", "fee": int(a["fee"] * 1.05)}); sent = True; break
                except D.DirectorError as e:
                    log["errors"].append(str(e))
        log["offer_sent"] = sent
        try:
            RL.request(w, "transfer_budget", int(ct.cols["transfer_budget"][ct.row(cid)] * 0.2)); log["owner_asked"] = True
        except D.DirectorError as e:
            log["errors"].append(str(e))
        play(w, sim, 365, log)
        deals = w.tables["deals"]
        mine = np.nonzero(deals.col("user") != 0)[0] if deals.n else []
        msgs = D.inbox(w, limit=500)["messages"]
        log["joined"] = sum("has joined" in m["title"] for m in msgs)
        log["negotiation_messages"] = sum(m["kind"] == "negotiation" for m in msgs)
        import collections
        log["top_titles"] = [m["title"] for m in msgs if m["kind"] == "negotiation"][:6]
        log["incoming_offers"] = sum(m["kind"] == "transfer_offer" for m in msgs)
        log["employed_at_end"] = bool(D.summary(w)["club"])
        log["inbox_total"] = D.inbox(w, limit=1)["total"] if "total" in D.inbox(w, limit=1) else None
        log["studied"] = len(SC.overview(w)["studied"])
    log["invariants"] = check_invariants(w)
    log["seconds"] = round(time.time() - t0, 1)
    return log


if __name__ == "__main__":
    scale = sys.argv[1] if len(sys.argv) > 1 else "tiny"
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    out = [scenario(k, scale, seed) for k in ("small", "mid", "big", "unemployed")]
    print(json.dumps(out, indent=1, default=str))
    if len(sys.argv) > 3:
        open(sys.argv[3], "w", encoding="utf-8").write(json.dumps(out, indent=1, default=str))
