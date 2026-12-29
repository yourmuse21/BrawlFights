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


def test_trophy_road_has_all_29_exact_milestones_and_rewards():
    expected = {
        10: ("coins", 25), 20: ("gems", 10), 30: ("coins", 50),
        40: ("starr_drops", 1), 50: ("gems", 10),
        60: ("skin", "Звёздная Шелли"), 70: ("coins", 50),
        80: ("starr_drops", 1), 90: ("gems", 10), 100: ("coins", 75),
        115: ("fighter", "Вайт"), 130: ("starr_drops", 1),
        150: ("starr_drops", 1), 165: ("gems", 15), 180: ("coins", 100),
        195: ("coins", 100), 200: ("skin", "Эль Рудо Примо"),
        225: ("coins", 150), 250: ("gems", 15), 275: ("fighter", "Скай"),
        300: ("starr_drops", 3), 325: ("skin", "Поко Старр"),
        350: ("coins", 150), 375: ("gems", 15), 400: ("fighter", "Честер"),
        425: ("starr_drops", 1), 450: ("gems", 30), 475: ("coins", 500),
        500: ("starr_drops", 5),
    }
    assert len(TROPHY_REWARDS) == 29
    assert {milestone: (kind, value) for milestone, kind, value in TROPHY_REWARDS} == expected
