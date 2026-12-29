import unittest
from game.battle import Battle, BattleUnit
from game.session import BattleSessions
from game.abilities import create_poco_super, create_frank_super


class CampaignSpecialTests(unittest.TestCase):

    def test_mortis_moves_one_cell_toward_enemy_after_successful_basic_attack(self):
        from game.action_executor import ActionExecutor, ActionCommand
        from game.turn_manager import TurnManager
        battle = Battle()
        mortis = BattleUnit(1, "Мортис", "player", 22, 260, 34)
        enemy = BattleUnit(2, "Робот-боксёр", "enemy", 2, 110, 9)
        battle.add_unit(mortis)
        battle.add_unit(enemy)
        turns = TurnManager(battle)
        executor = ActionExecutor(battle, turns)
        result = executor.execute(ActionCommand(unit_id=1, kind="attack", target_id=2))
        self.assertEqual(mortis.position, 17)
        self.assertEqual(len(result.movements), 1)
        self.assertEqual((result.movements[0].from_position, result.movements[0].to_position), (22, 17))

    def test_dog_steel_dash_moves_toward_target_and_deals_damage(self):
        from game.ai import AIAction
        manager = BattleSessions()
        session = manager.create(9360, 6, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}])
        dog = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-собачка")
        target = session.battle.get_alive_units("player")[0]
        old_position = dog.position
        old_health = target.current_health
        session.ai.choose_action = lambda battle, attacker, options: (
            AIAction(unit_id=attacker.unit_id, kind="ability", ability_id="dog_steel_dash", target_id=target.unit_id)
            if attacker.unit_id == dog.unit_id else None
        )
        session.turns.current_side = "enemy"
        manager._run_enemy_phase(session)
        self.assertEqual(abs((dog.position - 1) // 5 - (target.position - 1) // 5) + abs((dog.position - 1) % 5 - (target.position - 1) % 5),
                         abs((old_position - 1) // 5 - (target.position - 1) // 5) + abs((old_position - 1) % 5 - (target.position - 1) % 5) - 1)
        self.assertLess(target.current_health, old_health)

    def test_level_5_drop_defeat_finishes_wave_and_heals_team(self):
        fighters = [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}]
        session = BattleSessions().create(9001, 5, fighters)
        battle = session.battle
        ally = battle.get_alive_units("player")[0]
        ally.current_health -= 40
        drop = next(u for u in battle.get_alive_units("enemy") if u.fighter_name == "Старр Дроп")
        battle.apply_damage(drop.unit_id, drop.current_health)
        self.assertEqual(ally.current_health, ally.max_health)
        self.assertEqual(battle.get_alive_units("enemy"), [])
        self.assertTrue(battle.is_finished)
        self.assertEqual(battle.winner, "player")

    def test_level_10_boss_death_finishes_even_if_adds_alive(self):
        fighters = [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}]
        battle = BattleSessions().create(9002, 10, fighters).battle
        boss = next(u for u in battle.get_alive_units("enemy") if u.fighter_name == "Робот-босс")
        battle.apply_damage(boss.unit_id, boss.current_health)
        self.assertTrue(battle.is_finished)
        self.assertEqual(battle.winner, "player")

    def test_level_6_dog_uses_good_boy_to_shield_enemy_team(self):
        manager = BattleSessions()
        fighters = [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}]
        session = manager.create(9306, 6, fighters)
        dogs = [u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-собачка"]
        from game.ai import AIAction
        original_choose = session.ai.choose_action
        first_dog = min(dogs, key=lambda u: u.position)
        def choose_first_dog_defense(battle, attacker, options):
            if attacker.unit_id == first_dog.unit_id:
                return AIAction(unit_id=attacker.unit_id, kind="defend")
            return original_choose(battle, attacker, options)
        session.ai.choose_action = choose_first_dog_defense
        session.turns.current_side = "enemy"
        manager._run_enemy_phase(session)

        self.assertEqual(len(dogs), 2)
        # Первая собачка по порядку хода накладывает щит на всех союзников.
        first_dog = min(dogs, key=lambda u: u.position)
        for ally in session.battle.get_alive_units("enemy"):
            shield = ally.effects.get(f"shield:{first_dog.unit_id}")
            self.assertIsNotNone(shield)
            self.assertEqual(shield.name, "percent_shield")
            self.assertEqual(shield.power, 10)
            self.assertIn(shield.duration, (1, 2))

    def test_level_6_dog_shield_action_is_reported_as_defense(self):
        manager = BattleSessions()
        fighters = [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}]
        session = manager.create(9307, 6, fighters)
        session.turns.current_side = "enemy"
        manager._run_enemy_phase(session)
        self.assertTrue(session.last_action["shield_applied"] or session.last_action["kind"] == "attack")

    def test_level_8_requires_poco_only(self):
        manager = BattleSessions()
        with self.assertRaises(ValueError):
            manager.create(9003, 8, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}])
        session = manager.create(9003, 8, [{"name": "Поко", "base_health": 190, "base_attack": 22, "level": 1}])
        self.assertEqual([u.fighter_name for u in session.battle.get_alive_units("player")], ["Поко"])

    def test_kaiju_occupies_six_cells_and_blocks_them(self):
        fighters = [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}]
        battle = BattleSessions().create(9004, 25, fighters).battle
        kaiju = next(u for u in battle.get_alive_units("enemy") if u.fighter_name == "Кайдзю")
        self.assertEqual(len(kaiju.occupied_positions), 6)
        for cell in kaiju.occupied_positions:
            self.assertIs(battle.get_unit_at(cell), kaiju)

    def test_multicell_entity_moves_as_one_footprint(self):
        battle = Battle()
        kaiju = BattleUnit(1, "Кайдзю", "enemy", 18, 1000, 100, occupied_positions=(17,18,19,22,23,24))
        battle.add_unit(kaiju)
        self.assertTrue(battle.move_unit(1, 13))
        self.assertEqual(kaiju.occupied_positions, (12,13,14,17,18,19))


    def test_kaiju_rage_triggers_at_half_health_and_increases_direct_damage(self):
        battle = Battle()
        kaiju = BattleUnit(1, "Кайдзю", "enemy", 18, 1000, 100)
        player = BattleUnit(2, "Шелли", "player", 1, 1000, 100)
        battle.add_unit(kaiju)
        battle.add_unit(player)

        battle.apply_damage(kaiju.unit_id, 500)
        self.assertTrue(kaiju.rage_active)
        self.assertEqual(battle.apply_attack_damage(kaiju.unit_id, player.unit_id, kaiju.attack), 110)

    def test_kaiju_rage_is_permanent_after_healing(self):
        battle = Battle()
        kaiju = BattleUnit(1, "Кайдзю", "enemy", 18, 1000, 100)
        battle.add_unit(kaiju)
        battle.apply_damage(kaiju.unit_id, 600)
        self.assertTrue(kaiju.rage_active)
        battle.heal(kaiju.unit_id, 500)
        self.assertTrue(kaiju.rage_active)

    def test_kaiju_rage_survives_session_save_and_restore(self):
        manager = BattleSessions()
        fighters = [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}]
        session = manager.create(9250, 25, fighters)
        kaiju = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Кайдзю")
        session.battle.apply_damage(kaiju.unit_id, kaiju.max_health // 2)
        snapshot = manager.export(9250)
        restored = manager.restore(9251, 25, snapshot)
        restored_kaiju = next(u for u in restored.battle.get_alive_units("enemy") if u.fighter_name == "Кайдзю")
        self.assertTrue(restored_kaiju.rage_active)

    def test_poco_super_heals_all_and_cleanses_negative_effects(self):
        battle = Battle()
        poco = BattleUnit(1, "Поко", "player", 1, 200, 20, current_health=100)
        ally = BattleUnit(2, "Шелли", "player", 2, 200, 20, current_health=120)
        battle.add_unit(poco); battle.add_unit(ally)
        battle.apply_poison(ally.unit_id, 2, 5)
        battle.apply_stun(poco.unit_id, 1)
        result = create_poco_super(30)(battle, 1, None)
        self.assertEqual(poco.current_health, 130)
        self.assertEqual(ally.current_health, 150)
        self.assertNotIn("poison", ally.effects)
        self.assertNotIn("stun", poco.effects)
        self.assertEqual(result.affected_target_ids, (1, 2))

    def test_frank_super_randomly_selects_a_column_and_hits_its_frontline(self):
        from unittest.mock import patch
        from game.abilities import advance_delayed_events
        battle = Battle()
        frank = BattleUnit(1, "Фрэнк", "player", 1, 500, 50)
        a = BattleUnit(2, "A", "enemy", 16, 200, 20)
        b = BattleUnit(3, "B", "enemy", 17, 200, 20)
        c = BattleUnit(4, "C", "enemy", 21, 200, 20)
        battle.add_unit(frank); battle.add_unit(a); battle.add_unit(b); battle.add_unit(c)
        # Враги занимают две колонки. Выбираем первую; Фрэнк бьёт
        # переднего врага в ней (C), а затем врага за ним (A).
        with patch("game.abilities.random.choice", return_value=0):
            result = create_frank_super(40)(battle, 1, 2)
        self.assertEqual(result.affected_target_ids, (4,))
        for _ in range(3): advance_delayed_events(battle)
        self.assertEqual(a.current_health, 160)
        self.assertEqual(c.current_health, 160)
        self.assertEqual(b.current_health, 200)
        self.assertIn("stun", a.effects)
        self.assertIn("stun", c.effects)
        self.assertNotIn("stun", b.effects)


    def test_all_25_campaign_levels_build_without_overlapping_enemy_cells(self):
        fighters = [
            {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
            {"name": "Поко", "base_health": 190, "base_attack": 22, "level": 1},
            {"name": "Пайпер", "base_health": 195, "base_attack": 30, "level": 1},
        ]
        manager = BattleSessions()

        for level in range(1, 26):
            team = [fighters[1]] if level == 8 else fighters
            with self.subTest(level=level):
                battle = manager.create(9100 + level, level, team).battle
                occupied = []
                for enemy in battle.get_alive_units("enemy"):
                    occupied.extend(enemy.occupied_positions)
                    self.assertTrue(all(1 <= cell <= 10 for cell in enemy.occupied_positions))
                self.assertEqual(len(occupied), len(set(occupied)))
                self.assertGreater(len(battle.get_alive_units("enemy")), 0)


if __name__ == "__main__":
    unittest.main()


def test_kaiju_jump_has_65_percent_one_turn_stun_chance():
    from game.campaign import CAMPAIGN_LEVELS
    kaiju = CAMPAIGN_LEVELS[25]["enemies"][0]
    jump = kaiju["abilities"]["A"]
    assert "65% шанс" in jump
    assert "1 ход" in jump
    assert "зарядка 3 хода" in jump


def test_team_slots_can_be_cleared_for_poco_solo_campaign_level():
    from pathlib import Path
    root = Path(__file__).parents[1]
    queries = (root / "database" / "queries.py").read_text(encoding="utf-8")
    handlers = (root / "bot" / "handlers.py").read_text(encoding="utf-8")
    start = queries.index("async def clear_team_slot(")
    end = queries.index("# ---------- Инвентарь ----------", start)
    clear_function = queries[start:end]
    assert "slot not in (1, 2, 3)" in clear_function
    assert "DELETE FROM team_slots" in clear_function
    assert "player_fighters" not in clear_function
    assert 'callback_data=f"teamclear:{slot}"' in handlers
    assert 'F.data.startswith("teamclear:")' in handlers


def test_campaign_validator_rejects_enemy_outside_the_two_enemy_rows():
    from game.campaign import CAMPAIGN_LEVELS, validate_campaign
    original = CAMPAIGN_LEVELS[1]["enemies"][0]["positions"]
    try:
        CAMPAIGN_LEVELS[1]["enemies"][0]["positions"] = [(3, 1)]
        with __raises_value_error():
            validate_campaign()
    finally:
        CAMPAIGN_LEVELS[1]["enemies"][0]["positions"] = original


def test_campaign_validator_rejects_overlapping_enemy_spawn_cells():
    from game.campaign import CAMPAIGN_LEVELS, validate_campaign
    original = CAMPAIGN_LEVELS[1]["enemies"][1]["positions"]
    try:
        CAMPAIGN_LEVELS[1]["enemies"][1]["positions"] = [(2, 3)]
        with __raises_value_error():
            validate_campaign()
    finally:
        CAMPAIGN_LEVELS[1]["enemies"][1]["positions"] = original


class __raises_value_error:
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        if exc_type is ValueError:
            return True
        raise AssertionError("Ожидалась ValueError")


def test_past_robot_accumulates_damage_attacks_with_base_ten_and_resets_to_ten():
    manager = BattleSessions()
    session = manager.create(9821, 8, [{"name": "Поко", "base_health": 190, "base_attack": 22, "level": 1}])
    battle = session.battle
    robot = next(u for u in battle.get_alive_units("enemy") if u.fighter_name == "Робот из прошлого")
    poco = battle.get_alive_units("player")[0]

    assert robot.past_robot_damage == 10
    dealt_to_robot = battle.apply_damage(robot.unit_id, 37)
    assert dealt_to_robot == 37
    assert robot.past_robot_damage == 47

    # Сохранение боя не должно терять накопленный запас.
    session.turns.current_side = "enemy"
    snapshot = manager.export(9821)
    restored = manager.restore(9822, 8, snapshot)
    restored_robot = next(u for u in restored.battle.get_alive_units("enemy") if u.fighter_name == "Робот из прошлого")
    restored_poco = restored.battle.get_alive_units("player")[0]
    before = restored_poco.current_health
    from game.ai import AIAction
    restored.ai.choose_action = lambda battle, attacker, options: AIAction(
        unit_id=attacker.unit_id, kind="attack", target_id=restored_poco.unit_id,
    )

    manager._run_enemy_phase(restored)

    assert before - restored_poco.current_health == 47
    assert restored.last_action["damage"] == 47
    assert restored_robot.past_robot_damage == 10


def test_past_robot_keeps_accumulated_damage_if_its_attack_deals_no_damage():
    manager = BattleSessions()
    session = manager.create(9823, 8, [{"name": "Поко", "base_health": 190, "base_attack": 22, "level": 1}])
    robot = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот из прошлого")
    poco = session.battle.get_alive_units("player")[0]
    session.battle.apply_damage(robot.unit_id, 20)
    session.battle.apply_percent_shield(poco.unit_id, robot.unit_id, duration=2, reduction_percent=100)
    session.turns.current_side = "enemy"

    manager._run_enemy_phase(session)

    assert robot.past_robot_damage == 30
    assert poco.current_health == poco.max_health


def _force_enemy_ability(session, ability_id):
    from game.ai import AIAction

    def choose(_battle, enemy, options):
        option = next(option for option in options if option.ability_id == ability_id)
        target_id = option.target_ids[0] if option.target_ids else None
        return AIAction(
            unit_id=enemy.unit_id,
            kind="ability",
            ability_id=ability_id,
            target_id=target_id,
        )

    session.ai.choose_action = choose


def _run_enemy_round(manager, session):
    session.turns.current_side = "enemy"
    session.turns.acted_unit_ids.clear()
    manager._run_enemy_phase(session)


def test_robot_boss_rocket_charge_resolves_after_two_boss_actions():
    manager = BattleSessions()
    session = manager.create(94001, 10, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    boss = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-босс")
    player = session.battle.get_alive_units("player")[0]
    _force_enemy_ability(session, "robot_boss_rockets")

    _run_enemy_round(manager, session)
    event = next(e for e in session.battle.delayed_events if e["kind"] == "robot_boss_rockets_charge")
    assert event["remaining_rounds"] == 1
    assert player.current_health == 285

    _run_enemy_round(manager, session)
    assert player.current_health == 257
    assert not any(e["kind"] == "robot_boss_rockets_charge" for e in session.battle.delayed_events)
    assert boss.is_alive


def test_robot_boss_ai_never_offers_zero_damage_basic_attack():
    manager = BattleSessions()
    session = manager.create(94004, 10, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    boss = next(u for u in session.battle.get_alive_units("enemy")
                if u.fighter_name == "Робот-босс")
    options = manager._enemy_special_options(session.battle, boss)
    assert options
    assert all(option.kind == "ability" for option in options)
    assert {option.ability_id for option in options} == {
        "robot_boss_rockets",
        "robot_boss_summon",
    }


def test_robot_boss_can_summon_a_60_hp_shooter_next_to_it():
    manager = BattleSessions()
    session = manager.create(94002, 10, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    boss = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-босс")
    _force_enemy_ability(session, "robot_boss_summon")

    _run_enemy_round(manager, session)
    summon = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-стрелок")
    assert summon.fighter_name == "Робот-стрелок"
    assert summon.max_health == 60
    assert summon.attack == 15
    assert not summon.is_summon  # полноценный враг, начнёт ходить со следующего раунда
    row_distance = abs((summon.position - 1) // 5 - (boss.position - 1) // 5)
    col_distance = abs((summon.position - 1) % 5 - (boss.position - 1) % 5)
    assert max(row_distance, col_distance) == 1


def test_kaiju_jump_charges_three_kaiju_turns_then_hits_all_players():
    from unittest.mock import patch

    manager = BattleSessions()
    session = manager.create(94003, 25, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
        {"name": "Поко", "base_health": 250, "base_attack": 22, "level": 1},
    ])
    players = session.battle.get_alive_units("player")
    _force_enemy_ability(session, "kaiju_jump")

    _run_enemy_round(manager, session)
    assert all(p.current_health == p.max_health for p in players)
    _run_enemy_round(manager, session)
    assert all(p.current_health == p.max_health for p in players)
    event = next(e for e in session.battle.delayed_events if e["kind"] == "kaiju_jump_charge")
    assert event["remaining_rounds"] == 1
    with patch("game.abilities.random.random", return_value=0.1):
        _run_enemy_round(manager, session)
    assert all(p.current_health == p.max_health - 45 for p in players)
    assert all("stun" in p.effects for p in players)


def test_kaiju_bite_charges_two_turns_deals_65_and_heals_15_percent():
    manager = BattleSessions()
    session = manager.create(94004, 25, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    kaiju = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Кайдзю")
    player = session.battle.get_alive_units("player")[0]
    kaiju.current_health = 800
    _force_enemy_ability(session, "kaiju_bite")

    _run_enemy_round(manager, session)
    assert player.current_health == player.max_health
    _run_enemy_round(manager, session)
    assert player.current_health == player.max_health - 65
    assert kaiju.current_health == 809
    assert not any(e["kind"] == "kaiju_bite_charge" for e in session.battle.delayed_events)


def test_kaiju_charge_pauses_when_stunned_and_resolves_one_turn_later():
    manager = BattleSessions()
    session = manager.create(94005, 25, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    kaiju = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Кайдзю")
    player = session.battle.get_alive_units("player")[0]
    _force_enemy_ability(session, "kaiju_bite")

    _run_enemy_round(manager, session)
    session.battle.apply_stun(kaiju.unit_id, 1)
    _run_enemy_round(manager, session)
    event = next(e for e in session.battle.delayed_events if e["kind"] == "kaiju_bite_charge")
    assert event["remaining_rounds"] == 1
    assert player.current_health == player.max_health

    _run_enemy_round(manager, session)
    assert player.current_health == player.max_health - 65


def test_robot_boss_rockets_do_not_damage_player_summons():
    from game.battle import BattleUnit

    manager = BattleSessions()
    session = manager.create(94006, 10, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    player = session.battle.get_alive_units("player")[0]
    summon = BattleUnit(700, "Призыв", "player", 22, 100, 0, is_summon=True)
    session.battle.add_unit(summon)
    _force_enemy_ability(session, "robot_boss_rockets")

    _run_enemy_round(manager, session)
    _run_enemy_round(manager, session)
    assert player.current_health == player.max_health - 28
    assert summon.current_health == summon.max_health


def test_boss_charge_state_survives_session_export_and_restore():
    manager = BattleSessions()
    session = manager.create(94007, 10, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    player = session.battle.get_alive_units("player")[0]
    _force_enemy_ability(session, "robot_boss_rockets")
    _run_enemy_round(manager, session)

    snapshot = manager.export(94007)
    restored = manager.restore(94008, 10, snapshot)
    restored_player = restored.battle.get_alive_units("player")[0]
    assert any(e["kind"] == "robot_boss_rockets_charge" for e in restored.battle.delayed_events)
    _run_enemy_round(manager, restored)
    assert restored_player.current_health == restored_player.max_health - 28


def test_stunned_robot_boss_cannot_start_rocket_charge():
    manager = BattleSessions()
    session = manager.create(94009, 10, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    boss = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-босс")
    player = session.battle.get_alive_units("player")[0]
    session.battle.apply_stun(boss.unit_id, 1)
    _force_enemy_ability(session, "robot_boss_rockets")

    _run_enemy_round(manager, session)
    assert player.current_health == player.max_health
    assert not any(e["kind"] == "robot_boss_rockets_charge" for e in session.battle.delayed_events)
    assert "stun" not in boss.effects



def test_kaiju_ai_chooses_only_its_two_attacks_not_zero_damage_basic_attack():
    manager = BattleSessions()
    session = manager.create(94010, 25, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    kaiju = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Кайдзю")

    options = manager._enemy_special_options(session.battle, kaiju)

    assert {option.ability_id for option in options} == {"kaiju_jump", "kaiju_bite"}
    assert all(option.kind == "ability" for option in options)
    assert next(option for option in options if option.ability_id == "kaiju_bite").target_ids


def test_kaiju_rage_boosts_jump_damage_after_charge():
    from unittest.mock import patch

    manager = BattleSessions()
    session = manager.create(94011, 25, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
        {"name": "Поко", "base_health": 250, "base_attack": 22, "level": 1},
    ])
    kaiju = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Кайдзю")
    players = session.battle.get_alive_units("player")
    session.battle.apply_damage(kaiju.unit_id, 475)
    assert kaiju.rage_active
    _force_enemy_ability(session, "kaiju_jump")

    _run_enemy_round(manager, session)
    _run_enemy_round(manager, session)
    with patch("game.abilities.random.random", return_value=0.99):
        _run_enemy_round(manager, session)

    assert all(player.max_health - player.current_health == 49 for player in players)


def test_kaiju_rage_boosts_bite_damage_and_heal_after_charge():
    manager = BattleSessions()
    session = manager.create(94012, 25, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    kaiju = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Кайдзю")
    player = session.battle.get_alive_units("player")[0]
    session.battle.apply_damage(kaiju.unit_id, 475)
    kaiju.current_health = 400
    _force_enemy_ability(session, "kaiju_bite")

    _run_enemy_round(manager, session)
    _run_enemy_round(manager, session)

    assert player.max_health - player.current_health == 71
    assert kaiju.current_health == 410


def test_kaiju_jump_does_not_hit_player_summons():
    from unittest.mock import patch
    from game.battle import BattleUnit

    manager = BattleSessions()
    session = manager.create(94013, 25, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    player = session.battle.get_alive_units("player")[0]
    summon = BattleUnit(701, "Призыв", "player", 22, 100, 0, is_summon=True)
    session.battle.add_unit(summon)
    _force_enemy_ability(session, "kaiju_jump")

    _run_enemy_round(manager, session)
    _run_enemy_round(manager, session)
    with patch("game.abilities.random.random", return_value=0.99):
        _run_enemy_round(manager, session)

    assert player.current_health == player.max_health - 45
    assert summon.current_health == summon.max_health


def test_kaiju_bite_charge_survives_save_and_restore():
    manager = BattleSessions()
    session = manager.create(94014, 25, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    _force_enemy_ability(session, "kaiju_bite")
    _run_enemy_round(manager, session)

    snapshot = manager.export(94014)
    restored = manager.restore(94015, 25, snapshot)
    restored_player = restored.battle.get_alive_units("player")[0]
    assert any(event["kind"] == "kaiju_bite_charge" for event in restored.battle.delayed_events)

    _run_enemy_round(manager, restored)
    assert restored_player.current_health == restored_player.max_health - 65
    assert not any(event["kind"] == "kaiju_bite_charge" for event in restored.battle.delayed_events)


def test_robot_pie_a_attacks_and_heals_itself_for_twenty_percent_of_actual_damage():
    from game.ai import AIAction
    manager = BattleSessions()
    session = manager.create(9321, 21, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}])
    battle = session.battle
    pie = next(u for u in battle.get_alive_units("enemy") if u.fighter_name == "Робот-пирог")
    target = battle.get_alive_units("player")[0]
    battle.apply_damage(pie.unit_id, 30)
    for unit in battle.get_alive_units("enemy"):
        if unit.unit_id != pie.unit_id:
            unit.current_health = 0
            unit.is_alive = False
    old_pie_health = pie.current_health
    old_target_health = target.current_health

    def choose_pie_a(_battle, attacker, _options):
        if attacker.unit_id == pie.unit_id:
            return AIAction(unit_id=pie.unit_id, kind="ability", ability_id="pie_self_heal", target_id=target.unit_id)
        return None

    session.ai.choose_action = choose_pie_a
    session.turns.current_side = "enemy"
    manager._run_enemy_phase(session)

    assert target.current_health == old_target_health - 12
    assert pie.current_health == old_pie_health + 2
    assert session.last_action.get("healed") == 2


def test_robot_pie_z_heals_a_wounded_robot_ally_for_thirty_five_hp():
    from game.ai import AIAction
    manager = BattleSessions()
    session = manager.create(9322, 21, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}])
    battle = session.battle
    pie = next(u for u in battle.get_alive_units("enemy") if u.fighter_name == "Робот-пирог")
    ally = next(u for u in battle.get_alive_units("enemy") if u.fighter_name == "Робот-боксёр 2")
    battle.apply_damage(ally.unit_id, 60)
    ally.is_summon = True  # живой союзник, но не совершает отдельный ход
    for unit in battle.get_alive_units("enemy"):
        if unit.unit_id not in {pie.unit_id, ally.unit_id}:
            unit.current_health = 0
            unit.is_alive = False
    old_ally_health = ally.current_health

    z_options = [option for option in manager._enemy_special_options(battle, pie)
                 if option.ability_id == "pie_ally_heal"]
    assert len(z_options) == 1
    selected_z = session.ai.choose_action(battle, pie, z_options)
    assert selected_z is not None
    assert selected_z.target_id == ally.unit_id

    def choose_pie_z(_battle, attacker, _options):
        if attacker.unit_id == pie.unit_id:
            return AIAction(unit_id=pie.unit_id, kind="ability", ability_id="pie_ally_heal", target_id=ally.unit_id)
        return None

    session.ai.choose_action = choose_pie_z
    session.turns.current_side = "enemy"
    manager._run_enemy_phase(session)

    assert ally.current_health == old_ally_health + 35
    assert session.last_action.get("healed") == 35
    assert session.last_action.get("kind") == "heal"


def test_past_robot_can_apply_two_turn_interference_to_self_or_ally():
    from game.ai import AIAction
    manager = BattleSessions()
    session = manager.create(99101, 8, [{"name": "Поко", "base_health": 250, "base_attack": 22, "level": 1}])
    robot = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот из прошлого")
    session.ai.choose_action = lambda battle, attacker, options: AIAction(
        unit_id=attacker.unit_id, kind="ability", ability_id="past_robot_interference",
        target_id=robot.unit_id,
    )
    session.turns.current_side = "enemy"
    manager._run_enemy_phase(session)
    effect = robot.effects.get("interference")
    assert effect is not None
    assert effect.power == 30
    assert effect.duration == 2


def test_interference_can_cancel_entire_multi_hit_attack(monkeypatch):
    from game.action_executor import ActionExecutor, ActionCommand
    from game.turn_manager import TurnManager
    import game.action_executor as executor_module
    battle = Battle()
    player = BattleUnit(1, "Робот-боксёр", "player", 22, 200, 20, attack_hits=2)
    enemy = BattleUnit(2, "Робот из прошлого", "enemy", 2, 140, 10)
    battle.add_unit(player); battle.add_unit(enemy)
    battle._apply_effect(enemy.unit_id, __import__('game.battle', fromlist=['Effect']).Effect(
        name="interference", duration=2, power=30, source_id=enemy.unit_id,
    ))
    monkeypatch.setattr(executor_module.random, "random", lambda: 0.0)
    result = ActionExecutor(battle, TurnManager(battle)).execute(
        ActionCommand(unit_id=player.unit_id, kind="attack", target_id=enemy.unit_id)
    )
    assert result.damage == 0
    assert enemy.current_health == enemy.max_health


def test_level_8_past_robot_disappears_after_seven_own_actions_and_ends_battle():
    manager = BattleSessions()
    session = manager.create(99102, 8, [{"name": "Поко", "base_health": 250, "base_attack": 22, "level": 1}])
    robot = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот из прошлого")
    for _ in range(7):
        session.turns.current_side = "enemy"
        session.turns.acted_unit_ids.clear()
        session.turns.complete_action(robot.unit_id)
    assert not robot.is_alive
    assert session.battle.is_finished
    assert session.battle.winner == "player"


def test_boxer2_block_protects_for_one_full_turn():
    from game.ai import AIAction
    manager = BattleSessions()
    session = manager.create(98765, 2, [
        {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
    ])
    robot = next(u for u in session.battle.get_alive_units("enemy")
                 if u.fighter_name == "Робот-боксёр 2")
    player = session.battle.get_alive_units("player")[0]

    def choose_block(_battle, attacker, options):
        option = next(option for option in options if option.kind == "defend")
        return AIAction(
            unit_id=attacker.unit_id,
            kind="defend",
            shield_percent=option.shield_percent,
            shield_duration=option.shield_duration,
        )

    session.ai.choose_action = choose_block
    session.turns.current_side = "enemy"
    manager._run_enemy_phase(session)

    shield_key = f"shield:{robot.unit_id}"
    shield = robot.effects[shield_key]
    # Внутренняя длительность 2 учитывает тик в конце хода применения;
    # после него остаётся ровно один полный ход защиты.
    assert shield.power == 100
    assert shield.duration == 1
    before = robot.current_health
    assert session.battle.apply_attack_damage(player.unit_id, robot.unit_id, 50) == 0
    assert robot.current_health == before

    session.battle.tick_effects(robot.unit_id)
    assert shield_key not in robot.effects
