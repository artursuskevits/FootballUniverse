import numpy as np

from footballuniverse.competitions import runtime
from footballuniverse.db.generator import generate_world


def test_free_day_postpones_around_busy_days_and_enforces_rest():
    w, _ = generate_world("tiny", seed=1)
    rt = runtime(w)
    rt.busy = {100: {1, 2}, 101: {3}}
    assert rt.free_day([9], 100) == 100                 # unrelated club: no conflict
    assert rt.free_day([1], 100) == 102 + 1 - 1 + 1 - 1 or rt.free_day([1], 100) >= 102
    d = rt.free_day([1, 3], 100)                        # day 100 busy for 1, 101 busy for 3, rest day around them
    assert d >= 103 and all(not ({1, 3} & rt.busy.get(x, set())) for x in (d - 1, d, d + 1))


def test_free_day_raises_when_calendar_is_saturated():
    w, _ = generate_world("tiny", seed=1)
    rt = runtime(w)
    rt.busy = {d: {7} for d in range(50, 120)}
    try:
        rt.free_day([7], 60, max_shift=10)
        raise AssertionError("expected RuntimeError")
    except RuntimeError:
        pass
