import subprocess
import sys
import textwrap

import numpy as np
import pytest

from footballuniverse.commands import Command
from footballuniverse.db.consistency import check_catalog_consistency
from footballuniverse.db.generator import generate_world
from footballuniverse.invariants import check_invariants
from footballuniverse.persistence import SaveError, WorldLock, WorldLocked, save_world
from footballuniverse.sim import Simulation
from footballuniverse.calendar import age_years


def test_staff_do_not_retire_by_player_rules():
    w, _ = generate_world("tiny", seed=1)
    Simulation(w).run_days(8 * 365)
    pt = w.tables["persons"]
    role, st = pt.col("role"), pt.col("status")
    ages = age_years(pt.col("birth_day"), w.calendar.today)
    young_retired_staff = (role == 1) & (st == 1) & (ages < 60)
    assert not young_retired_staff.any()
    assert (role == 2).sum() > 0                             # former players exist
    assert check_invariants(w) == []
    # every alive club still has exactly one active manager
    mg = (role == 1) & (st == 0) & (pt.col("staff_role") == 1)
    clubs = int((w.tables["clubs"].col("borrowed") == 0).sum())          # youth entry teams have no manager of their own
    assert len(np.unique(pt.col("club_id")[mg])) == clubs == mg.sum()


def test_former_player_can_become_staff_keeping_identity():
    w, _ = generate_world("tiny", seed=2)
    sim = Simulation(w)
    sim.run_days(5 * 365)
    pt = w.tables["persons"]
    former = pt.ids()[pt.col("role") == 2]
    pid = int(former[0])
    name = pt.str_cols["name"][pt.row(pid)]
    club = int(w.tables["clubs"].ids()[0])
    w.bus.submit(Command("AppointStaff", {"person_id": pid, "staff_role": 2, "club_id": club}, "user"))
    sim.step_day()
    r = pt.row(pid)
    assert pt.cols["role"][r] == 1 and pt.cols["staff_role"][r] == 2 and pt.str_cols["name"][r] == name
    assert w.events.counts["StaffAppointed"] == 1
    assert check_invariants(w) == []
    # active players cannot be appointed
    active_player = int(pt.ids()[(pt.col("role") == 0) & (pt.col("status") == 0)][0])
    w.bus.submit(Command("AppointStaff", {"person_id": active_player, "staff_role": 1}))
    sim.step_day()
    assert w.events.counts["CommandRejected"] == 1


def test_catalog_world_consistency_holds_and_detects_drift():
    w, cat = generate_world("tiny", seed=3)
    assert check_catalog_consistency(w, cat) == []
    Simulation(w).run_days(3 * 365)
    assert check_catalog_consistency(w, cat) == []           # entities were added, none lost or altered
    w.tables["persons"].str_cols["name"][0] = "Tampered"
    assert check_catalog_consistency(w, cat)


def test_synthetic_origin_is_declared():
    w, cat = generate_world("tiny", seed=1)
    assert w.meta["data_origin"] == "synthetic"
    assert cat.scalar("SELECT COUNT(*) FROM persons WHERE origin NOT LIKE 'synthetic%'") == 0


def test_lock_blocks_second_process(tmp_path):
    root = tmp_path / "w"
    w, _ = generate_world("tiny", seed=1)
    with WorldLock(root):
        code = textwrap.dedent(f"""
            import sys
            from footballuniverse.persistence import WorldLock, WorldLocked
            try:
                WorldLock(r"{root}").acquire()
            except WorldLocked:
                sys.exit(7)
            sys.exit(0)
        """)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True)
        assert r.returncode == 7
        save_world(w, root)                                   # same process: re-entrant, allowed
    r = subprocess.run([sys.executable, "-c", code], capture_output=True)
    assert r.returncode == 0                                  # released after the context


def test_stale_lock_of_dead_process_is_taken_over(tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    (root / "LOCK").write_text(str(dead.pid), encoding="utf-8")
    with WorldLock(root):
        assert (root / "LOCK").read_text(encoding="utf-8") != str(dead.pid)
