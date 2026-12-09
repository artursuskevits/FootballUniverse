"""Phase 1A foundation dynamics: enough living processes to exercise the infrastructure.

These are deliberately simple placeholders for Phase 1D+ mechanics (see docs/ROADMAP.md). They exist so that
save/restore, determinism, history and invariants are tested against a world that actually changes.
Systems run in a fixed order each day and may only use the RNG streams named here.
"""
from __future__ import annotations

import numpy as np

from .calendar import age_years, day_to_date
from .commands import Command, CommandError
from .ids import Kind
from .state import (ACTIVE, RETIRED, ROLE_FORMER_PLAYER, ROLE_PLAYER, ROLE_STAFF, STAFF_DIRECTOR,
                    STAFF_MANAGER, STAFF_SCOUT, World)


def _is_season_rollover(day: int) -> bool:
    d = day_to_date(day)
    return d.month == 7 and d.day == 1


def cmd_create_club(world: World, cmd: Command):
    p = cmd.payload
    name = str(p.get("name", "")).strip()
    if not name:
        raise CommandError("club name required")
    cid = int(world.ids.allocate_many(Kind.CLUB, 1)[0])
    world.tables["clubs"].append(np.array([cid], dtype=np.int64), assoc_id=int(p.get("assoc_id", 0)),
                                 balance=int(p.get("balance", 0)), reputation=int(p.get("reputation", 50)),
                                 founded_day=world.calendar.today, alive=1, name=[name])
    world.log_event("ClubCreated", {"club_id": cid, "name": name, "issuer": cmd.issuer})
    return cid


def cmd_create_person(world: World, cmd: Command):
    p = cmd.payload
    club_id = int(p.get("club_id", 0))
    if club_id and not world.tables["clubs"].has(club_id):
        raise CommandError(f"unknown club {club_id}")
    pid = int(world.ids.allocate_many(Kind.PERSON, 1)[0])
    world.tables["persons"].append(
        np.array([pid], dtype=np.int64), birth_day=int(p["birth_day"]), ability=int(p.get("ability", 100)),
        potential=int(p.get("potential", 120)), club_id=club_id, status=ACTIVE, created_day=world.calendar.today,
        retired_day=0, nation_assoc=int(p.get("nation_assoc", 0)), role=int(p.get("role", 0)),
        position=int(p.get("position", 4)), name=[str(p.get("name", "Unnamed"))])
    world.log_event("PersonCreated", {"person_id": pid, "club_id": club_id, "issuer": cmd.issuer})
    return pid


def cmd_retire_person(world: World, cmd: Command):
    pid = int(cmd.payload["person_id"])
    t = world.tables["persons"]
    if not t.has(pid):
        raise CommandError(f"unknown person {pid}")
    r = t.row(pid)
    if t.cols["status"][r] == RETIRED:
        raise CommandError(f"person {pid} already retired")
    t.cols["status"][r] = RETIRED
    if t.cols["role"][r] == ROLE_PLAYER:
        t.cols["role"][r] = ROLE_FORMER_PLAYER
    t.cols["club_id"][r] = 0
    t.cols["retired_day"][r] = world.calendar.today
    world.log_event("PersonRetired", {"person_id": pid, "reason": "command", "issuer": cmd.issuer})
    return pid


def cmd_appoint_staff(world: World, cmd: Command):
    """A former player (or any inactive person) takes a staff post; identity and history are preserved."""
    p = cmd.payload
    pid, role, club = int(p["person_id"]), int(p["staff_role"]), int(p.get("club_id", 0))
    t = world.tables["persons"]
    if not t.has(pid):
        raise CommandError(f"unknown person {pid}")
    r = t.row(pid)
    if t.cols["role"][r] == ROLE_PLAYER and t.cols["status"][r] == ACTIVE:
        raise CommandError("active players cannot take staff posts")
    if role not in (STAFF_MANAGER, STAFF_SCOUT, STAFF_DIRECTOR):
        raise CommandError("invalid staff role")
    if club and not world.tables["clubs"].has(club):
        raise CommandError(f"unknown club {club}")
    from . import staff as staff_market
    if staff_market.enabled(world) and world.tables["staff"].n:           # the staff market's books follow the command: one open post per person
        staff_market._close_job(world, pid, staff_market.R_MOVED)
        if club:
            staff_market._open_job(world, pid, club, role)
    t.cols["role"][r], t.cols["staff_role"][r], t.cols["status"][r] = ROLE_STAFF, role, ACTIVE
    t.cols["club_id"][r], t.cols["retired_day"][r] = club, 0
    world.log_event("StaffAppointed", {"person_id": pid, "club_id": club, "staff_role": role, "issuer": cmd.issuer})
    return pid


def register_commands(world: World) -> None:
    world.bus.register("AppointStaff", cmd_appoint_staff)
    world.bus.register("CreateClub", cmd_create_club)
    world.bus.register("CreatePerson", cmd_create_person)
    world.bus.register("RetirePerson", cmd_retire_person)


def _fill_manager_vacancies(world: World) -> None:
    """Every alive club keeps a manager (``staff.fill``: a free manager who wants the job, a former player, otherwise a new
    coach); worlds that switch the staff engine off keep the plain rule."""
    from . import staff
    if staff.enabled(world):
        staff.fill(world, roles=(STAFF_MANAGER,))
        return
    pt, ct = world.tables["persons"], world.tables["clubs"]
    alive = ct.ids()[(ct.col("alive") == 1) & (ct.col("borrowed") == 0)]
    sel = (pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("staff_role") == STAFF_MANAGER)
    vacant = alive[~np.isin(alive, pt.col("club_id")[sel])]
    rng = world.rng.get("staff")
    today = world.calendar.today
    for cid in vacant.tolist():
        pid = world.ids.allocate_many(Kind.PERSON, 1)
        age = float(np.clip(rng.normal(48, 6), 34, 62))
        pt.append(pid, birth_day=int(today - age * 365.25), ability=60, potential=60, club_id=int(cid), status=ACTIVE,
                  created_day=today, retired_day=0, nation_assoc=int(ct.cols["assoc_id"][ct.row(cid)]), role=ROLE_STAFF, position=4,
                  staff_role=STAFF_MANAGER, name=[f"Coach {int(pid[0]) & 0xFFFFFFFF}"])
        world.log_event("StaffCreated", {"person_id": int(pid[0]), "club_id": int(cid), "staff_role": STAFF_MANAGER})


def sys_season_rollover(world: World) -> None:
    """Jul 1: staff retirements and manager vacancies (players: ``academy``, by national calendar).
    Retired persons keep their ids and rows forever.
    Not on the world's first day: a world created on Jul 1 is a snapshot of squads registered for the season that starts then (real
    data: the Transfermarkt squads of 2026/27), so the rollover that ENDS a season must not run before any of it is played
    (2026-12-04: it retired 10,820 real players on day one)."""
    if not _is_season_rollover(world.calendar.today) or world.calendar.today == world.calendar.start_day:
        return
    world.version += 1
    pt = world.tables["persons"]
    # staff retire by their own (much later) curve and never by the footballer rule
    srng = world.rng.get("staff")
    sact = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_STAFF))[0]
    from . import staff as staff_market
    sact = staff_market._not_user(world, sact)                # the user's director is never retired by the engine
    if len(sact):
        sage =age_years(pt.col("birth_day")[sact], world.calendar.today).astype(np.int64)
        sp = np.clip((sage - 61) * 0.12, 0.0, 1.0)
        for r in sact[srng.random(len(sact)) < sp].tolist():
            pt.cols["status"][r] = RETIRED
            pt.cols["club_id"][r] = 0
            pt.cols["retired_day"][r] = world.calendar.today
            world.log_event("StaffRetired", {"person_id": int(pt.id[r])})
    _fill_manager_vacancies(world)


from .academy import sys_careers  # noqa: E402
from .archive import sys_history  # noqa: E402
from .competitions import sys_competitions  # noqa: E402
from .development import sys_development  # noqa: E402
from .finance import sys_finance  # noqa: E402
from .market import sys_market  # noqa: E402
from .news import sys_news  # noqa: E402
from .nations import sys_nations  # noqa: E402


def sys_staff(world: World) -> None:
    """First of the month: the autonomous staff market (reviews, moves, vacancies, effects). Not on the first day of a world."""
    if world.calendar.date.day == 1 and world.calendar.today != world.calendar.start_day:
        from . import staff
        staff.monthly(world)



# money and contracts come before development: wages and bonuses are paid on the month just played
def sys_director(world: World) -> None:
    """Daily: the user's director gets his messages (no effect without a career)."""
    if world.meta.get("career"):
        from . import director
        director.daily(world)


SYSTEMS = (sys_history, sys_finance, sys_market, sys_development, sys_careers, sys_nations, sys_competitions,
           sys_season_rollover, sys_staff, sys_director, sys_news)
