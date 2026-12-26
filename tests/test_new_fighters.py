from game.battle import Battle, BattleUnit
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


def test_byron_poison_stacks_as_separate_three_turn_effects():
    battle, byron, _, enemy = make_battle("Байрон", 175)
    execute_attack(battle, byron, enemy)
    execute_attack(battle, byron, enemy)
    effects = [e for e in enemy.effects.values() if e.name == "byron_poison"]
    assert len(effects) == 2
    assert all(e.power == 7 and e.duration == 3 for e in effects)


def test_lou_three_hits_add_three_freeze_points():
    battle, lou, _, enemy = make_battle("Лу", 225)
    result = execute_attack(battle, lou, enemy)
    assert result.damage == 27
    assert enemy.effects["lou_freeze_points"].power == 3


def test_vince_super_requires_five_moths_and_marks_targets():
    battle, vince, _, enemy = make_battle("Винс", 230)
    vince.effects["vince_moths"].power = 5
    result = create_super("Винс")(battle, vince.unit_id, None)
    assert enemy.effects["vince_mark"].power == 15
    assert enemy.effects["vince_mark"].duration == 3
    assert enemy.unit_id in result.affected_target_ids


def test_white_cloud_reflects_damage_and_consumes_one_cloud():
    battle, white, _, enemy = make_battle("Вайт", 170)
    execute_attack(battle, white, enemy)
    before = enemy.current_health
    battle.apply_attack_damage(enemy.unit_id, white.unit_id, 10)
    assert white.effects["white_clouds"].power == 0
    assert enemy.current_health == before - 28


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
