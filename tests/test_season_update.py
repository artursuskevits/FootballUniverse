"""Matching the participants of a newer season to the clubs of the world: one name, one club, or nothing."""
from footballuniverse.db import season_update as su

FRANCE = {1: ("Paris Saint-Germain", 1), 2: ("Paris FC", 1), 3: ("Paris 13 Atletico", 3)}


def test_the_written_name_wins_over_a_short_alias():
    aliases = {"paris saint germain fc": {"Paris", "Paris SG"}}
    assert su.match("Paris Saint-Germain FC", FRANCE, aliases) == 1


def test_spelling_of_a_transliteration_does_not_matter():
    assert su.match("Olympiakos Piraeus", {7: ("Olympiacos Piraeus", 1), 8: ("Panathinaikos", 1)}, {}) == 7


def test_an_unknown_or_ambiguous_name_matches_nothing():
    assert su.match("Willem II Tilburg", {1: ("PSV Eindhoven", 1)}, {}) is None
    assert su.match("Brno", {1: ("Zbrojovka Brno", 2), 2: ("SK Artis Brno", 2)}, {}) is None


def test_a_compact_small_world_has_playable_leagues_and_every_association():
    from footballuniverse.db.generator import generate_world
    w, _ = generate_world("small", seed=4, min_league=10)
    clubs = w.tables["clubs"]
    per_league = {}
    for comp in clubs.col("comp_id").tolist():
        per_league[comp] = per_league.get(comp, 0) + 1
    assert min(per_league.values()) >= 10
    assert w.tables["assocs"].n >= 211 and clubs.n == 1200
