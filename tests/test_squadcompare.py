import json

from footballuniverse.db import squadcompare as sc


def test_unidentified_players_are_counted_separately_not_overwritten():
    tm = {"A": {"1", "2", "3"}}
    wp = {"A": [{"tm": None, "name": "X"}, {"tm": None, "name": "Y"}, {"tm": "1", "name": "One"}]}
    r = sc.compare_sources(tm, wp)
    assert r["wp_players"] == 3 and r["wp_unidentified"] == 2 and r["same_club"] == 1
    assert r["share_wp_unidentified"] == round(2 / 3, 3) and r["precision_identified"] == 1.0 and r["tm_only"] == 2


def test_players_at_another_club_are_matched_globally_not_counted_as_missing():
    tm = {"A": {"1", "2"}, "B": {"3"}}
    wp = {"A": [{"tm": "1"}, {"tm": "3"}], "B": [{"tm": "2"}]}            # 3 moved B->A, 2 moved A->B
    r = sc.compare_sources(tm, wp)
    assert r["same_club"] == 1 and r["other_club_in_sample"] == 2 and r["tm_only"] == 0    # moved players are found at their new club, not "missing"
    assert r["wp_identified_not_in_tm_sample"] == 0


def test_loan_lists_and_players_outside_the_sample_are_separate_categories():
    tm = {"A": {"1", "2"}}
    wp = {"A": [{"tm": "1"}, {"tm": "2", "loan_out": True}, {"tm": "99"}]}
    r = sc.compare_sources(tm, wp)
    assert r["same_club"] == 1 and r["same_club_on_loan_list"] == 1 and r["wp_identified_not_in_tm_sample"] == 1
    assert r["recall"] == 1.0 and r["precision_identified"] == 0.5 and r["wp_loan_out_entries"] == 1


def test_coverage_is_reported_apart_from_precision_and_recall():
    tm = {"A": {"1"}, "B": {"2"}, "C": {"3"}}
    r = sc.compare_sources(tm, {"A": [{"tm": "1"}]}, missing_pages={"B"})
    assert r["clubs_compared"] == 1 and r["clubs_missing_page"] == 1 and r["clubs_without_wikipedia_squad"] == 1
    assert r["share_clubs_compared"] == round(1 / 3, 3) and r["recall"] == 1.0        # recall only over compared clubs; coverage shown separately


def test_squad_change_between_dates_is_not_a_source_disagreement():
    a = {"A": [{"tm": "1"}, {"tm": "2"}, {"tm": None, "name": "Kid"}]}
    b = {"A": [{"tm": "1"}, {"tm": "5"}, {"tm": None, "name": "kid "}]}
    r = sc.squad_changes(a, b)
    assert (r["kept"], r["left"], r["joined"]) == (2, 1, 1)


def test_snapshot_loader_reads_raw_files_only_and_takes_the_newest_file_per_club(tmp_path):
    d = tmp_path / "raw" / "transfermarkt"
    d.mkdir(parents=True)
    (d / "clubs__10__players.json").write_text(json.dumps({"updatedAt": "2026-05-07T10:00:00", "players": [{"id": 1, "name": "Old"}]}), encoding="utf-8")
    (d / "clubs__10__players__p2.json").write_text(json.dumps({"updatedAt": "2026-05-11T10:00:00", "players": [{"id": 2, "name": "New"}]}), encoding="utf-8")
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated" / "players.generated.json").write_text("[]", encoding="utf-8")       # generated data is ignored
    s = sc.load_tm_snapshot(tmp_path)
    assert s == {"10": {"date": "2026-05-11", "players": {"2": "New"}}}
