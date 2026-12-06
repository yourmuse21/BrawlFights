from game.ai import AIAction
from game.abilities import advance_delayed_events
from game.battle import Battle, BattleUnit, Effect
from game.session import BattleSessions


def make_session():
    manager = BattleSessions()
    session = manager.create(88117, 17, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
        {"name": "Поко", "base_health": 250, "base_attack": 22, "level": 1},
    ])
    shooter = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-стрелок 2")
    target = session.battle.get_unit(1)
    return manager, session, shooter, target


def test_robot_shooter2_is_given_both_special_abilities():
    manager, session, shooter, target = make_session()
    options = manager._enemy_special_options(session.battle, shooter)
    ability_ids = {option.ability_id for option in options if option.kind == "ability"}
    assert ability_ids == {"robot_shooter2_charge", "robot_shooter2_vulnerability"}
    target.effects["damage_taken_up"] = Effect(
        "damage_taken_up", 2, 25, shooter.unit_id, True
    )
    other_target = session.battle.get_unit(2)
    other_target.effects["damage_taken_up"] = Effect(
        "damage_taken_up", 2, 25, shooter.unit_id, True
    )
    options = manager._enemy_special_options(session.battle, shooter)
    ability_ids = {option.ability_id for option in options if option.kind == "ability"}
    assert ability_ids == {"robot_shooter2_charge"}


def test_robot_shooter2_charge_hits_target_with_distance_bonus():
    battle = Battle()
    shooter = BattleUnit(10, "Робот-стрелок 2", "enemy", 1, 110, 18)
    target = BattleUnit(1, "Шелли", "player", 25, 285, 32)
    battle.add_unit(shooter)
    battle.add_unit(target)
    battle.delayed_events.append({
        "kind": "robot_shooter2_charge", "source_id": 10,
        "target_id": 1, "side": "enemy", "remaining_rounds": 1,
        "total_rounds": 2, "skip_first_tick": True,
    })
    advance_delayed_events(battle)
    assert target.current_health == 285
    advance_delayed_events(battle)
    # Manhattan distance 8: 18 * (1 + 0.5 * 8) = 90.
    assert target.current_health == 195


def test_robot_shooter2_vulnerability_boosts_incoming_damage_for_two_rounds():
    manager, session, shooter, target = make_session()
    result = manager._start_enemy_special(session, shooter, AIAction(
        unit_id=shooter.unit_id, kind="ability", target_id=target.unit_id,
        ability_id="robot_shooter2_vulnerability",
    ))
    effect = target.effects["damage_taken_up"]
    assert effect.power == 25
    assert effect.duration == 2
    assert effect.round_based and effect.skip_first_tick
    assert result["affected_target_ids"] == [target.unit_id]

    session.battle.tick_round_effects("player")
    assert effect.duration == 2  # first phase-end is the activation phase
    assert session.battle.apply_damage(target.unit_id, 100) == 125
    session.battle.tick_round_effects("player")
    assert effect.duration == 1
    assert session.battle.apply_damage(target.unit_id, 100) == 125
    session.battle.tick_round_effects("player")
    assert "damage_taken_up" not in target.effects
    assert session.battle.apply_damage(target.unit_id, 100) == 35


def test_robot_shooter2_charge_is_cancelled_if_shooter_is_defeated():
    battle = Battle()
    shooter = BattleUnit(10, "Робот-стрелок 2", "enemy", 1, 110, 18)
    target = BattleUnit(1, "Шелли", "player", 25, 285, 32)
    battle.add_unit(shooter)
    battle.add_unit(target)
    battle.delayed_events.append({
        "kind": "robot_shooter2_charge", "source_id": 10,
        "target_id": 1, "side": "enemy", "remaining_rounds": 1,
    })
    battle.apply_damage(shooter.unit_id, 110)
    advance_delayed_events(battle)
    assert target.current_health == 285
    assert battle.delayed_events == []


def test_robot_shooter2_vulnerability_effect_survives_session_snapshot():
    manager, session, shooter, target = make_session()
    manager._start_enemy_special(session, shooter, AIAction(
        unit_id=shooter.unit_id, kind="ability", target_id=target.unit_id,
        ability_id="robot_shooter2_vulnerability",
    ))
    snapshot = manager.export(session.user_id)
    restored = manager.restore(session.user_id + 1, 17, snapshot)
    restored_target = restored.battle.get_unit(target.unit_id)
    effect = restored_target.effects["damage_taken_up"]
    assert effect.duration == 2
    assert effect.round_based and effect.skip_first_tick


def test_robot_shooter2_charge_runs_through_enemy_turn_cycle():
    manager, session, shooter, target = make_session()
    for enemy in session.battle.get_alive_units("enemy"):
        if enemy.unit_id != shooter.unit_id:
            enemy.current_health = 0
            enemy.is_alive = False

    session.turns.current_side = "enemy"
    session.ai.choose_action = lambda battle, actor, options: AIAction(
        unit_id=actor.unit_id, kind="ability", target_id=target.unit_id,
        ability_id="robot_shooter2_charge",
    )
    manager._run_enemy_phase(session)
    assert any(event["kind"] == "robot_shooter2_charge" for event in session.battle.delayed_events)
    assert target.current_health == target.max_health

    # Следующая фаза противников — второй ход зарядки; после неё выстрел срабатывает.
    session.turns.current_side = "enemy"
    session.turns.acted_unit_ids.clear()
    manager._run_enemy_phase(session)
    assert target.current_health < target.max_health
    assert not any(event["kind"] == "robot_shooter2_charge" for event in session.battle.delayed_events)


def test_robot_shooter2_vulnerability_runs_through_enemy_turn_cycle():
    manager, session, shooter, target = make_session()
    for enemy in session.battle.get_alive_units("enemy"):
        if enemy.unit_id != shooter.unit_id:
            enemy.current_health = 0
            enemy.is_alive = False

    session.turns.current_side = "enemy"
    session.ai.choose_action = lambda battle, actor, options: AIAction(
        unit_id=actor.unit_id, kind="ability", target_id=target.unit_id,
        ability_id="robot_shooter2_vulnerability",
    )
    manager._run_enemy_phase(session)
    effect = target.effects["damage_taken_up"]
    assert effect.duration == 2
    assert not effect.skip_first_tick
    assert session.battle.apply_damage(target.unit_id, 100) == 125


def test_robot_shooter2_charged_attack_obeys_robot_frontline_blocking():
    battle = Battle()
    shooter = BattleUnit(10, "Робот-стрелок 2", "enemy", 1, 110, 18)
    front = BattleUnit(1, "Фронт", "player", 16, 285, 32)
    selected_back = BattleUnit(2, "Задний боец", "player", 21, 250, 22)
    for unit in (shooter, front, selected_back):
        battle.add_unit(unit)
    battle.delayed_events.append({
        "kind": "robot_shooter2_charge", "source_id": 10,
        "target_id": 2, "side": "enemy", "remaining_rounds": 1,
        "skip_first_tick": True,
    })
    advance_delayed_events(battle)
    assert front.current_health == 285
    advance_delayed_events(battle)
    assert front.current_health < 285
    assert selected_back.current_health == 250


def test_robot_shooter2_vulnerability_can_only_target_player_fighters():
    manager, session, shooter, target = make_session()
    options = manager._enemy_special_options(session.battle, shooter)
    vulnerability = next(
        option for option in options
        if option.ability_id == "robot_shooter2_vulnerability"
    )
    player_ids = {u.unit_id for u in session.battle.get_alive_units("player") if not u.is_summon}
    enemy_ids = {u.unit_id for u in session.battle.get_alive_units("enemy")}
    assert vulnerability.target_ids
    assert set(vulnerability.target_ids) <= player_ids
    assert not (set(vulnerability.target_ids) & enemy_ids)

    # Даже если цель-робот будет передана напрямую, эффект не должен сработать.
    enemy_ally = next(u for u in session.battle.get_alive_units("enemy") if u.unit_id != shooter.unit_id)
    result = manager._start_enemy_special(session, shooter, AIAction(
        unit_id=shooter.unit_id, kind="ability", target_id=enemy_ally.unit_id,
        ability_id="robot_shooter2_vulnerability",
    ))
    assert result["skipped"] is True
    assert "damage_taken_up" not in enemy_ally.effects
