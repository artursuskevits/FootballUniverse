"""Test isolation and test categories (strategy: docs/TESTING.md).

Isolation: the automated tests never read the live Transfermarkt layer that the importer writes (FU_TM_SNAPSHOT=off; tests of
that layer build their own fixed snapshot in a temporary directory) and never touch the real network state in data/fds
(FU_NET_STATE defaults to a per-process temporary file; tests that need their own set it themselves).

Categories (pytest markers). Every test gets exactly one size class, assigned here from MEASURED durations
(`pytest --durations=0`, 2026-12-04) so the lists live in one place; a test may additionally carry `smoke`.
  smoke        ~15 fast tests across all areas: run after every change
  unit         fast and isolated (tiny/basic worlds, fixtures in tmp): with smoke, the daily regression set
  integration  builds the real / hybrid / full global world or a module fixture of it (seconds to tens of seconds)
  slow         a single test measured at 5 s or more (call + setup)
  stress       multi-season runs of large worlds and load checks (minutes): never in the default run, on demand only
A test may set a marker itself (@pytest.mark.slow etc.); this hook only adds what is missing. A NEW test that turns out slow
(>= 5 s) is added to SLOW_TESTS; a new module that builds the real/hybrid world goes into INTEGRATION_MODULES.
"""
import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("FU_TM_SNAPSHOT", "off")
os.environ.setdefault("FU_WYSCOUT_DIR", os.path.join(tempfile.gettempdir(), "fu-no-wyscout"))   # never local data
os.environ.setdefault("FU_STATSBOMB_DIR", os.path.join(tempfile.gettempdir(), "fu-no-statsbomb"))
os.environ.setdefault("FU_NET_STATE", str(Path(tempfile.mkdtemp(prefix="fu_test_net_")) / "host_state.sqlite"))

# modules whose tests (or module fixtures) build the real / hybrid world, the full global synthetic world or a served world
INTEGRATION_MODULES = {
    "test_api.py", "test_realdata.py", "test_regulations.py", "test_openfootball.py", "test_special_cases_real.py",
    "test_nations.py", "test_continental.py", "test_cups.py", "test_competitions.py", "test_intl_real.py",
}
INTEGRATION_TESTS = {
    "test_wikidata.py::test_real_world_with_wikidata_is_offline_labelled_consistent_and_free_of_reserve_clubs",
}
# measured >= 5 s (call + setup), 2026-12-04, slowest first
SLOW_TESTS = {
    "test_intl.py::test_save_load_mid_qualification_and_mid_league_phase_resumes_identically",
    "test_intl.py::test_draws_are_deterministic",
    "test_intl_e3.py::test_save_load_mid_qualification_and_mid_group_stage_resumes_identically",
    "test_intl_e3.py::test_three_confederation_draws_are_deterministic",
    "test_api.py::test_hybrid_and_real_modes_if_real_data_present",
    "test_regulations.py::test_unplaced_liechtenstein_clubs_play_their_cup_and_never_take_swiss_places",
    "test_realdata.py::test_real_world_save_reload_equals_continuous",
    "test_nations.py::test_reload_during_qualifiers_equals_continuous",
    "test_nations.py::test_every_association_has_a_team_and_a_head_coach",
    "test_continental.py::test_reload_mid_tournament_equals_continuous",
    "test_continental.py::test_continental_tournaments_start_with_group_stage_and_finish_with_one_winner",
    "test_regulations.py::test_closed_league_has_no_promotion_or_relegation_and_snapshot_is_per_world",
    "test_realdata.py::test_real_clubs_are_in_the_simulation_with_valid_squads",
    "test_cups.py::test_every_association_with_enough_clubs_has_a_cup_with_one_winner_per_finished_season",
    "test_regulations.py::test_liechtenstein_gets_no_fictional_league_and_clubs_stay_unique",
    "test_regulations.py::test_liechtenstein_has_clubs_but_no_league_and_gaps_are_reported",
    "test_openfootball.py::test_vaduz_plays_in_the_swiss_pyramid_and_world_runs_saves_and_loads",
    "test_openfootball.py::test_import_extends_the_real_base_beyond_europe_without_duplicates",
    "test_realdata.py::test_real_catalog_is_consistent_and_labelled",
    "test_realdata.py::test_individual_profiles_upgrade_birth_dates_and_add_second_citizenships",
    "test_competitions.py::test_all_associations_participate",
    "test_cups.py::test_reload_during_cup_matches_continuous",
    "test_realdata.py::test_hybrid_has_all_associations_and_no_synthetic_clone_of_a_real_club",
    "test_foundation_fixes.py::test_staff_do_not_retire_by_player_rules",
    "test_api.py::test_continental_groups_and_bracket_api",
    "test_openfootball.py::test_reimport_is_deterministic_and_clubs_have_labelled_squads",
    "test_regulations.py::test_hybrid_and_real_modes_do_not_invent_a_liechtenstein_league",
    "test_wikidata.py::test_real_world_with_wikidata_is_offline_labelled_consistent_and_free_of_reserve_clubs",
    "test_special_cases_real.py::test_world_starts_on_the_first_of_july_2026",
    "test_foundation_fixes.py::test_former_player_can_become_staff_keeping_identity",
    "test_nations.py::test_national_teams_reproducible",
    "test_tm_api.py::test_permanent_failure_raises_transient_after_retries",
    "test_competitions.py::test_reload_mid_season_matches_continuous",
    "test_api.py::test_national_team_api_rankings_profile_and_no_hidden_fields",
}
# one or two fast tests per area: core ids/calendar/rollover, generator, engine, pyramid, data importers, network guard
SMOKE_TESTS = {
    "test_phase1a.py::test_ids_kind_and_never_reused",
    "test_phase1a.py::test_no_season_rollover_on_the_worlds_first_day",
    "test_phase1a.py::test_retired_keep_ids_and_rows_and_ids_not_reused",
    "test_phase1a.py::test_reload_keeps_the_key_order_of_world_meta",
    "test_phase1b.py::test_generated_tables_never_exceed_what_the_season_window_can_schedule",
    "test_competition_engine.py::test_format_validation",
    "test_pyramid.py::test_engine_default_is_labelled_and_invents_nothing_for_parallel_divisions",
    "test_wikidata.py::test_tier_chain_works_in_both_directions_and_never_guesses",
    "test_wikidata.py::test_covered_codes_refuses_a_chain_whose_root_is_named_as_a_lower_division",
    "test_realdata.py::test_legacy_detailed_position_codes_map_to_the_four_groups",
    "test_tm_world.py::test_estimated_birth_stays_inside_age_year_and_differs_by_id",
    "test_tm_world.py::test_created_club_never_name_matched_to_a_second_tm_id",
    "test_tm_runner.py::test_parser_errors_are_not_refusals",
    "test_tm_api.py::test_queue_dedupes_resumes_and_leaves_uncached_pending",
    "test_net.py::test_transfermarkt_and_sofascore_are_not_live_by_default",
}


def _key(item) -> str:
    return f"{Path(str(item.fspath)).name}::{getattr(item, 'originalname', None) or item.name}"


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    seen = set()
    for item in items:
        k = _key(item)
        seen.add(k)
        mod = Path(str(item.fspath)).name
        own = {m.name for m in item.iter_markers()}
        if k in SMOKE_TESTS:
            item.add_marker(pytest.mark.smoke)
        if "stress" in own:
            continue
        if k in SLOW_TESTS and "slow" not in own:
            item.add_marker(pytest.mark.slow)
        if (mod in INTEGRATION_MODULES or k in INTEGRATION_TESTS) and "integration" not in own:
            item.add_marker(pytest.mark.integration)
        if not ({"slow", "integration"} & {m.name for m in item.iter_markers()}):
            item.add_marker(pytest.mark.unit)
    # a renamed test must not silently drop out of its category: when the whole suite is collected, every listed name exists
    if len({Path(str(i.fspath)).name for i in items}) >= 25:
        stale = (SMOKE_TESTS | SLOW_TESTS | INTEGRATION_TESTS) - seen
        if stale:
            raise pytest.UsageError(f"tests/conftest.py lists tests that do not exist (renamed?): {sorted(stale)}")
