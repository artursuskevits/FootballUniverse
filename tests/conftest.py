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
# a test process never sees the player's own saved games: whatever does not name a folder gets an empty one
os.environ["FU_SAVES"] = tempfile.mkdtemp(prefix="fu_test_saves_")
os.environ.setdefault("FU_WYSCOUT_DIR", os.path.join(tempfile.gettempdir(), "fu-no-wyscout"))   # never local data
os.environ.setdefault("FU_STATSBOMB_DIR", os.path.join(tempfile.gettempdir(), "fu-no-statsbomb"))
os.environ.setdefault("FU_NET_STATE", str(Path(tempfile.mkdtemp(prefix="fu_test_net_")) / "host_state.sqlite"))

# modules whose tests (or module fixtures) build the real / hybrid world, the full global synthetic world or a served world
INTEGRATION_MODULES = {
    "test_api.py", "test_realdata.py", "test_regulations.py", "test_openfootball.py", "test_special_cases_real.py",
    "test_nations.py", "test_continental.py",
    "test_competition_engine.py", "test_development.py", "test_intl.py", "test_intl_e3.py", "test_intl_e4.py", "test_intl_e5.py", "test_intl_e6.py", "test_intl_e7.py", "test_match_engine.py", "test_registration.py", "test_cups.py", "test_competitions.py", "test_intl_real.py",
}
INTEGRATION_TESTS = {
    "test_wikidata.py::test_real_world_with_wikidata_is_offline_labelled_consistent_and_free_of_reserve_clubs",
}
# measured >= 5 s (call + setup), 2026-12-04, slowest first
SLOW_TESTS = {
    # measured 2026-12-13 (pytest --durations=0, -n 4)
    "test_api_formats.py::test_engine_default_is_labelled_in_the_api",
    "test_api_formats.py::test_final_zones_are_the_movements_actually_applied",
    "test_api_formats.py::test_playoff_competition_bracket_format_and_pyramid_view",
    "test_api_formats.py::test_projected_zones_mid_season_follow_regulation_and_pyramid",
    "test_competition_rules.py::test_avoid_same_group_draw",
    "test_competition_rules.py::test_byes_for_top_seeds",
    "test_competition_rules.py::test_play_in_then_playoffs_and_zones",
    "test_competition_rules.py::test_two_points_for_a_win",
    "test_coverage_matrix.py::test_coverage_endpoint",
    "test_dna_v2.py::test_match_skills_follow_level_and_describe_a_lineup",
    "test_dna_v2.py::test_observations_shape_style_fade_with_age_and_survive_save_load",
    "test_foundation_fixes.py::test_catalog_world_consistency_holds_and_detects_drift",
    "test_ops.py::test_cancel_keeps_the_loaded_world",
    "test_ops.py::test_career_and_load_as_operations",
    "test_ops.py::test_create_reports_real_stages_and_builds_the_same_world",
    "test_ops.py::test_default_name_never_points_at_an_existing_save",
    "test_ops.py::test_second_operation_is_refused_and_status_answers_while_running",
    "test_ops.py::test_time_job_reports_its_target",
    "test_phase1b.py::test_generated_world_runs_saves_and_reloads",
    "test_phase1b.py::test_legacy_import_and_world_from_catalog",
    "test_preplay.py::test_a_spring_season_is_under_way_and_an_autumn_one_is_not",
    "test_preplay.py::test_a_winter_start_has_the_european_season_in_progress",
    "test_preplay.py::test_real_results_replace_simulation_and_the_future_is_not_read",
    "test_preplay.py::test_same_seed_same_world",
    "test_preplay.py::test_save_and_load_then_continue_like_without_the_break",
    "test_pyramid.py::test_long_second_tier_leaves_room_for_its_playoff",
    "test_pyramid.py::test_participant_count_changes_next_season_and_league_still_fits",
    "test_pyramid.py::test_promotion_relegation_playoff_between_divisions",
    "test_pyramid.py::test_save_reload_mid_playoff_equals_continuous",
    "test_pyramid.py::test_stepladder_playoff_uses_participant_seeds",
    "test_pyramid.py::test_unequal_flows_and_regional_relegation",
    "test_real_formats.py::test_championship_six_club_playoffs",
    "test_real_formats.py::test_conference_groups_by_region_and_conference_brackets",
    "test_real_formats.py::test_unknown_regions_fall_back_to_a_labelled_draw",
    "test_windows.py::test_a_deal_agreed_while_the_window_is_shut_is_completed_when_it_opens",
    # measured 2026-12-04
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


# --- real-data runs must not pass by skipping ---------------------------------------------------------------------------------
# scripts/test.py sets FU_REQUIRE_REAL=1 for runs that are meant to use the real data (integration, full, gameplay, stress). In
# that mode a skipped test is a FAILURE, except for the reasons below, which do not depend on real data. `--data open` is the
# chosen way to run without it. Without scripts/test.py (plain pytest) nothing changes unless the variable is set.
_ALLOWED_SKIPS = (
    "this synthetic world has no division with a configured pool",      # depends on the generated world, not on real data
)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if os.environ.get("FU_REQUIRE_REAL") != "1" or not rep.skipped:
        return
    reason = rep.longrepr[2] if isinstance(rep.longrepr, tuple) and len(rep.longrepr) == 3 else str(rep.longrepr)
    reason = reason.removeprefix("Skipped: ")
    if any(a in reason for a in _ALLOWED_SKIPS):
        return
    if "only for a full-world stress run" in reason and os.environ.get("FU_STRESS_WORLD") != "full":
        return                                      # a stress run on the small test world was chosen with --stress-world test
    rep.outcome = "failed"
    rep.longrepr = (f"skipped in a run that requires the real data (FU_REQUIRE_REAL=1): {reason}. "
                    "Fix the data path (FU_LEGACY_DATA, snapshot) or choose `scripts/test.py ... --data open` on purpose.")
