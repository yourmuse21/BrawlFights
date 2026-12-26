from game.campaign import ENEMY_STATS
from game.session import BattleSessions


def test_sandbox_starts_with_an_empty_5x5_field_and_full_super():
    manager = BattleSessions()
    session = manager.create_sandbox_empty(987654321)

    assert session.mode == "sandbox"
    assert session.placement_complete is True
    assert session.battle.units == {}
    assert session.battle.get_team_super_charge() == 100


def test_sandbox_can_place_multiple_player_and_enemy_units_anywhere():
    manager = BattleSessions()
    session = manager.create_sandbox_empty(987654322)
    enemy_name = next(iter(ENEMY_STATS))

    first_player = manager.add_sandbox_unit(
        987654322, "player",
        {"name": "Шелли", "base_health": 285, "base_attack": 32},
        1,
    )
    second_player = manager.add_sandbox_unit(
        987654322, "player",
        {"name": "Поко", "base_health": 300, "base_attack": 25},
        25,
    )
    enemy = manager.add_sandbox_unit(987654322, "enemy", enemy_name, 13)

    assert first_player.position == 1
    assert second_player.position == 25
    assert enemy.position == 13
    assert len(session.battle.get_alive_units("player")) == 2
    assert len(session.battle.get_alive_units("enemy")) == 1


def test_sandbox_rejects_placing_two_units_on_the_same_cell():
    manager = BattleSessions()
    manager.create_sandbox_empty(987654323)
    manager.add_sandbox_unit(
        987654323, "player",
        {"name": "Шелли", "base_health": 285, "base_attack": 32},
        8,
    )

    try:
        manager.add_sandbox_unit(987654323, "enemy", next(iter(ENEMY_STATS)), 8)
    except ValueError as exc:
        assert "занята" in str(exc)
    else:
        raise AssertionError("Expected occupied-cell placement to be rejected")
