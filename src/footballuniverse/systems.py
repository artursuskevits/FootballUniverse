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
    t.cols["role"][r], t.cols["staff_role"][r], t.cols["status"][r] = ROLE_STAFF, role, ACTIVE
    t.cols["club_id"][r], t.cols["retired_day"][r] = club, 0
    world.log_event("StaffAppointed", {"person_id": pid, "club_id": club, "staff_role": role, "issuer": cmd.issuer})
    return pid


def register_commands(world: World) -> None:
    world.bus.register("AppointStaff", cmd_appoint_staff)
    world.bus.register("CreateClub", cmd_create_club)
    world.bus.register("CreatePerson", cmd_create_person)
    world.bus.register("RetirePerson", cmd_retire_person)


def sys_development(world: World) -> None:
    """Monthly: ability moves toward potential while young, declines after ~30."""
    if world.calendar.date.day != 1:
        return
    world.version += 1
    t = world.tables["persons"]
    act = np.nonzero((t.col("status") == ACTIVE) & (t.col("role") == ROLE_PLAYER))[0]
    if not len(act):
        return
    rng = world.rng.get("development")
    age = age_years(t.col("birth_day")[act], world.calendar.today).astype(np.int64)
    ab = t.cols["ability"][act].astype(np.int64)
    pot = t.cols["potential"][act].astype(np.int64)
    noise = rng.normal(0.0, 0.8, len(act))
    young_gain = np.clip((pot - ab) * 0.06, 0, None) * (age < 26)
    decline = np.where(age >= 30, 0.25 * (age - 29), 0.0)
    new = np.clip(np.rint(ab + young_gain - decline + noise), 1, 200)
    t.cols["ability"][act] = new.astype(np.int16)


def sys_finance(world: World) -> None:
    if world.calendar.date.day != 1:
        return
    t = world.tables["clubs"]
    alive = np.nonzero(t.col("alive") == 1)[0]
    if not len(alive):
        return
    rng = world.rng.get("finance")
    rep = t.cols["reputation"][alive].astype(np.int64)
    delta = (rep * 1000 + rng.integers(-40_000, 40_000, len(alive))).astype(np.int64)
    t.cols["balance"][alive] += delta


def _fill_manager_vacancies(world: World) -> None:
    """Every alive club keeps a manager. Preference: a former player aged 35+ without a post (same identity),
    otherwise a newly created coach (no playing history)."""
    pt, ct = world.tables["persons"], world.tables["clubs"]
    alive = ct.ids()[ct.col("alive") == 1]
    sel = (pt.col("role") == ROLE_STAFF) & (pt.col("status") == ACTIVE) & (pt.col("staff_role") == STAFF_MANAGER)
    has = pt.col("club_id")[sel]
    vacant = alive[~np.isin(alive, has)]
    if not len(vacant):
        return
    rng = world.rng.get("staff")
    today = world.calendar.today
    pool = np.nonzero(pt.col("role") == ROLE_FORMER_PLAYER)[0]
    if len(pool):
        pool = pool[age_years(pt.col("birth_day")[pool], today) >= 35]
    pool = list(pool[:len(vacant)])
    for cid in vacant.tolist():
        if pool:
            r = pool.pop(0)
            pt.cols["role"][r] = ROLE_STAFF
            pt.cols["staff_role"][r] = STAFF_MANAGER
            pt.cols["status"][r] = ACTIVE
            pt.cols["club_id"][r] = cid
            pt.cols["retired_day"][r] = 0
            world.log_event("FormerPlayerAppointed", {"person_id": int(pt.id[r]), "club_id": int(cid), "staff_role": STAFF_MANAGER})
        else:
            pid = world.ids.allocate_many(Kind.PERSON, 1)
            age = float(np.clip(rng.normal(48, 6), 34, 62))
            club_assoc = int(ct.cols["assoc_id"][ct.row(cid)])
            pt.append(pid, birth_day=int(today - age * 365.25), ability=60, potential=60, club_id=int(cid), status=ACTIVE,
                      created_day=today, retired_day=0, nation_assoc=club_assoc, role=ROLE_STAFF, position=4,
                      staff_role=STAFF_MANAGER, name=[f"Coach {int(pid[0]) & 0xFFFFFFFF}"])
            world.log_event("StaffCreated", {"person_id": int(pid[0]), "club_id": int(cid), "staff_role": STAFF_MANAGER})


def sys_season_rollover(world: World) -> None:
    """Jul 1: aging retirements and youth intake. Retired persons keep their ids and rows forever.
    Not on the world's first day: a world created on Jul 1 is a snapshot of squads registered for the season that starts then (real
    data: the Transfermarkt squads of 2026/27), so the rollover that ENDS a season must not run before any of it is played
    (2026-12-04: it retired 10,820 real players on day one)."""
    if not _is_season_rollover(world.calendar.today) or world.calendar.today == world.calendar.start_day:
        return
    world.version += 1
    pt, ct = world.tables["persons"], world.tables["clubs"]
    rng = world.rng.get("retirement")
    # players retire from playing by the player ageing curve and become FORMER players (identity and history kept)
    act = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_PLAYER))[0]
    if len(act):
        age = age_years(pt.col("birth_day")[act], world.calendar.today).astype(np.int64)
        p_ret = np.clip((age - 31) * 0.18, 0.0, 1.0)
        gone = act[rng.random(len(act)) < p_ret]
        for r in gone.tolist():
            pt.cols["status"][r] = RETIRED
            pt.cols["role"][r] = ROLE_FORMER_PLAYER
            pt.cols["club_id"][r] = 0
            pt.cols["retired_day"][r] = world.calendar.today
            world.log_event("PlayerRetired", {"person_id": int(pt.id[r]), "reason": "age"})
    # staff retire by their own (much later) curve and never by the footballer rule
    srng = world.rng.get("staff")
    sact = np.nonzero((pt.col("status") == ACTIVE) & (pt.col("role") == ROLE_STAFF))[0]
    if len(sact):
        sage = age_years(pt.col("birth_day")[sact], world.calendar.today).astype(np.int64)
        sp = np.clip((sage - 61) * 0.12, 0.0, 1.0)
        for r in sact[srng.random(len(sact)) < sp].tolist():
            pt.cols["status"][r] = RETIRED
            pt.cols["club_id"][r] = 0
            pt.cols["retired_day"][r] = world.calendar.today
            world.log_event("StaffRetired", {"person_id": int(pt.id[r])})
    _fill_manager_vacancies(world)
    alive = np.nonzero(ct.col("alive") == 1)[0]
    yr = world.rng.get("youth")
    for r in alive.tolist():
        n = int(yr.integers(1, 4))
        ids = world.ids.allocate_many(Kind.PERSON, n)
        birth = world.calendar.today - (16 * 365 + yr.integers(0, 365, n))
        pot = np.clip(yr.normal(95, 22, n), 40, 190).astype(np.int16)
        ab = np.clip(pot - yr.integers(25, 60, n), 20, 150).astype(np.int16)
        pt.append(ids, birth_day=birth, ability=ab, potential=pot, club_id=int(ct.id[r]), status=ACTIVE,
                  created_day=world.calendar.today, retired_day=0, nation_assoc=int(ct.cols["assoc_id"][r]),
                  role=0, position=yr.choice(4, n, p=[0.10, 0.35, 0.35, 0.20]).astype(np.int8),
                  name=[f"Youth {int(i) & 0xFFFFFFFF}" for i in ids])
        world.log_event("YouthIntake", {"club_id": int(ct.id[r]), "person_ids": ids})


from .competitions import sys_competitions  # noqa: E402
from .nations import sys_nations  # noqa: E402

SYSTEMS = (sys_nations, sys_competitions, sys_development, sys_finance, sys_season_rollover)
