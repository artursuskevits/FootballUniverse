"""When clubs may buy: around the start of their season, and once in the middle of it."""
from footballuniverse import director, market



def test_a_season_over_the_new_year_has_its_second_window_in_january():
    for month in (7, 8, 9, 10):
        main, mid = market.open_months(month)
        assert month in main and mid == (1,)


def test_a_calendar_year_season_has_its_second_window_in_july():
    for month in (1, 2, 3, 4):
        main, mid = market.open_months(month)
        assert month in main and mid == (7,)


def test_the_next_opening_is_the_first_day_of_an_open_month(monkeypatch):
    class World:
        class calendar:
            today = 100

    monkeypatch.setattr(director, "window_state", lambda w, club, ahead=0: ahead >= 12)
    assert director.window_opens(World, 1) == 112
