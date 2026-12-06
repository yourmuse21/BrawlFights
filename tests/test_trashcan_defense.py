from game.battle import Battle, BattleUnit, Effect
from game.session import BattleSessions
from game.ai import AIAction


def test_trashcan_robot_uses_nasty_help_on_one_ally():
    manager = BattleSessions()
    session = manager.create(9313, 13, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}
    ])
    helper = next(u for u in session.battle.get_alive_units("enemy")
                  if u.fighter_name == "Робот в мусорке")
    original_choose = session.ai.choose_action
    def choose_defense(battle, attacker, options):
        if attacker.unit_id == helper.unit_id:
            return AIAction(unit_id=attacker.unit_id, kind="defend")
        return original_choose(battle, attacker, options)
    session.ai.choose_action = choose_defense
    session.turns.current_side = "enemy"
    manager._run_enemy_phase(session)

    robots = session.battle.get_alive_units("enemy")
    helpers = [u for u in robots if u.fighter_name == "Робот в мусорке"]
    applied = [
        (helper, ally)
        for helper in helpers
        for ally in robots
        if ally.unit_id != helper.unit_id
        and f"weakness:{helper.unit_id}" in ally.effects
    ]
    assert applied
    helper, ally = applied[0]
    weakness = ally.effects[f"weakness:{helper.unit_id}"]
    shield = ally.effects[f"shield:{helper.unit_id}"]
    assert (weakness.name, weakness.power) == ("weakness", 25)
    assert (shield.name, shield.power) == ("percent_shield", 25)
    assert weakness.duration in (1, 2)
    assert shield.duration in (1, 2)


def test_nasty_help_reduces_ally_attack_by_25_percent():
    battle = Battle()
    helper = BattleUnit(101, "Робот в мусорке", "enemy", 1, 190, 18)
    ally = BattleUnit(102, "Робот-боксёр", "enemy", 2, 110, 20)
    target = BattleUnit(1, "Шелли", "player", 21, 285, 32)
    for unit in (helper, ally, target):
        battle.add_unit(unit)
    ally.effects["weakness:101"] = Effect("weakness", 2, 25, 101)
    assert battle.apply_attack_damage(102, 1, ally.attack) == 15


def test_trashcan_robot_can_attack_even_when_defense_is_available():
    manager = BattleSessions()
    session = manager.create(9314, 13, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}
    ])
    helper = next(u for u in session.battle.get_alive_units("enemy")
                  if u.fighter_name == "Робот в мусорке")
    # Сначала применяем Z, чтобы на следующем ходу защита была снова доступна
    # только после окончания её эффектов; затем проверяем обычную атаку.
    original_choose = session.ai.choose_action
    def choose_defense(battle, attacker, options):
        if attacker.unit_id == helper.unit_id:
            return AIAction(unit_id=attacker.unit_id, kind="defend")
        return original_choose(battle, attacker, options)
    session.ai.choose_action = choose_defense
    session.turns.current_side = "enemy"
    manager._run_enemy_phase(session)
    assert "nasty_help_cooldown" in helper.effects

    observed = []
    def choose_attack(battle, attacker, options):
        if attacker.unit_id == helper.unit_id:
            observed.append({option.kind for option in options})
            return AIAction(unit_id=attacker.unit_id, kind="attack", target_id=1, attack_type="normal")
        return original_choose(battle, attacker, options)
    session.ai.choose_action = choose_attack
    session.turns.current_side = "enemy"
    session.turns.acted_unit_ids.clear()
    manager._run_enemy_phase(session)
    assert observed and "defend" not in observed[0]
    assert session.last_action["kind"] in {"attack", "defend", "ability"}


def test_trashcan_robot_has_attack_and_defense_as_random_options():
    manager = BattleSessions()
    session = manager.create(9315, 13, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}
    ])
    helper = next(u for u in session.battle.get_alive_units("enemy")
                  if u.fighter_name == "Робот в мусорке")
    seen = []
    original_choose = session.ai.choose_action
    def record_options(battle, attacker, options):
        if attacker.unit_id == helper.unit_id:
            seen.append({option.kind for option in options})
            return AIAction(unit_id=attacker.unit_id, kind="attack", target_id=1, attack_type="normal")
        return original_choose(battle, attacker, options)
    session.ai.choose_action = record_options
    session.turns.current_side = "enemy"
    manager._run_enemy_phase(session)
    assert seen and seen[0] == {"attack", "defend"}
