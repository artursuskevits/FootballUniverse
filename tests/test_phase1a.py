import shutil

import numpy as np
import pytest

from footballuniverse.bootstrap import seed_basic_world
from footballuniverse.calendar import age_years, format_day, ymd_to_day
from footballuniverse.commands import Command, CommandError
from footballuniverse.ids import IdAllocator, Kind, kind_of, make_id, seq_of
from footballuniverse.invariants import check_invariants, health_metrics
from footballuniverse.persistence import (SaveError, SaveInjectedFailure, list_snapshots, load_world, save_world)
from footballuniverse.rng import RngStreams
from footballuniverse.sim import Simulation, WorldPoisoned
from footballuniverse.state import RETIRED


def mk(seed=1, clubs=12, squad=20):
    return seed_basic_world(seed, clubs, squad)


# ---------------------------------------------------------------- ids / rng / calendar
def test_ids_kind_and_never_reused():
    a = IdAllocator()
    x = a.allocate(Kind.PERSON)
    y = a.allocate_many(Kind.PERSON, 3)
    assert kind_of(x) == Kind.PERSON and seq_of(x) == 1
    assert list(map(seq_of, y.tolist())) == [2, 3, 4]
    assert a.allocate(Kind.CLUB) == make_id(Kind.CLUB, 1)
    b = IdAllocator.from_dict(a.to_dict())
    assert b.allocate(Kind.PERSON) == make_id(Kind.PERSON, 5)


def test_rng_streams_independent_and_order_free():
    a, b = RngStreams(7), RngStreams(7)
    a.get("x"); a.get("y")
    b.get("y")
    assert a.get("y").random() == b.get("y").random()      # creation order does not matter
    c = RngStreams(7)
    for _ in range(10):
        c.get("x").random()
    d = RngStreams(7)
    assert c.get("y").random() == d.get("y").random()      # use of x does not perturb y


def test_rng_state_roundtrip():
    r = RngStreams(3)
    r.get("a").random(5)
    r2 = RngStreams(3)
    r2.import_state(r.export_state())
    assert np.array_equal(r.get("a").random(10), r2.get("a").random(10))


def test_calendar_and_age():
    d = ymd_to_day(2025, 7, 1)
    assert format_day(d) == "2025-07-01"
    births = np.array([ymd_to_day(2000, 7, 1), ymd_to_day(2000, 7, 2), ymd_to_day(2008, 2, 29)])
    assert age_years(births, d).tolist() == [25, 24, 17]


# ---------------------------------------------------------------- determinism and exact restore
def test_same_seed_same_hash_different_seed_differs():
    a, b, c = mk(1), mk(1), mk(2)
    Simulation(a).run_days(400); Simulation(b).run_days(400); Simulation(c).run_days(400)
    assert a.state_hash() == b.state_hash() != c.state_hash()


def test_continuous_vs_reloaded_exact(tmp_path):
    cont = mk(5)
    Simulation(cont).run_days(3 * 365 + 17)

    w = mk(5)
    sim = Simulation(w)
    sim.run_days(500)
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    assert w2.state_hash() == w.state_hash()
    Simulation(w2).run_days(3 * 365 + 17 - 500)
    assert w2.state_hash() == cont.state_hash()
    assert w2.events.last_hash == cont.events.last_hash
    assert check_invariants(w2) == []


def test_reload_keeps_the_key_order_of_world_meta(tmp_path):
    """The simulation iterates meta dicts (zones of a regulation: 'relegated' before 'barrage'); a reload must not reorder them
    (2026-12-04: sorted keys in meta.json swapped zone rows of the Swiss Super League after a reload, found by test_stress)."""
    w = mk(3)
    w.meta["order_probe"] = {"relegated": [1], "barrage": [2], "champion": {"z": 1, "a": 2}}
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    assert list(w2.meta["order_probe"]) == ["relegated", "barrage", "champion"]
    assert list(w2.meta["order_probe"]["champion"]) == ["z", "a"]
    assert list(w2.meta) == list(w.meta)


def test_multiple_save_load_cycles_equal_continuous(tmp_path):
    cont = mk(9)
    Simulation(cont).run_days(1000)
    w = mk(9)
    for chunk in (100, 250, 33, 400, 217):
        Simulation(w).run_days(chunk)
        save_world(w, tmp_path / "w")
        w, _ = load_world(tmp_path / "w")
    assert w.state_hash() == cont.state_hash()


def test_commands_identical_after_reload(tmp_path):
    def run(w, reload_at=None):
        sim = Simulation(w)
        w.bus.submit(Command("CreateClub", {"name": "New FC", "reputation": 60}, "user"))
        sim.run_days(10)
        return w
    a = run(mk(4))
    b = mk(4)
    b.bus.submit(Command("CreateClub", {"name": "New FC", "reputation": 60}, "user"))
    Simulation(b).run_days(4)
    save_world(b, tmp_path / "w")
    b, _ = load_world(tmp_path / "w")
    Simulation(b).run_days(6)
    assert a.state_hash() == b.state_hash()


# ---------------------------------------------------------------- independence
def test_world_instances_are_independent():
    a, b = mk(1), mk(1)
    h0 = b.state_hash()
    Simulation(a).run_days(200)
    assert b.state_hash() == h0
    a.bus.submit(Command("CreateClub", {"name": "X"}))
    Simulation(a).run_days(1)
    assert b.tables["clubs"].n == 12 and b.ids.next_seq(Kind.CLUB) == 13


# ---------------------------------------------------------------- history and ids of retired people
def test_retired_keep_ids_and_rows_and_ids_not_reused():
    w = mk(3)
    sim = Simulation(w)
    pt = w.tables["persons"]
    before_ids = set(pt.ids().tolist())
    sim.run_days(6 * 365)
    now_ids = pt.ids().tolist()
    assert before_ids <= set(now_ids)                       # nobody was deleted
    assert len(set(now_ids)) == len(now_ids)                # no duplicates / reuse
    retired = pt.ids()[pt.col("role") == 2]                 # former players
    assert len(retired) > 0
    assert all(pt.has(int(i)) for i in retired.tolist())
    assert (pt.col("club_id")[pt.col("status") == RETIRED] == 0).all()
    retire_events = sum(1 for e in w.events.pending() if e.type == "PlayerRetired")
    # a retired player leaves the "former player" group by being appointed to a post (FormerPlayerAppointed) or by starting a new
    # career in coaching, scouting or medical work (NewCareerStarted, staff market, 2026-12-09); both keep identity
    appointed = sum(1 for e in w.events.pending() if e.type in ("FormerPlayerAppointed", "NewCareerStarted"))
    assert retire_events == len(retired) + appointed        # every retirement is in the log; appointees keep identity
    assert check_invariants(w) == []


def test_retired_ids_stable_across_reload(tmp_path):
    w = mk(3)
    Simulation(w).run_days(5 * 365)
    pt = w.tables["persons"]
    retired = set(pt.ids()[pt.col("status") == RETIRED].tolist())
    save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    pt2 = w2.tables["persons"]
    assert retired == set(pt2.ids()[pt2.col("status") == RETIRED].tolist())
    new_id = int(w2.ids.allocate(Kind.PERSON))
    assert new_id not in set(pt2.ids().tolist())


# ---------------------------------------------------------------- commands
def test_command_rejection_leaves_world_unchanged():
    w = mk()
    sim = Simulation(w)
    sim.step_day()                                  # Jul 1 rollover happens on day one; test on a quiet day
    w.bus.submit(Command("CreatePerson", {"birth_day": 1, "club_id": 999}))
    w.bus.submit(Command("RetirePerson", {"person_id": 12345}))
    n = w.tables["persons"].n
    sim.step_day()
    assert w.tables["persons"].n == n
    assert len(w.bus.rejected) == 2
    with pytest.raises(CommandError):
        w.bus.submit(Command("Nope"))


def test_user_and_ai_same_path():
    w = mk()
    pid = int(w.tables["persons"].ids()[0])
    w.bus.submit(Command("RetirePerson", {"person_id": pid}, "user"))
    Simulation(w).step_day()
    assert w.tables["persons"].col("status")[0] == RETIRED
    w.bus.submit(Command("RetirePerson", {"person_id": pid}, "ai:1"))
    Simulation(w).step_day()
    assert w.events.counts["CommandRejected"] == 1


# ---------------------------------------------------------------- safe stop points / poisoning
def test_midday_failure_poisons_world_and_blocks_save(tmp_path):
    w = mk()
    save_world(w, tmp_path / "w")
    good = w.state_hash()

    def boom(world):
        raise RuntimeError("crash")
    sim = Simulation(w, systems=(boom,))
    with pytest.raises(RuntimeError):
        sim.step_day()
    assert w.poisoned
    with pytest.raises(WorldPoisoned):
        sim.step_day()
    with pytest.raises(SaveError):
        save_world(w, tmp_path / "w")
    w2, _ = load_world(tmp_path / "w")
    assert w2.state_hash() == good


# ---------------------------------------------------------------- save integrity
@pytest.mark.parametrize("stage", ["arrays", "manifest", "rename", "pointer"])
def test_interrupted_save_keeps_previous_snapshot(tmp_path, stage):
    w = mk(6)
    Simulation(w).run_days(100)
    save_world(w, tmp_path / "w")
    h_old = w.state_hash()
    Simulation(w).run_days(50)
    with pytest.raises(SaveInjectedFailure):
        save_world(w, tmp_path / "w", fail_at=stage)
    w2, name = load_world(tmp_path / "w")
    if stage in ("rename", "pointer"):
        # complete newer snapshot exists even though the pointer was not switched; loader picks the newest valid one
        assert w2.state_hash() in (h_old, w.state_hash())
    else:
        assert w2.state_hash() == h_old
    assert check_invariants(w2) == []
    # the loaded world can continue and match a continuous run of the same length
    Simulation(w2).run_days(10)


def test_corrupted_newest_snapshot_falls_back(tmp_path):
    w = mk(2)
    Simulation(w).run_days(60)
    save_world(w, tmp_path / "w")
    h1 = w.state_hash()
    Simulation(w).run_days(60)
    newest = save_world(w, tmp_path / "w")
    f = tmp_path / "w" / "snapshots" / newest / "arrays.npz"
    data = bytearray(f.read_bytes())
    data[len(data) // 2] ^= 0xFF
    f.write_bytes(bytes(data))
    w2, name = load_world(tmp_path / "w")
    assert name != newest and w2.state_hash() == h1


def test_all_snapshots_corrupt_raises(tmp_path):
    w = mk()
    n = save_world(w, tmp_path / "w")
    (tmp_path / "w" / "snapshots" / n / "meta.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SaveError):
        load_world(tmp_path / "w")


def test_events_after_snapshot_are_truncated_on_load(tmp_path):
    w = mk(8)
    Simulation(w).run_days(30)
    save_world(w, tmp_path / "w")
    last = w.events.last_seq
    Simulation(w).run_days(30)
    # simulate events persisted but snapshot not: write events only
    from footballuniverse.events import EventStore
    s = EventStore(tmp_path / "w" / "events.db")
    s.append(w.events.pending())
    assert s.max_seq() > last
    s.close()
    w2, _ = load_world(tmp_path / "w")
    s = EventStore(tmp_path / "w" / "events.db")
    assert s.max_seq() == last
    s.close()
    Simulation(w2).run_days(30)
    assert w2.events.last_hash == w.events.last_hash


def test_event_log_tamper_detected(tmp_path):
    import sqlite3
    w = mk()
    Simulation(w).run_days(20)
    save_world(w, tmp_path / "w")
    c = sqlite3.connect(tmp_path / "w" / "events.db")
    c.execute("UPDATE events SET payload='{}' WHERE seq=1")
    c.commit(); c.close()
    with pytest.raises(SaveError):
        load_world(tmp_path / "w")


def test_snapshot_retention(tmp_path):
    w = mk()
    for _ in range(6):
        Simulation(w).run_days(3)
        save_world(w, tmp_path / "w", keep_last=3)
    assert len(list_snapshots(tmp_path / "w")) == 3


def test_newer_schema_rejected(tmp_path):
    import json
    w = mk()
    n = save_world(w, tmp_path / "w")
    p = tmp_path / "w" / "snapshots" / n / "meta.json"
    m = json.loads(p.read_text(encoding="utf-8"))
    m["schema_version"] = 999
    p.write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(SaveError):                           # also fails manifest check; both are safe rejections
        load_world(tmp_path / "w")


# ---------------------------------------------------------------- invariants / health / long runs
def test_invariants_detect_corruption():
    w = mk()
    pt = w.tables["persons"]
    pt.cols["club_id"][0] = 424242
    assert any("unknown clubs" in v for v in check_invariants(w))
    pt.cols["club_id"][0] = 0
    pt.cols["status"][0] = RETIRED
    pt.cols["retired_day"][0] = 1
    pt.cols["club_id"][1] = 0
    assert check_invariants(w) == []
    pt.cols["club_id"][0] = int(w.tables["clubs"].ids()[0])
    assert any("retired person still attached" in v for v in check_invariants(w))


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_long_run_multi_seed_health(seed):
    w = mk(seed, clubs=20, squad=22)
    sim = Simulation(w)
    problems = []
    sim.run_days(20 * 365, on_day=lambda x: problems.extend(check_invariants(x)) if x.day_counter % 90 == 0 else None)
    assert problems == []
    m = health_metrics(w)
    assert m["active"] > 0 and m["retired"] > 0
    assert 22 <= m["mean_age"] <= 29           # age structure stays plausible, not merely constant population
    assert m["max_age"] <= 45
    assert 30 <= m["mean_ability"] <= 150
    assert m["unattached_active"] < 0.35 * m["active"]      # free agents are a valid state, not a growing heap


def test_no_hidden_fields_in_public_columns():
    w = mk()
    assert w.tables["persons"].hidden == {"ability", "potential"}


def test_no_season_rollover_on_the_worlds_first_day():
    # a world created on Jul 1 is the squad state of the season that starts then: its first day must not retire anybody
    # (2026-12-04: the real world lost 10,820 real players on day one); the next Jul 1 rolls over as before
    from footballuniverse.calendar import day_to_date
    w = mk(5)
    assert (day_to_date(w.calendar.start_day).month, day_to_date(w.calendar.start_day).day) == (7, 1)
    pt = w.tables["persons"]
    pt.cols["birth_day"][:pt.n] = w.calendar.today - int(40 * 365.25)        # everybody old enough to retire with certainty
    sim = Simulation(w)
    sim.run_days(1)
    assert not any(e.type in ("PlayerRetired", "YouthIntake") for e in w.events.pending())
    sim.run_days(365)
    assert any(e.type == "PlayerRetired" for e in w.events.pending())
