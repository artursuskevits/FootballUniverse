"""Football DNA v2: identity resolution, statistics aggregation, signals, observations and level imputation.
All source data here is synthetic and tiny: tests never read the local Wyscout files."""
import datetime as dt

import numpy as np

from footballuniverse import dna, dna_stats, persistence, state
from footballuniverse.db import identity, levels, wyscout
from footballuniverse.db.identity import Person, SourcePerson

BIRTH = dt.date(1995, 3, 4).toordinal()


def src(ext="1", names=("J. Doe", "John Michael Doe"), birth=BIRTH, **kw):
    return SourcePerson(ext, names, birth, **kw)


def test_identity_never_links_by_name_alone():
    p = Person(10, "John Doe", BIRTH, nations=("norway",))
    assert not identity.resolve([src(birth=0)], [p]).links                        # unknown birth date
    assert not identity.resolve([src(birth=BIRTH + 1)], [p]).links                # other birth date
    res = identity.resolve([src(nations=("norway",))], [p])
    assert [(x.internal_id, x.confidence) for x in res.links] == [(10, "high")]
    weak = identity.resolve([src(names=("Doe",))], [p])
    assert not weak.links and weak.candidates                                     # same day and surname only


def test_identity_leaves_ambiguous_and_contested_cases_for_review():
    twins = [Person(10, "John Doe", BIRTH), Person(11, "John Doe", BIRTH)]
    res = identity.resolve([src()], twins)
    assert not res.links and res.candidates
    res = identity.resolve([src("1"), src("2")], twins[:1])
    assert not res.links and len(res.candidates) == 2


def test_events_become_counters_and_minutes():
    match = {"duration": "Regular", "teamsData": {"a": {"formation": {
        "lineup": [{"playerId": 1}], "substitutions": [{"playerIn": 2, "playerOut": 1, "minute": 60}]}}}}
    assert wyscout.match_minutes(match) == {1: 60, 2: 30}
    from collections import defaultdict
    c = defaultdict(float)
    wyscout.count_event(c, {"eventId": 8, "subEventId": 80, "tags": [{"id": wyscout.ACCURATE}], "positions": [{"x": 50}, {"x": 90}]})
    wyscout.count_event(c, {"eventId": 10, "tags": [{"id": wyscout.GOAL}], "positions": [{"x": 92}]})
    assert (c["passes"], c["crosses_ok"], c["progressive"], c["shots"], c["goals"], c["box_shots"]) == (1, 1, 1, 1, 1, 1)
    assert wyscout.text("C\\u00f4te") == "Côte"


def test_signals_follow_the_statistics_and_small_samples_are_shrunk():
    assert tuple(sorted(state._DNA_SIGNALS)) == dna_stats.SIGNALS
    base = {"profile": {"role": "FW"}, "halves": [{"minutes": 1800, "goals": 15, "shots": 40, "box_shots": 60}, {}]}
    one = {"profile": {"role": "FW"}, "halves": [{"minutes": 20, "goals": 1, "shots": 1, "box_shots": 1}, {}]}
    strong, thin = dna_stats.signals(base, "ST"), dna_stats.signals(one, "ST")
    assert strong["finishing"] > 0.5 and strong["finishing"] > thin["finishing"]
    assert all(-2.5 <= v <= 2.5 for v in strong.values())


def test_level_comes_from_the_league_not_from_a_flat_default():
    scores = {"AAA": ("X", 8.0), "BBB": ("X", 6.0), "CCC": ("X", 4.0), "DDD": ("X", 2.0), "JJJ": ("X", 8.0)}
    rows = [(i, code, "X", 1, ab) for i, (code, ab) in enumerate((("AAA", 130), ("BBB", 110), ("CCC", 90), ("DDD", 70)))
            for _ in range(levels.MIN_VALUED)]
    rows += [(9, "JJJ", "X", 1, None), (8, "JJJ", "X", 2, None), (7, "ZZZ", "X", 1, None)]
    out = levels.competition_levels(rows, scores)
    assert out[0][0] == 130 and out[9][0] > out[2][0] and out[8][0] < out[9][0]
    assert 7 not in out                                                           # no evidence: left as it was
    assert levels.berth_scores()["JPN"][1] > 0


def test_observations_shape_style_fade_with_age_and_survive_save_load(tmp_path):
    from footballuniverse.db.modes import create_world
    w, cat, _ = create_world("synthetic", "tiny", 3)
    pt = w.tables["persons"]
    ids = pt.id[(pt.cols["position"] == 3) & (pt.cols["role"] == 0)][:40]
    before = dna.profiles(w, ids)
    n = len(ids)
    cols = {f"s_{a}": np.full(n, 80 if a == "finishing" else 0) for a in dna_stats.SIGNALS}
    w.tables["dna_obs"].append(ids, minutes=np.full(n, 3000), last_day=np.full(n, w.calendar.today - 100),
                               rank=np.full(n, 50), **cols)
    after = dna.profiles(w, ids)
    col = dna._IX["finishing"]
    gain = float(np.mean(after["values"][:, col] - before["values"][:, col]))
    assert gain > 0.5
    # the level is untouched: observations change the shape only
    mean = lambda p: (p["values"][:, :len(dna.VISIBLE)] * p["weights"]).sum(1) / p["weights"].sum(1)        # noqa: E731
    assert np.allclose(mean(after), mean(before), atol=0.35)
    w.tables["dna_obs"].cols["last_day"][:n] = w.calendar.today - 365 * 20
    old = float(np.mean(dna.profiles(w, ids)["values"][:, col] - before["values"][:, col]))
    assert old < gain / 2
    seen = dna.public_profile(w, int(ids[0]), 0.0)
    assert seen["data_tier"].startswith("B") and seen["observed"]["minutes"] == 3000
    persistence.save_world(w, tmp_path / "w")
    again = persistence.load_world(tmp_path / "w")[0]
    assert np.allclose(dna.profiles(again, ids)["values"], dna.profiles(w, ids)["values"])


def test_no_local_statistics_is_not_an_error():
    assert wyscout.load() is None
