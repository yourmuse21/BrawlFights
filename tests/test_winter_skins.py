from unittest.mock import patch

from game.action_executor import ActionCommand, ActionExecutor
from game.abilities import advance_delayed_events
from game.battle import Battle, BattleUnit, Effect
from game.skin_abilities import execute_skin_attack, execute_skin_defense
from game.turn_manager import TurnManager


def make_battle(fighter, skin, enemy_positions=(1, 2)):
    battle = Battle()
    actor = BattleUnit(1, fighter, "player", 21, 200, 30, skin_name=skin)
    ally = BattleUnit(2, "Шелли", "player", 22, 200, 30, current_health=100)
    enemies = [
        BattleUnit(101 + i, "Враг", "enemy", pos, 500, 20)
        for i, pos in enumerate(enemy_positions)
    ]
    for unit in (actor, ally, *enemies):
        battle.add_unit(unit)
    return battle, actor, ally, enemies


def test_holiday_frank_charges_then_hits_and_heals_random_ally():
    battle, frank, ally, enemies = make_battle("Фрэнк", "Праздничный Фрэнк", (1,))
    result = execute_skin_attack(battle, frank, enemies[0])
    assert result.kind == "charge"
    assert battle.delayed_events[0]["remaining_rounds"] == 1

    with patch("game.abilities.random.choice", return_value=ally):
        resolved = advance_delayed_events(battle, side="player")

    assert enemies[0].current_health == 440
    assert ally.current_health == 130
    assert resolved[-1]["charge_name"] == "Ёлкопад"


def test_holiday_frank_garland_stacks_on_frank_and_scales_each_new_target():
    battle, frank, ally, _ = make_battle("Фрэнк", "Праздничный Фрэнк")
    second_ally = BattleUnit(3, "Поко", "player", 23, 200, 30, current_health=100)
    battle.add_unit(second_ally)

    execute_skin_defense(battle, frank.unit_id, ally.unit_id)
    assert ally.effects["frank_holiday_shield"].power == 10
    assert ally.effects["frank_holiday_damage_boost"].power == 12

    execute_skin_defense(battle, frank.unit_id, second_ally.unit_id)
    assert second_ally.effects["frank_holiday_shield"].power == 20
    assert second_ally.effects["frank_holiday_damage_boost"].power == 24
    # Первый союзник сохраняет собственный эффект 10% / 12%.
    assert ally.effects["frank_holiday_shield"].power == 10
    assert ally.effects["frank_holiday_damage_boost"].power == 12

    for _ in range(5):
        execute_skin_defense(battle, frank.unit_id, second_ally.unit_id)
    assert frank.effects["frank_holiday_garland_stacks"].power == 5
    assert second_ally.effects["frank_holiday_shield"].power == 50
    assert second_ally.effects["frank_holiday_damage_boost"].power == 60
    assert second_ally.effects["frank_holiday_shield"].duration == 2
    assert second_ally.effects["frank_holiday_damage_boost"].duration == 2


def test_santamike_attack_hits_all_and_weakens():
    battle, mike, _, enemies = make_battle("Динамайк", "Сантамайк", (1, 2, 3))
    result = execute_skin_attack(battle, mike, enemies[0])
    assert [e.current_health for e in enemies] == [489, 489, 489]
    assert all(e.effects["weakness"].power == 25 for e in enemies)
    assert result.damage == 33


def test_santamike_gift_and_coal_outcomes():
    battle, mike, ally, _ = make_battle("Динамайк", "Сантамайк")
    with patch("game.skin_abilities.random.random", return_value=0.1):
        gift = execute_skin_defense(battle, mike.unit_id, ally.unit_id)
    assert ally.current_health == 130
    assert ally.effects["flat_shield"].power == 15
    assert "уголь" not in (gift.description or "").lower()

    ally.effects.clear()
    with patch("game.skin_abilities.random.random", return_value=0.9):
        coal = execute_skin_defense(battle, mike.unit_id, ally.unit_id)
    assert ally.effects["damage_boost"].power == 20
    assert ally.effects["damage_taken_up"].power == 20
    assert "уголь" in coal.description.lower()


def test_snowman_tick_charges_and_fires_three_snowballs_with_freeze_chances():
    battle, tick, _, enemies = make_battle("Тик", "Снеговик Тик", (1, 2))
    result = execute_skin_attack(battle, tick, enemies[0])
    assert result.kind == "charge"
    with patch("game.abilities.random.choice", side_effect=[enemies[0], enemies[0], enemies[1]]), patch(
        "game.abilities.random.random", return_value=0.1
    ):
        advance_delayed_events(battle, side="player")
    assert enemies[0].current_health == 484
    assert enemies[1].current_health == 492
    assert enemies[0].effects["freeze_points"].power == 2
    assert enemies[1].effects["freeze_points"].power == 1


def test_snowman_tick_defense_heals_and_removes_all_freeze_points():
    battle, tick, ally, _ = make_battle("Тик", "Снеговик Тик")
    ally.effects["freeze_points"] = Effect("freeze_points", 99, 3, 1)
    ally.effects["lou_freeze_points"] = Effect("freeze_points", 99, 2, 1)
    result = execute_skin_defense(battle, tick.unit_id, ally.unit_id)
    assert ally.current_health == 149
    assert "freeze_points" not in ally.effects
    assert "lou_freeze_points" not in ally.effects
    assert result.damage == -49


def test_beach_byron_attack_strips_buffs_and_applies_three_tick_poison():
    battle, byron, _, enemies = make_battle("Байрон", "Пляжный Байрон", (1,))
    target = enemies[0]
    target.effects["percent_shield"] = Effect("percent_shield", 2, 30)
    target.effects["damage_boost"] = Effect("damage_boost", 2, 25)
    execute_skin_attack(battle, byron, target)
    assert "percent_shield" not in target.effects
    assert "damage_boost" not in target.effects
    # Прямой урон Байрона наносится сразу, яд остаётся дополнительным эффектом.
    assert target.current_health == 494
    assert target.effects["beach_byron_poison"].power == 6
    assert target.effects["beach_byron_poison"].duration == 3
    for _ in range(3):
        battle.tick_effects(target.unit_id)
    assert target.current_health == 476
    assert "beach_byron_poison" not in target.effects


def test_beach_byron_defense_cleanses_and_heals_per_negative_effect():
    battle, byron, ally, _ = make_battle("Байрон", "Пляжный Байрон")
    ally.effects["poison"] = Effect("poison", 2, 6)
    ally.effects["stun"] = Effect("stun", 1)
    ally.effects["weakness"] = Effect("weakness", 1, 20)
    result = execute_skin_defense(battle, byron.unit_id, ally.unit_id)
    assert ally.current_health == 172
    assert not ({"poison", "stun", "weakness"} & set(ally.effects))
    assert "снято эффектов 3" in result.description


def test_bandit_lou_cactus_explodes_after_three_turn_ticks_and_stacks():
    battle, lou, _, enemies = make_battle("Лу", "Бандит Лу", (1, 2))
    execute_skin_attack(battle, lou, enemies[0])
    execute_skin_attack(battle, lou, enemies[0])
    assert enemies[0].current_health == 458
    assert len([e for e in battle.delayed_events if e["kind"] == "lou_cactus"]) == 2
    advance_delayed_events(battle, side="player")
    advance_delayed_events(battle, side="player")
    assert enemies[1].current_health == 500
    advance_delayed_events(battle, side="player")
    assert enemies[1].current_health == 492
    assert enemies[0].current_health == 450
    assert not [e for e in battle.delayed_events if e["kind"] == "lou_cactus"]


def test_bandit_lou_lasso_pulls_ally_and_grants_extra_action():
    battle, lou, ally, _ = make_battle("Лу", "Бандит Лу")
    turns = TurnManager(battle)
    turns.acted_unit_ids.add(ally.unit_id)
    executor = ActionExecutor(battle, turns)
    result = executor.execute(ActionCommand(lou.unit_id, "defensive", ally.unit_id))
    assert ally.position != 22
    assert ally.unit_id not in turns.acted_unit_ids
    assert lou.unit_id in turns.acted_unit_ids
    assert "Лассо" in result.description


def test_cold_blooded_nadjiya_vase_and_snake_combo():
    battle, nadjiya, _, enemies = make_battle("Наджия", "Хладнокровная Наджия", (6, 1, 2))
    enemies[0].effects["damage_boost"] = Effect("damage_boost", 2, 20)
    result = execute_skin_attack(battle, nadjiya, enemies[0], enemies[2].unit_id)
    assert enemies[0].current_health == 492
    assert enemies[1].current_health == 492
    assert enemies[2].current_health == 478
    assert "damage_boost" not in enemies[0].effects
    assert "stun" in enemies[2].effects
    assert "stun" in nadjiya.effects
    assert len(result.affected_target_ids) == 3


def test_cold_blooded_nadjiya_protects_ally_and_stores_half_damage_for_next_snake():
    battle, nadjiya, ally, enemies = make_battle("Наджия", "Хладнокровная Наджия", (1, 2))
    ally.effects["flat_shield"] = Effect("flat_shield", 99, 15, 2, max_power=15)
    execute_skin_defense(battle, nadjiya.unit_id, ally.unit_id)

    turns = TurnManager(battle)
    executor = ActionExecutor(battle, turns)
    blocked = executor.execute(ActionCommand(
        ally.unit_id, "attack", enemies[0].unit_id
    ))
    assert blocked.damage == 0
    assert enemies[0].current_health == 500
    assert ally.effects["flat_shield"].power == 15
    assert nadjiya.effects["nadjiya_snake_damage_boost"].power == 15

    result = execute_skin_attack(battle, nadjiya, enemies[0], enemies[1].unit_id)
    assert enemies[0].current_health == 492
    assert enemies[1].current_health == 463
    assert len(result.affected_target_ids) == 2
    assert "nadjiya_snake_damage_boost" not in nadjiya.effects


def test_sandbox_can_add_a_fighter_with_a_skin():
    from game.session import BattleSessions

    sessions = BattleSessions()
    sessions.create_sandbox_empty(123)
    unit = sessions.add_sandbox_unit(
        123, "player",
        {
            "name": "Фрэнк",
            "base_health": 200,
            "base_attack": 30,
            "active_skin_name": "Праздничный Фрэнк",
        },
        21,
    )
    assert unit.skin_name == "Праздничный Фрэнк"
    assert sessions.export(123)["units"][0]["skin_name"] == "Праздничный Фрэнк"
