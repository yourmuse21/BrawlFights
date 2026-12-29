from game.trophies import (
    TROPHY_REWARDS, calculate_trophy_change, get_league,
)


def test_league_boundaries_and_demotions():
    assert get_league(0)["name"] == "Бронза"
    assert get_league(99)["name"] == "Бронза"
    assert get_league(100)["name"] == "Серебро"
    assert get_league(200)["name"] == "Золото"
    assert get_league(300)["name"] == "Алмаз"
    assert get_league(500)["name"] == "Алмаз"
    assert calculate_trophy_change(100, False) == (98, -2, "Серебро")
    assert get_league(98)["name"] == "Бронза"


def test_trophy_changes_and_caps():
    assert calculate_trophy_change(0, False) == (0, 0, "Бронза")
    assert calculate_trophy_change(0, True) == (13, 13, "Бронза")
    assert calculate_trophy_change(99, True) == (112, 13, "Бронза")
    assert calculate_trophy_change(200, True) == (210, 10, "Золото")
    assert calculate_trophy_change(300, False) == (294, -6, "Алмаз")
    assert calculate_trophy_change(499, True) == (500, 1, "Алмаз")
    assert calculate_trophy_change(500, True) == (500, 0, "Алмаз")


def test_trophy_road_has_all_29_exact_milestones():
    assert len(TROPHY_REWARDS) == 29
    assert [item[0] for item in TROPHY_REWARDS] == [
        10,20,30,40,50,60,70,80,90,100,115,130,150,165,180,195,
        200,225,250,275,300,325,350,375,400,425,450,475,500,
    ]
