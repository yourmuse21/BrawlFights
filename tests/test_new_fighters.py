from game.battle import Battle, BattleUnit, Effect
from game.new_fighters import execute_attack, execute_defense, create_super, tick_new_round_effects


def make_battle(name, hp=200, attack=20):
    battle = Battle()
    actor = BattleUnit(1, name, "player", 21, hp, attack)
    enemy = BattleUnit(101, "Dummy", "enemy", 5, 500, 0)
    ally = BattleUnit(2, "Ally", "player", 22, 100, 20)
    battle.add_unit(actor)
    battle.add_unit(ally)
    battle.add_unit(enemy)
    return battle, actor, ally, enemy


def test_byron_attack_deals_immediate_damage_then_two_poison_ticks():
    battle, byron, _, enemy = make_battle("Байрон", 175)
    before = enemy.current_health

    result = execute_attack(battle, byron, enemy)
    assert result.damage == 7
    assert enemy.current_health == before - 7

    effect = next(e for e in enemy.effects.values() if e.name == "byron_poison")
    assert effect.power == 7
    assert effect.duration == 2

    battle.tick_effects(enemy.unit_id)
    assert enemy.current_health == before - 14
    assert effect.duration == 1

    battle.tick_effects(enemy.unit_id)
    assert enemy.current_health == before - 21
    assert not any(e.name == "byron_poison" for e in enemy.effects.values())

    battle.tick_effects(enemy.unit_id)
    assert enemy.current_health == before - 21


def test_byron_defense_heals_immediately_and_for_two_following_turns():
    battle, byron, ally, _ = make_battle("Байрон", 175)
    ally.current_health = 50

    result = execute_defense(battle, byron.unit_id, ally.unit_id)
    assert result.damage == -7
    assert ally.current_health == 57

    effect = next(e for e in ally.effects.values() if e.name == "byron_heal")
    assert effect.power == 7
    assert effect.duration == 2

    # Завершение действий союзника не должно запускать HoT.
    battle.tick_effects(ally.unit_id)
    assert ally.current_health == 57
    assert effect.duration == 2

    # Первый следующий ход игрока: ровно одно лечение.
    battle.tick_round_effects("player")
    assert ally.current_health == 64
    assert effect.duration == 1

    # После действий союзника эффект не тикает повторно в том же ходу.
    battle.tick_effects(ally.unit_id)
    assert ally.current_health == 64
    assert effect.duration == 1

    # Второй следующий ход игрока: последнее лечение.
    battle.tick_round_effects("player")
    assert ally.current_health == 71
    assert not any(e.name == "byron_heal" for e in ally.effects.values())

    battle.tick_round_effects("player")
    assert ally.current_health == 71


def test_icy_absorbing_shield_has_no_timer_and_decays_at_player_turn_start():
    from game.effect_display import format_effect_status

    battle, icy, ally, _ = make_battle("Айси", 190)
    execute_defense(battle, icy.unit_id, ally.unit_id)
    shield = ally.effects["icy_shield"]

    status = format_effect_status(shield)
    assert "(15/15)" in status
    assert "ход" not in status

    # Щит теряет четверть максимальной прочности в начале фазы игрока.
    battle.tick_round_effects("player")
    assert shield.power == 11
    battle.tick_round_effects("player")
    assert shield.power == 7
    battle.tick_round_effects("player")
    assert shield.power == 3
    battle.tick_round_effects("player")
    assert "icy_shield" not in ally.effects


def test_lou_three_hits_add_three_freeze_points():
    battle, lou, _, enemy = make_battle("Лу", 225)
    result = execute_attack(battle, lou, enemy)
    assert result.damage == 27
    assert enemy.effects["freeze_points"].power == 3


def test_freeze_points_are_shared_between_lou_icy_and_sky():
    from game.new_fighters import _freeze

    battle = Battle()
    lou = BattleUnit(1, "Лу", "player", 21, 225, 20)
    lou2 = BattleUnit(4, "Лу", "player", 24, 225, 20)
    icy = BattleUnit(2, "Айси", "player", 22, 190, 20)
    sky = BattleUnit(3, "Скай", "player", 23, 200, 20)
    enemy = BattleUnit(101, "Dummy", "enemy", 5, 500, 0)
    for unit in (lou, lou2, icy, sky, enemy):
        battle.add_unit(unit)

    _freeze(battle, lou, enemy, 3)
    _freeze(battle, lou2, enemy, 1)
    _freeze(battle, icy, enemy, 2)
    _freeze(battle, sky, enemy, 1)

    assert enemy.effects["freeze_points"].power == 7
    _freeze(battle, icy, enemy, 1)
    assert "freeze_points" not in enemy.effects
    assert enemy.effects["stun"].source_id == icy.unit_id


def test_legacy_lou_freeze_progress_migrates_into_shared_freeze_counter():
    from game.new_fighters import _freeze

    battle, lou, _, enemy = make_battle("Лу", 225)
    enemy.effects["lou_freeze_points"] = Effect("freeze_points", 99, 4, lou.unit_id)
    _freeze(battle, lou, enemy, 2)

    assert "lou_freeze_points" not in enemy.effects
    assert enemy.effects["freeze_points"].power == 6


def test_shared_freeze_counter_decays_and_removes_itself():
    from game.new_fighters import tick_new_effects

    battle, lou, _, enemy = make_battle("Лу", 225)
    enemy.effects["freeze_points"] = Effect("freeze_points", 99, 1, lou.unit_id)
    tick_new_effects(battle, enemy)
    assert "freeze_points" in enemy.effects
    tick_new_effects(battle, enemy)
    assert "freeze_points" not in enemy.effects


def test_lou_ice_block_stun_expires_with_its_shield():
    from game.abilities import advance_delayed_events

    battle, lou, ally, _ = make_battle("Лу", 225)
    execute_defense(battle, lou.unit_id, ally.unit_id)
    advance_delayed_events(battle, side="player")

    assert "stun" in ally.effects
    assert "lou_ice_block_shield" in ally.effects

    battle.tick_round_effects("player")
    assert "stun" in ally.effects
    battle.tick_round_effects("player")

    assert "lou_ice_block_shield" not in ally.effects
    assert "stun" not in ally.effects


def test_vince_starts_with_one_moth_and_gains_one_at_each_player_turn_start():
    battle, vince, _, _ = make_battle("Винс", 230)
    moths = vince.effects["vince_moths"]
    assert moths.power == 1

    # Переход через фазу врагов сам по себе не должен давать мотылька.
    battle.tick_round_effects("enemy")
    assert moths.power == 1

    # Новый ход игрока начинается после вражеской фазы.
    battle.tick_round_effects("player")
    assert moths.power == 2
    battle.tick_round_effects("player")
    assert moths.power == 3


def test_vince_super_requires_five_moths_and_marks_targets():
    battle, vince, _, enemy = make_battle("Винс", 230)
    vince.effects["vince_moths"].power = 5
    result = create_super("Винс")(battle, vince.unit_id, None)
    assert enemy.effects["vince_mark"].power == 15
    assert enemy.effects["vince_mark"].duration == 3
    assert enemy.unit_id in result.affected_target_ids
    assert vince.effects["vince_moths"].power == 5  # Супер не расходует мотыльков.


def test_white_cloud_reflects_damage_and_consumes_one_cloud():
    battle, white, _, enemy = make_battle("Вайт", 170)
    execute_attack(battle, white, enemy)
    before = enemy.current_health
    battle.apply_attack_damage(enemy.unit_id, white.unit_id, 10)
    assert "white_clouds" not in white.effects
    assert enemy.current_health == before - 28


def test_volt_defense_on_white_adds_cloud_without_dealing_damage():
    battle, volt, white, enemy = make_battle("Вольт", 240)
    white.fighter_name = "Вайт"
    white.effects["white_clouds"] = Effect("white_clouds", 999, 1, white.unit_id)
    enemy_before = enemy.current_health

    result = execute_defense(battle, volt.unit_id, white.unit_id)

    assert result.damage == 0
    assert result.affected_target_ids == (white.unit_id,)
    assert white.effects["white_clouds"].power == 2
    assert enemy.current_health == enemy_before


def test_icy_turret_is_summoned_with_55_hp():
    battle, icy, _, _ = make_battle("Айси", 190)
    create_super("Айси")(battle, icy.unit_id, None)
    turret = next(u for u in battle.get_alive_units() if u.fighter_name == "Снежная турель")
    assert turret.is_summon
    assert turret.max_health == 55


def test_white_defense_heals_55_percent_of_missing_health_and_shields():
    battle, white, ally, _ = make_battle("Вайт", 170)
    ally.current_health = 50
    execute_defense(battle, white.unit_id, ally.unit_id)
    assert ally.current_health == 77
    assert ally.effects["percent_shield"].power == 10
    assert ally.effects["percent_shield"].duration == 2


def test_chester_attack_cycles_one_to_four_bells():
    battle, chester, _, enemy = make_battle("Честер", 195)
    results = [execute_attack(battle, chester, enemy) for _ in range(4)]
    assert [r.damage for r in results] == [10, 20, 30, 40]
    assert chester.effects["chester_bells"].power == 1


def test_volt_super_levels_up_and_stops_at_four():
    battle, volt, _, _ = make_battle("Вольт", 240)
    super_ = create_super("Вольт")
    for _ in range(5): super_(battle, volt.unit_id, None)
    assert volt.effects["volt_level"].power == 4


def test_spike_super_heals_eight_per_enemy_hit():
    battle, spike, _, enemy = make_battle("Спайк", 230)
    spike.current_health = 200
    result = create_super("Спайк")(battle, spike.unit_id, None)
    assert result.damage == 20
    assert spike.current_health == 208


def test_nadjiya_snakes_poison_at_start_of_next_player_turn_and_then_disappear():
    battle, nadjiya, _, enemy = make_battle("Наджия", 235)
    create_super("Наджия")(battle, nadjiya.unit_id, None)
    snakes = [u for u in battle.get_alive_units() if u.fighter_name == "Змея Наджии"]
    assert len(snakes) == 3
    assert all(u.max_health == 8 for u in snakes)

    # В начале вражеской фазы змеи ещё ждут и не отравляют противников.
    tick_new_round_effects(battle, "enemy")
    assert len([u for u in battle.get_alive_units() if u.fighter_name == "Змея Наджии"]) == 3
    assert not any(e.name == "nadjiya_poison" for e in enemy.effects.values())

    # После завершения вражеского хода яд срабатывает в начале нашей фазы.
    tick_new_round_effects(battle, "player")
    assert not [u for u in battle.get_alive_units() if u.fighter_name == "Змея Наджии"]
    assert len([e for e in enemy.effects.values() if e.name == "nadjiya_poison"]) == 3


def test_nadjiya_super_spawns_in_front_of_her_without_vase():
    battle, nadjiya, _, _ = make_battle("Наджия", 235)
    create_super("Наджия")(battle, nadjiya.unit_id, 999)
    snakes = [u for u in battle.get_alive_units() if u.fighter_name == "Змея Наджии"]
    assert len(snakes) == 3
    front_position = 16  # клетка непосредственно перед Наджией на позиции 21
    assert all(
        abs((u.position - 1) // 5 - (front_position - 1) // 5)
        + abs((u.position - 1) % 5 - (front_position - 1) % 5) <= 1
        for u in snakes
    )


def test_nadjiya_super_spawns_near_last_vase_impact_position():
    battle, nadjiya, _, vase_target = make_battle("Наджия", 235)
    vase_position = vase_target.position
    execute_attack(battle, nadjiya, vase_target)
    create_super("Наджия")(battle, nadjiya.unit_id, None)
    snakes = [u for u in battle.get_alive_units() if u.fighter_name == "Змея Наджии"]
    assert len(snakes) == 3
    assert all(
        abs((u.position - 1) // 5 - (vase_position - 1) // 5)
        + abs((u.position - 1) % 5 - (vase_position - 1) % 5) <= 1
        for u in snakes
    )


def test_nadjiya_vase_uses_selected_secondary_snake_target():
    battle, nadjiya, _, vase_target = make_battle("Наджия", 235)
    second = BattleUnit(102, "Second", "enemy", 4, 200, 0)
    battle.add_unit(second)
    execute_attack(battle, nadjiya, vase_target, second.unit_id)
    assert any(e.name == "nadjiya_poison" and e.power == 4 for e in second.effects.values())
    assert not any(e.name == "nadjiya_poison" for e in vase_target.effects.values())


def test_chester_joker_can_apply_damage_bonus_to_selected_ally(monkeypatch):
    battle, chester, ally, enemy = make_battle("Честер", 195)
    monkeypatch.setattr("game.new_fighters.random.randrange", lambda _: 1)
    result = execute_defense(battle, chester.unit_id, ally.unit_id)
    assert ally.effects["chester_flat_damage"].power == 20
    assert "chester_flat_damage" not in chester.effects
    assert result.description == "Джокер: +20% к урону следующей атаки бойца Ally"
    assert battle.apply_attack_damage(ally.unit_id, enemy.unit_id, 10) == 30


def test_chester_joker_heals_selected_ally_and_reports_amount(monkeypatch):
    battle, chester, ally, _ = make_battle("Честер", 195)
    ally.current_health = 50
    monkeypatch.setattr("game.new_fighters.random.randrange", lambda _: 0)
    result = execute_defense(battle, chester.unit_id, ally.unit_id)
    assert ally.current_health == 75
    assert result.damage == -25
    assert result.description == "Джокер: Ally восстановил 25 HP"


def test_chester_joker_damage_is_applied_to_selected_ally(monkeypatch):
    battle, chester, ally, _ = make_battle("Честер", 195)
    monkeypatch.setattr("game.new_fighters.random.randrange", lambda _: 4)
    result = execute_defense(battle, chester.unit_id, ally.unit_id)
    assert chester.current_health == 195
    assert ally.current_health == 75
    assert result.affected_target_ids == (ally.unit_id,)
    assert result.description == "Джокер: Ally получил 25 урона"


def test_chester_joker_moves_selected_ally_toward_nearest_enemy(monkeypatch):
    battle, chester, ally, enemy = make_battle("Честер", 195)
    chester_position = chester.position
    ally_position = ally.position
    monkeypatch.setattr("game.new_fighters.random.randrange", lambda _: 2)

    result = execute_defense(battle, chester.unit_id, ally.unit_id)

    assert chester.position == chester_position
    assert ally.position != ally_position
    assert result.affected_target_ids == (ally.unit_id,)
    assert result.description == "Джокер: Ally сделал шаг к ближайшему врагу"



def test_lou_ice_block_resolves_on_the_tick_that_completes_two_of_two():
    from game.abilities import advance_delayed_events
    battle, lou, ally, _ = make_battle("Лу", 225)
    execute_defense(battle, lou.unit_id, ally.unit_id)

    event = next(e for e in battle.delayed_events if e["kind"] == "lou_ice_block_charge")
    assert event["remaining_rounds"] == 1
    assert event["total_rounds"] == 2

    resolved = advance_delayed_events(battle, side="player")

    assert not battle.delayed_events
    assert ally.effects["lou_ice_block_shield"].power == 100
    assert any(item.get("charge_name") == "Ледышки" for item in resolved)


def test_icy_shield_starts_at_15_and_stacks_current_and_maximum():
    from game.effect_display import format_effect_status

    battle, icy, ally, _ = make_battle("Айси", 190)
    execute_defense(battle, icy.unit_id, ally.unit_id)

    shield = ally.effects["icy_shield"]
    assert shield.power == 15
    assert shield.max_power == 15
    assert "(15/15)" in format_effect_status(shield)

    # После потери 12 единиц прочности повторное наложение добавляет
    # 16 к текущей и максимальной прочности: 3/15 -> 19/31.
    shield.power = 3
    execute_defense(battle, icy.unit_id, ally.unit_id)
    shield = ally.effects["icy_shield"]
    assert shield.power == 19
    assert shield.max_power == 31
    assert "(19/31)" in format_effect_status(shield)


def test_icy_turret_uses_standard_snowman_emoji():
    from interface.premium_emoji import fighter_emoji

    assert fighter_emoji("Снежная турель") == "⛄"


def test_icy_turret_hits_last_enemy_attacker_at_start_of_player_turn():
    battle, icy, _, first_enemy = make_battle("Айси", 190)
    last_attacker = BattleUnit(102, "Last attacker", "enemy", 4, 500, 20)
    battle.add_unit(last_attacker)
    create_super("Айси")(battle, icy.unit_id, None)
    turret = next(u for u in battle.get_alive_units() if u.fighter_name == "Снежная турель")

    first_before = first_enemy.current_health
    attacker_before = last_attacker.current_health
    battle.apply_attack_damage(last_attacker.unit_id, icy.unit_id, 10)

    # Вражеская фаза не должна запускать турель.
    tick_new_round_effects(battle, "enemy")
    assert last_attacker.current_health == attacker_before

    # После завершения вражеской фазы турель стреляет в последнего нападавшего.
    action = battle.tick_round_effects("player")
    assert last_attacker.current_health == attacker_before - 14
    assert first_enemy.current_health == first_before
    assert turret.is_alive
    assert action is not None
    assert action["unit_id"] == turret.unit_id
    assert action["kind"] == "attack"
    assert action["turret_attack"] is True
    assert action["damage"] == 14
