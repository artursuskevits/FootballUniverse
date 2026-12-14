"""FastAPI backend of the Football Browser. One live world per server process; all data comes from the simulation state."""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import business as B
from . import management as M
from .. import director as D
from . import workspace as WS
from . import world_views as WV
from . import search as SR
from . import ops as OPS
from .. import progress
from .. import living as LV
from .. import negotiation as NG
from .. import owner_goals as OG
from .. import planning as PL
from .. import scouting as SC
from .. import relations as RL
from .. import dealing as DL
from ..db.generator import SCALES
from .. import preplay
from ..calendar import format_day, parse_day
from ..db.modes import available_modes, create_world
from ..invariants import check_invariants
from ..persistence import SaveError, WorldLocked, list_snapshots, load_world, save_world
from ..sim import Simulation
from . import queries as Q
from .careers import academy_view
from .matchview import match_profile

_NAME_RE = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
MAX_ADVANCE_DAYS = 400


class NewWorld(BaseModel):
    mode: str = "synthetic"
    scale: str = "tiny"
    seed: int = 1
    name: str = ""
    start_date: str = ""          # YYYY-MM-DD, the world's first day (default 1 July 2026)


class NameBody(BaseModel):
    name: str


class AdvanceBody(BaseModel):
    days: int = 1
    mode: str = "days"            # days | date | match | window | event | season_end
    date: str = ""                # YYYY-MM-DD for mode "date"


class CareerBody(BaseModel):
    name: str
    age: int = 40
    nation: str = "ENG"
    experience: str = "none"
    club_id: int | None = None
    settings: dict = {}


class Session:
    def __init__(self, saves_dir: Path):
        self.saves = Path(saves_dir)
        self.world = None
        self.sim = None
        self.views = None
        self.name = ""
        self.lock = threading.RLock()
        self.job: dict | None = None
        self.last_error = ""
        self.ops = OPS.Operations()
        self.last_status: dict | None = None

    def need_world(self):
        if self.world is None:
            raise HTTPException(409, "No world loaded. Create or load one first.")
        return self.world

    def set_world(self, w, name: str):
        self.world, self.sim, self.views, self.name = w, Simulation(w), Q.Views(w), name


def create_app(saves_dir: str | Path | None = None, static_dir: str | Path | None = None) -> FastAPI:
    sess = Session(Path(saves_dir or os.environ.get("FU_SAVES", "saves")))
    app = FastAPI(title="Football Universe", version="0.2")
    app.state.session = sess

    def guarded(fn):
        try:
            with sess.lock:
                return fn()
        except Q.BadRequest as e:
            raise HTTPException(400, str(e))
        except KeyError as e:
            raise HTTPException(404, f"not found: {e.args[0]}")

    def w():
        return sess.need_world()

    # ---------------------------------------------------------------- world lifecycle
    def scales():
        return {k: {"clubs": v[0], "players_per_club": v[1], "approx_persons": v[0] * (v[1] + 1)} for k, v in SCALES.items()}

    def busy():
        if sess.ops.running():
            raise HTTPException(409, "another operation is running")
        if sess.job and sess.job["state"] == "running":
            raise HTTPException(409, "time is being advanced")

    @app.get("/api/status")
    def status():
        job = dict(sess.job) if sess.job else None
        base = {"loaded": False, "scales": scales(), "saves": _saves(sess), "job": job, "modes": available_modes()}
        if sess.ops.running():
            # never wait for the world lock while an operation holds it: answer from the last known state
            return {**(sess.last_status or base), "job": job, "op": sess.ops.view()}
        if sess.world is None:
            return {**base, "op": sess.ops.view()}
        full = {**base, "loaded": True, "name": sess.name, **guarded(lambda: Q.world_status(sess.world)),
                "career": guarded(lambda: D.summary(sess.world))}
        sess.last_status = full
        return {**full, "op": sess.ops.view()}

    # ---- long operations in the background (the browser uses these; the plain endpoints below stay synchronous)
    def start_op(kind, plan, info, fn, cancellable=False):
        busy()
        try:
            return sess.ops.start(kind, plan, info, fn, cancellable).view()
        except OPS.Busy:
            raise HTTPException(409, "another operation is running")

    @app.get("/api/ops")
    def op_status():
        return {"op": sess.ops.view()}

    @app.post("/api/ops/cancel")
    def op_cancel():
        return {"ok": sess.ops.cancel()}

    @app.post("/api/ops/dismiss")
    def op_dismiss():
        sess.ops.dismiss()
        return {"ok": True}

    def check_new(body: NewWorld):
        if body.mode not in available_modes():
            raise HTTPException(400, f"mode {body.mode!r} is not available; available: {available_modes()}")
        if body.scale not in SCALES:
            raise HTTPException(400, f"scale must be one of {sorted(SCALES)}")
        if body.name and not _NAME_RE.match(body.name):
            raise HTTPException(400, "name: letters, digits, _ and - only (max 40)")
        start_of(body)

    def start_of(body: NewWorld) -> int:
        if not body.start_date:
            return preplay.DEFAULT_START
        try:
            day = parse_day(body.start_date)
        except ValueError:
            day = 0
        if not preplay.FIRST_START <= day <= preplay.LAST_START:
            raise HTTPException(400, f"start date must be between {format_day(preplay.FIRST_START)} and {format_day(preplay.LAST_START)}")
        return day

    def league_floor(body: NewWorld) -> int:
        """A small invented world has fewer leagues of a playable size rather than 211 leagues of two to six clubs."""
        return 10 if body.mode == "synthetic" and body.scale == "small" else 0

    def default_name(body: NewWorld) -> str:
        base = {"real": f"real-world-{body.seed}", "hybrid": f"hybrid-{body.scale}-{body.seed}"}.get(body.mode, f"{body.scale}-{body.seed}")
        name, n = base, 1
        while (sess.saves / name).exists():                       # the default name never points at an existing save
            n += 1
            name = f"{base}-{n}"
        return name

    @app.post("/api/ops/create")
    def op_create(body: NewWorld):
        check_new(body)
        name = body.name or default_name(body)

        def work():
            world, _cat, _rep = create_world(body.mode, body.scale, body.seed, start_day=start_of(body), min_league=league_floor(body))
            progress.stage("prepare_world")
            with sess.lock:
                sess.set_world(world, name)
                sess.job = None
            return {"name": name, "clubs": int(world.tables["clubs"].n), "persons": int(world.tables["persons"].n)}

        info = {"mode": body.mode, "scale": None if body.mode == "real" else body.scale, "seed": body.seed, "name": name, "start_date": format_day(start_of(body))}
        return start_op("create", f"create:{body.mode}", info, work, cancellable=True)

    @app.post("/api/ops/load")
    def op_load(body: NameBody):
        if not _NAME_RE.match(body.name):
            raise HTTPException(400, "bad name")
        if not (sess.saves / body.name).is_dir():
            raise HTTPException(404, f"not found: {body.name}")

        def work():
            progress.stage("read_save")
            world, _snap = load_world(sess.saves / body.name)
            progress.stage("prepare_world")
            with sess.lock:
                sess.set_world(world, body.name)
                sess.job = None
            return {"name": body.name}

        return start_op("load", "load", {"name": body.name}, work, cancellable=True)

    @app.post("/api/ops/career")
    def op_career(body: CareerBody):
        world = w()
        club = ""
        if body.club_id:
            with sess.lock:
                ct = world.tables["clubs"]
                if not ct.has(body.club_id):
                    raise HTTPException(400, "no such club")
                club = str(ct.str_cols["name"][ct.row(body.club_id)])

        def work():
            with sess.lock:
                D.create(world, body.name, body.age, body.nation, body.experience, body.club_id, body.settings)
            return {"club_id": body.club_id or 0}

        return start_op("career", "career", {"director": body.name, "club": club}, work)

    @app.post("/api/world/new")
    def new_world(body: NewWorld):
        check_new(body)
        busy()
        t0 = time.perf_counter()
        with sess.lock:
            try:
                world, _cat, _rep = create_world(body.mode, body.scale, body.seed, start_day=start_of(body), min_league=league_floor(body))
            except (ValueError, FileNotFoundError) as e:
                raise HTTPException(400, str(e))
            sess.set_world(world, body.name or default_name(body))
        return {"ok": True, "seconds": round(time.perf_counter() - t0, 2), "name": sess.name}

    @app.post("/api/world/save")
    def save(body: NameBody):
        if not _NAME_RE.match(body.name):
            raise HTTPException(400, "name: letters, digits, _ and - only (max 40)")
        world = w()
        if sess.job and sess.job["state"] == "running":
            raise HTTPException(409, "wait until time advance finishes (saves happen at day boundaries)")
        busy()
        t0 = time.perf_counter()
        try:
            with sess.lock:
                snap = save_world(world, sess.saves / body.name)
                sess.name = body.name
        except WorldLocked as e:
            raise HTTPException(423, str(e))
        except SaveError as e:
            raise HTTPException(500, str(e))
        return {"ok": True, "snapshot": snap, "seconds": round(time.perf_counter() - t0, 2)}

    @app.post("/api/world/load")
    def load(body: NameBody):
        if not _NAME_RE.match(body.name):
            raise HTTPException(400, "bad name")
        busy()
        t0 = time.perf_counter()
        try:
            with sess.lock:
                world, snap = load_world(sess.saves / body.name)
                sess.set_world(world, body.name)
        except SaveError as e:
            raise HTTPException(422, str(e))
        return {"ok": True, "snapshot": snap, "seconds": round(time.perf_counter() - t0, 2), "hash": world.state_hash()}

    @app.get("/api/saves")
    def saves():
        return {"saves": _saves(sess)}

    # ---------------------------------------------------------------- time
    @app.post("/api/time/advance")
    def advance(body: AdvanceBody):
        world = w()
        if body.mode == "days" and not 1 <= body.days <= MAX_ADVANCE_DAYS:
            raise HTTPException(400, f"days must be 1..{MAX_ADVANCE_DAYS}")
        if sess.job and sess.job["state"] == "running":
            raise HTTPException(409, "already advancing")
        if sess.ops.running():
            raise HTTPException(409, "another operation is running")
        try:
            with sess.lock:
                if body.mode == "date":
                    from ..calendar import parse_day
                    arg = parse_day(body.date)
                else:
                    arg = body.days
                plan = D.TimePlan(world, body.mode, arg) if (body.mode != "days" or D.active(world)) else None
        except D.DirectorError as e:
            raise HTTPException(400, str(e))
        except ValueError:
            raise HTTPException(400, "bad date, use YYYY-MM-DD")
        total = plan.total() if plan else body.days
        target = plan.target if plan else world.calendar.today + body.days
        job = {"state": "running", "total": total, "done": 0, "started": time.time(), "from": Q.format_day(world.calendar.today),
               "target": Q.format_day(target) if target is not None else None,
               "date": Q.format_day(world.calendar.today), "matches": 0, "error": "", "reason": "", "cancel": False, "mode": body.mode}
        sess.job = job

        def run():
            try:
                m0 = int((world.tables["matches"].col("status") == 1).sum())
                i = 0
                while True:
                    with sess.lock:
                        sess.sim.step_day()
                    i += 1
                    job["done"] = min(i, total)
                    job["date"] = Q.format_day(world.calendar.today)
                    if plan:
                        if plan.target is not None:                   # modes that find their target while running
                            job["target"] = Q.format_day(plan.target)
                        if plan.done(world):
                            job["reason"] = plan.reason
                            break
                        if i >= plan.limit + 400:
                            job["reason"] = "Stopped after a long time without events"
                            break
                    elif i >= body.days:
                        break
                    if job["cancel"]:
                        job["reason"] = "Stopped by you"
                        break
                    time.sleep(0.002)          # RLock is not fair: let readers (UI polls) in between days
                with sess.lock:
                    job["matches"] = int((world.tables["matches"].col("status") == 1).sum()) - m0
                    job["total"] = i
                    if D.active(world) and D.career(world)["settings"].get("autosave") and i >= 14 and sess.name:
                        try:
                            save_world(world, sess.saves / (re.sub(r"[^A-Za-z0-9_\-]", "", sess.name)[:34] + "-auto"))
                        except Exception as e:           # an autosave must never lose the run
                            job["reason"] = (job["reason"] + " ").strip() + f"(autosave failed: {e})"
                job["state"] = "done"
            except BaseException as e:      # surfaced to the UI; the world is poisoned and must be reloaded
                job["state"] = "failed"
                job["error"] = f"{type(e).__name__}: {e}"
            job["elapsed"] = round(time.time() - job["started"], 2)

        threading.Thread(target=run, daemon=True).start()
        return job

    @app.post("/api/time/cancel")
    def cancel():
        if sess.job and sess.job["state"] == "running":
            sess.job["cancel"] = True
        return {"ok": True}

    # ---------------------------------------------------------------- the director's career
    def user(fn):
        try:
            with sess.lock:
                return fn()
        except D.DirectorError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/career")
    def career_get():
        return guarded(lambda: D.summary(w()))

    @app.post("/api/career/new")
    def career_new(body: CareerBody):
        busy()
        return user(lambda: D.create(w(), body.name, body.age, body.nation, body.experience, body.club_id, body.settings))

    @app.get("/api/career/options")
    def career_options():
        world = w()
        at = world.tables["assocs"]
        return {"experience": [{"key": k, "label": v[3], "reputation": D.reputation_label(v[0])} for k, v in D.EXPERIENCE.items()],
                "nations": sorted([{"code": str(at.str_cols["code"][r]), "name": str(at.str_cols["name"][r])} for r in range(at.n)],
                                  key=lambda x: x["name"]),
                "stops": list(D.DEFAULT_STOPS), "date": Q.format_day(world.calendar.today)}

    @app.post("/api/career/settings")
    def career_settings(body: dict):
        return user(lambda: D.settings_update(w(), body.get("stops"), body.get("autosave")))

    # ---- transfers and contracts of the user's club
    @app.get("/api/director/search")
    def dir_search(positions: str = "", nation: int = 0, club: int = 0, assoc: int = 0, comp: int = 0, status: str = "", q: str = "",
                   age_min: str = "", age_max: str = "", rating_min: str = "", rating_max: str = "", value_min: str = "", value_max: str = "",
                   wage_min: str = "", wage_max: str = "", months_min: str = "", months_max: str = "", sort: str = "rating", order: str = "desc",
                   page: int = 1, size: int = 40):
        f = dict(positions=[p for p in positions.split(",") if p], nation=nation, club=club, assoc=assoc, comp=comp, status=status, q=q, age_min=age_min,
                 age_max=age_max, rating_min=rating_min, rating_max=rating_max, value_min=value_min, value_max=value_max, wage_min=wage_min, wage_max=wage_max,
                 months_min=months_min, months_max=months_max, sort=sort, order=order)
        return user(lambda: SR.search(w(), f, page, min(size, 100)))

    @app.get("/api/director/scouting")
    def dir_scouting():
        return user(lambda: SC.overview(w()))

    @app.get("/api/director/scouting/studied")
    def dir_studied(q: str = "", pos: str = "", status: str = "", stale: str = "", sort: str = "last", order: str = "desc", page: int = 1,
                    size: int = 40):
        return user(lambda: SC.studied(w(), q, pos, status, stale, sort, order != "asc", page, size))

    @app.post("/api/director/scouting/assign")
    def dir_assign(body: dict):
        given = body.get("filters") or {}
        filters = {k: given[k] for k in SC.FILTERS if given.get(k) not in (None, "")}
        # three of the filters are also plain arguments of an assignment: one value each, the filter form wins
        pos = str(filters.pop("pos", body.get("pos", "")))
        age_max = int(filters.pop("age_max", body.get("age_max", 0)))
        rating_min = int(filters.pop("rating_min", body.get("rating_min", 0)))
        return user(lambda: SC.assign(w(), str(body.get("kind", "")), int(body.get("scout", 0)), int(body.get("target", 0)), pos,
                                      age_max, rating_min, int(body.get("weeks", 6)), **filters))

    @app.post("/api/director/scouting/automation")
    def dir_scout_auto(body: dict):
        return user(lambda: SC.set_automation(w(), bool(body.get("on"))))

    @app.post("/api/director/scouting/cancel")
    def dir_assign_cancel(body: dict):
        return user(lambda: SC.cancel(w(), int(body["id"])))

    @app.get("/api/director/staff")
    def dir_staff():
        return user(lambda: RL.staff_view(w()))

    @app.get("/api/director/staff/candidates")
    def dir_staff_cands(role: int):
        return user(lambda: RL.candidates(w(), role))

    @app.post("/api/director/staff/hire")
    def dir_hire(body: dict):
        return user(lambda: RL.hire(w(), int(body["person_id"]), int(body["role"])))

    @app.post("/api/director/staff/fire")
    def dir_fire(body: dict):
        return user(lambda: RL.fire(w(), int(body["person_id"])))

    @app.get("/api/director/coach")
    def dir_coach():
        return user(lambda: RL.coach_view(w()))

    @app.post("/api/director/coach/advise")
    def dir_advise(body: dict):
        return user(lambda: RL.advise(w(), str(body.get("kind", "")), int(body["player_id"])))

    @app.get("/api/director/owner")
    def dir_owner():
        return user(lambda: RL.owner_view(w()))

    @app.post("/api/director/owner/request")
    def dir_owner_req(body: dict):
        return user(lambda: RL.request(w(), str(body.get("kind", "")), int(body.get("amount", 0)), str(body.get("reason", ""))))

    @app.get("/api/director/contract")
    def dir_contract():
        return user(lambda: RL.contract_view(w()))

    @app.post("/api/director/contract/renew")
    def dir_contract_renew(body: dict):
        return user(lambda: RL.renew_contract(w(), int(body.get("years", 2)), int(body.get("wage", 0))))

    @app.post("/api/director/resign")
    def dir_resign():
        return user(lambda: RL.resign(w()))

    @app.get("/api/director/jobs")
    def dir_jobs(q: str = ""):
        return user(lambda: RL.jobs_view(w(), q))

    @app.post("/api/director/jobs/apply")
    def dir_apply(body: dict):
        return user(lambda: RL.apply(w(), int(body["club_id"])))

    @app.post("/api/director/jobs/accept")
    def dir_accept(body: dict):
        return user(lambda: RL.accept_offer(w(), int(body["club_id"])))

    @app.post("/api/director/jobs/decline")
    def dir_decline(body: dict):
        return user(lambda: RL.decline_offer(w(), int(body["club_id"])))

    @app.get("/api/director/compare")
    def dir_compare(ids: str):
        return user(lambda: SR.compare(w(), [int(x) for x in ids.split(",") if x.strip().isdigit()]))

    @app.get("/api/director/watchlist")
    def dir_watchlist():
        return user(lambda: SR.watchlist(w()))

    @app.get("/api/director/searches")
    def dir_searches():
        return user(lambda: D.career(w())["searches"])

    @app.post("/api/director/searches")
    def dir_searches_save(body: dict):
        return user(lambda: D.save_search(w(), str(body.get("name", "")), body.get("filters", {}), bool(body.get("delete"))))

    @app.post("/api/director/watch")
    def dir_watch(body: dict):
        return user(lambda: D.watch(w(), int(body["person_id"]), bool(body.get("on", True))))

    @app.get("/api/director/availability/{pid}")
    def dir_avail(pid: int):
        return user(lambda: DL.availability(w(), pid))

    @app.post("/api/director/offer")
    def dir_offer(body: dict):
        return user(lambda: DL.make_offer(w(), int(body["player_id"]), body.get("terms", {})))

    @app.post("/api/director/free-terms")
    def dir_free(body: dict):
        return user(lambda: DL.free_terms(w(), int(body["player_id"]), body.get("terms", {})))

    @app.get("/api/director/negotiations")
    def dir_negs(closed: bool = False):
        return user(lambda: DL.negotiations(w(), closed))

    @app.get("/api/director/negotiation/{did}")
    def dir_neg(did: int):
        return user(lambda: DL.negotiation(w(), did))

    @app.post("/api/director/negotiation/{did}/counter")
    def dir_counter(did: int, body: dict):
        return user(lambda: DL.respond_counter(w(), did, str(body.get("action", "")), body.get("fee")))

    @app.post("/api/director/negotiation/{did}/terms")
    def dir_terms(did: int, body: dict):
        return user(lambda: DL.player_terms(w(), did, body.get("terms", {})))

    @app.post("/api/director/negotiation/{did}/withdraw")
    def dir_withdraw(did: int):
        return user(lambda: DL.withdraw(w(), did))

    @app.post("/api/director/negotiation/{did}/answer")
    def dir_answer(did: int, body: dict):
        return user(lambda: DL.respond_offer(w(), did, str(body.get("action", "")), body.get("price")))

    @app.post("/api/director/list")
    def dir_list(body: dict):
        return user(lambda: DL.list_player(w(), int(body["player_id"]), int(body.get("price", 0)), bool(body.get("loan")), bool(body.get("off"))))

    @app.post("/api/director/shop")
    def dir_shop(body: dict):
        return user(lambda: DL.shop_player(w(), int(body["player_id"]), int(body["club_id"]), int(body.get("price", 0))))

    @app.post("/api/director/renew")
    def dir_renew(body: dict):
        return user(lambda: DL.renew(w(), int(body["player_id"]), body.get("terms", {})))

    @app.post("/api/director/release")
    def dir_release(body: dict):
        return user(lambda: DL.release(w(), int(body["player_id"])))

    @app.get("/api/director/workspace")
    def ws_home():
        return user(lambda: WS.workspace(w()))

    @app.get("/api/director/academy")
    def dir_academy():
        return user(lambda: {**LV.academy_overview(w()), "history": LV.academy_history(w())})

    @app.post("/api/director/academy/plan")
    def dir_academy_plan(body: dict):
        return user(lambda: LV.set_development_plan(w(), int(body["player_id"]), str(body.get("role", "")), int(body.get("minutes", 0)),
                                                    int(body.get("months", 6))))

    @app.get("/api/director/life")
    def dir_life():
        def build():
            found = LV.personal_news(w())
            for row in found["rows"]:
                row["text"] = B.news_text(w(), row.pop("row"))
            return {"news": found, "tasks": LV.tasks(w()) if D.user_club_id(w()) else [], "career": LV.career_record(w())}
        return user(build)

    @app.post("/api/director/news-level")
    def dir_news_level(body: dict):
        return user(lambda: LV.set_news_level(w(), str(body.get("level", ""))))

    @app.get("/api/director/goals")
    def owner_goals():
        return user(lambda: {"objectives": OG.objectives(w()), "topics": list(OG.TOPICS),
                             "talks": D.career(w()).get("talks", [])[::-1], "reviews": D.career(w()).get("reviews", [])[::-1]})

    @app.post("/api/director/goals/discuss")
    def owner_discuss(body: dict):
        return user(lambda: OG.discuss(w(), str(body.get("topic", ""))))

    @app.get("/api/director/promises")
    def promises():
        return user(lambda: {"rows": NG.view(w(), D.user_club_id(w())), "kinds": list(NG.PROMISES)})

    @app.get("/api/director/plan/outlook")
    def plan_outlook():
        return user(lambda: PL.outlook(w()))

    @app.post("/api/director/plan/policy")
    def plan_policy(body: dict):
        return user(lambda: PL.set_policy(w(), dict(body.get("policy") or {})))

    @app.get("/api/director/plan/registration/{pid}")
    def plan_registration(pid: int):
        return user(lambda: PL.registration_view(w(), pid))

    @app.get("/api/director/squad")
    def ws_squad():
        return user(lambda: WS.squad_plan(w()))

    @app.post("/api/director/plan")
    def ws_plan(body: dict):
        return user(lambda: WS.set_plan(w(), int(body["player_id"]), str(body.get("status", ""))))

    @app.post("/api/director/note")
    def ws_note(body: dict):
        return user(lambda: WS.set_note(w(), int(body["person_id"]), str(body.get("text", ""))))

    @app.post("/api/director/move-team")
    def ws_move(body: dict):
        return user(lambda: WS.move_team(w(), int(body["player_id"]), str(body.get("team", ""))))

    @app.get("/api/inbox")
    def inbox_get(kind: str = "", state: str = "inbox", q: str = "", limit: int = 200):
        return guarded(lambda: D.inbox(w(), kind, state, q, min(limit, 500)))

    @app.post("/api/inbox/mark")
    def inbox_mark(body: dict):
        return user(lambda: {"changed": D.mark(w(), body.get("ids", []), body.get("read"), body.get("archived"))})

    @app.get("/api/time/job")
    def get_job():
        if sess.job:
            sess.job["elapsed"] = sess.job.get("elapsed", round(time.time() - sess.job["started"], 2))
        return sess.job or {"state": "idle"}

    @app.get("/api/health")
    def health():
        world = w()
        return {"violations": guarded(lambda: check_invariants(world)), "state_hash": world.state_hash()}

    # ---------------------------------------------------------------- browser
    @app.get("/api/overview")
    def overview():
        return guarded(lambda: Q.overview(w()))

    @app.get("/api/confederations")
    def confederations():
        return guarded(lambda: Q.confederations(w()))

    @app.get("/api/associations")
    def associations(confed: int = 0, q: str = "", sort: str = "name", order: str = "asc", page: int = 1, size: int = 50):
        return guarded(lambda: Q.associations(w(), confed, q, sort, order, page, size))

    @app.get("/api/associations/{aid}")
    def association(aid: int):
        return guarded(lambda: Q.association_profile(w(), aid))

    @app.get("/api/coverage")
    def coverage_matrix():
        from ..db import coverage
        return guarded(lambda: coverage.matrix(w()))

    @app.get("/api/associations/{aid}/pyramid")
    def association_pyramid(aid: int):
        return guarded(lambda: Q.pyramid_view(w(), aid))

    @app.get("/api/competitions/{cid}/knockout")
    def comp_knockout(cid: int, season: int | None = None, stage: int | None = None):
        return guarded(lambda: Q.stage_bracket(w(), cid, season, stage))

    @app.get("/api/competitions/{cid}")
    def competition(cid: int):
        def build():
            out = Q.competition_profile(w(), cid)
            out["preseason"] = Q.preseason_counts(w(), cid)
            return out
        return guarded(build)

    @app.get("/api/competitions/{cid}/standings")
    def comp_standings(cid: int, season: int | None = None, stage: int | None = None):
        return guarded(lambda: Q.standings(w(), cid, season, stage))

    @app.get("/api/national-teams")
    def national_teams(confed_id: int = 0, q: str = "", page: int = 1, size: int = 50):
        return guarded(lambda: Q.national_teams(w(), confed_id, q, page, size))

    @app.get("/api/national-teams/{tid}")
    def national_team(tid: int):
        return guarded(lambda: Q.national_team_profile(w(), tid))

    @app.get("/api/competitions/{cid}/groups")
    def comp_groups(cid: int, season: int | None = None):
        return guarded(lambda: Q.group_tables(w(), cid, season))

    @app.get("/api/competitions/{cid}/bracket")
    def comp_bracket(cid: int, season: int | None = None):
        return guarded(lambda: Q.bracket(w(), cid, season))

    @app.get("/api/competitions/{cid}/matches")
    def comp_matches(cid: int, season: int | None = None, round: int = 0, club: int = 0, page: int = 1, size: int = 50):
        return guarded(lambda: Q.matches(w(), cid, season, round, club, page, size))

    @app.get("/api/competitions/{cid}/scorers")
    def comp_scorers(cid: int, season: int | None = None):
        return guarded(lambda: Q.scorers(w(), cid, season))

    # ---------------------------------------------------------------- international football (E7)
    from . import intl_views as IV

    @app.get("/api/international")
    def international_hub():
        return guarded(lambda: IV.hub(w()))

    @app.get("/api/international/club/{confed}/{code}")
    def international_club_comp(confed: str, code: str, season: int | None = None):
        return guarded(lambda: IV.club_competition(w(), confed, code, season))

    @app.get("/api/international/coefficients/{confed}")
    def international_coefficients(confed: str, season: int | None = None):
        return guarded(lambda: IV.coefficients_view(w(), confed, season))

    @app.get("/api/international/nt/{comp}")
    def international_nt_comp(comp: int, season: int | None = None):
        return guarded(lambda: IV.nt_competition(w(), comp, season))

    @app.get("/api/international/nations-league/{key}")
    def international_nations_league(key: str, season: int | None = None):
        return guarded(lambda: IV.nations_league(w(), key, season))

    @app.get("/api/international/rankings")
    def international_rankings(confed: str = "", page: int = 1, size: int = 50):
        return guarded(lambda: IV.rankings(w(), confed, page, size))

    @app.get("/api/clubs/{cid}/international")
    def club_international(cid: int):
        return guarded(lambda: {"rows": IV.club_international(w(), cid)})

    @app.get("/api/national-teams/{tid}/international")
    def team_international(tid: int):
        return guarded(lambda: IV.team_international(w(), tid))

    @app.get("/api/clubs")
    def clubs(assoc: int = 0, comp: int = 0, q: str = "", sort: str = "name", order: str = "asc", page: int = 1, size: int = 50,
              first: int = 0):
        return guarded(lambda: Q.clubs(w(), assoc, comp, q, sort, order, page, size, bool(first)))

    @app.get("/api/clubs/{cid}")
    def club(cid: int):
        return guarded(lambda: Q.club_profile(w(), cid, sess.views))

    @app.get("/api/clubs/{cid}/academy")
    def club_academy(cid: int):
        return guarded(lambda: academy_view(w(), cid))

    @app.get("/api/clubs/{cid}/squad")
    def club_squad(cid: int):
        return guarded(lambda: {"rows": Q.squad(w(), cid, sess.views)})

    @app.get("/api/players")
    def players(q: str = "", nation: int = 0, confed: int = 0, club: int = 0, comp: int = 0, position: str = "",
                age_min: int = 0, age_max: int = 0, perceived_min: int = 0, status: str = "active",
                sort: str = "name", order: str = "asc", page: int = 1, size: int = 50):
        return guarded(lambda: Q.players(w(), sess.views, q, nation, confed, club, comp, position, age_min, age_max,
                                         perceived_min, status, sort, order, page, size))

    @app.get("/api/staff")
    def staff(q: str = "", club: int = 0, role: str = "", page: int = 1, size: int = 50):
        return guarded(lambda: Q.staff(w(), q, club, role, page, size))

    @app.get("/api/matches/{mid}")
    def match(mid: int):
        def build():
            out = match_profile(w(), mid)
            out["preseason"] = Q.preseason_source(w(), mid)
            return out
        return guarded(build)

    @app.get("/api/persons/{pid}")
    def person(pid: int):
        return guarded(lambda: Q.person_profile(w(), pid))

    @app.get("/api/clubs/{cid}/finance")
    def club_finance(cid: int):
        return guarded(lambda: B.club_finance(w(), cid))

    @app.get("/api/clubs/{cid}/contracts")
    def club_contracts(cid: int):
        return guarded(lambda: B.club_contracts(w(), cid))

    @app.get("/api/clubs/{cid}/transfers")
    def club_transfers(cid: int):
        return guarded(lambda: B.club_transfers(w(), cid))

    @app.get("/api/persons/{pid}/business")
    def person_business(pid: int):
        return guarded(lambda: B.person_business(w(), pid))

    @app.get("/api/transfers")
    def transfers(page: int = 1, size: int = 25, assoc: int = 0, kind: str = "", sort: str = "date"):
        return guarded(lambda: B.transfers(w(), page, size, assoc, kind, sort))

    @app.get("/api/free-agents")
    def free_agents(page: int = 1, size: int = 25, position: str = ""):
        return guarded(lambda: B.free_agents(w(), page, size, position))

    @app.get("/api/expiring-contracts")
    def expiring_contracts(page: int = 1, size: int = 25, months: int = 6):
        return guarded(lambda: B.expiring(w(), page, size, months))

    @app.get("/api/economy")
    def economy():
        return guarded(lambda: B.countries(w()))

    @app.get("/api/economy/{aid}")
    def economy_country(aid: int):
        return guarded(lambda: B.country(w(), aid))

    @app.get("/api/world/dashboard")
    def world_dashboard(metric: str = "league_rep", span: int = 10):
        return guarded(lambda: WV.dashboard(w(), metric, span))

    @app.get("/api/world/club/{cid}")
    def world_club(cid: int):
        return guarded(lambda: WV.club_history(w(), cid))

    @app.get("/api/world/country/{aid}")
    def world_country(aid: int):
        return guarded(lambda: WV.country_history(w(), aid))

    @app.get("/api/youth")
    def youth_competitions():
        return guarded(lambda: B.youth_competitions(w()))

    @app.get("/api/news")
    def news(page: int = 1, size: int = 30, category: str = "", club: int = 0):
        return guarded(lambda: B.news_feed(w(), page, size, category, club))

    @app.get("/api/clubs/{cid}/management")
    def club_management(cid: int):
        return guarded(lambda: M.club_management(w(), cid))

    @app.get("/api/clubs/{cid}/squad-list")
    def club_squad_list(cid: int):
        return guarded(lambda: M.squad_list(w(), cid))

    @app.get("/api/persons/{pid}/career")
    def person_career(pid: int):
        return guarded(lambda: M.career(w(), pid))

    @app.get("/api/staff-market")
    def staff_market(role: str = "", page: int = 1, size: int = 30):
        return guarded(lambda: M.market(w(), role, page, size))

    @app.get("/api/associations/{aid}/registration")
    def registration_rules(aid: int):
        return guarded(lambda: M.rules(w(), aid))

    @app.get("/api/search")
    def search(q: str = Query("", max_length=80)):
        return guarded(lambda: Q.search(w(), sess.views, q))

    # ---------------------------------------------------------------- REAL history (separate from the simulation's own history)
    from ..db.history import History
    hist = History()

    @app.get("/api/history/summary")
    def history_summary():
        return hist.summary()

    @app.get("/api/history/international")
    def history_international(team: str = "", tournament: str = "", year_from: int = 0, year_to: int = 9999, limit: int = 50, offset: int = 0):
        return hist.intl_matches(team, tournament, year_from, year_to, limit, offset)

    @app.get("/api/history/international/team")
    def history_team(team: str = Query(..., max_length=80)):
        return hist.intl_team(team)

    @app.get("/api/history/tournaments")
    def history_tournaments():
        return hist.tournaments()

    @app.get("/api/history/clubs")
    def history_clubs(country: str = "", season: str = "", competition: str = "", team: str = "", limit: int = 50, offset: int = 0):
        return hist.club_matches(country, season, competition, team, limit, offset)

    # ---------------------------------------------------------------- frontend
    sd = Path(static_dir) if static_dir else Path(__file__).resolve().parents[3] / "web" / "dist"
    if sd.is_dir():
        app.mount("/assets", StaticFiles(directory=sd / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            f = sd / path
            if path and f.is_file() and sd in f.resolve().parents:
                return FileResponse(f)
            # the page names the current scripts: a browser must ask again, or it keeps showing the version before an update
            return FileResponse(sd / "index.html", headers={"Cache-Control": "no-cache"})
    return app


def _saves(sess: Session) -> list:
    out = []
    if sess.saves.is_dir():
        for d in sorted(sess.saves.iterdir()):
            if d.is_dir() and list_snapshots(d):
                out.append({"name": d.name, "snapshots": len(list_snapshots(d)), "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(d.stat().st_mtime))})
    return out


app = create_app()


def main(argv=None) -> int:
    import argparse
    import uvicorn
    ap = argparse.ArgumentParser(prog="fu-serve", description="Football Universe: API + Football Browser")
    ap.add_argument("--saves", default=os.environ.get("FU_SAVES", "saves"))     # the variable is honoured too
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args(argv)
    uvicorn.run(create_app(a.saves), host=a.host, port=a.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
