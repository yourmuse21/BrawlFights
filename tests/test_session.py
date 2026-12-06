import unittest
from game.session import BattleSessions, sessions
from game.campaign import get_campaign_level, get_campaign_levels, validate_campaign


class BattleSessionTests(unittest.TestCase):
    def setUp(self):
        self.manager = BattleSessions()
        self.fighters = [
            {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
            {"name": "Поко", "base_health": 460, "base_attack": 55, "level": 1},
        ]


    def test_equipped_skin_survives_session_creation_restore_and_changes_real_attack(self):
        manager = BattleSessions()
        session = manager.create(99188, 2, [{
            "name": "Шелли", "base_health": 285, "base_attack": 32,
            "level": 1, "active_skin_name": "Бандитка Шелли",
        }])
        player = session.battle.get_unit(1)
        self.assertEqual(player.skin_name, "Бандитка Шелли")
        snapshot = manager.export(99188)
        restored = manager.restore(99189, 2, snapshot)
        player = restored.battle.get_unit(1)
        enemy = restored.battle.get_alive_units("enemy")[0]
        self.assertEqual(player.skin_name, "Бандитка Шелли")
        result = restored.executor.execute(
            __import__("game.action_executor", fromlist=["ActionCommand"]).ActionCommand(
                unit_id=player.unit_id, kind="attack", target_id=enemy.unit_id,
            )
        )
        self.assertEqual(result.damage, 26)
        self.assertIn("weakness", enemy.effects)
        self.assertEqual(enemy.effects["weakness"].power, 20)

    def test_confirm_placement_starts_a_clean_player_phase(self):
        session = self.manager.create(99128, 1, self.fighters)
        session.turns.current_side = "enemy"
        session.turns.acted_unit_ids.add(1)
        session.selected_placement_unit = 2

        self.assertTrue(session.confirm_placement())
        self.assertTrue(session.placement_complete)
        self.assertIsNone(session.selected_placement_unit)
        self.assertEqual(session.turns.current_side, "player")
        self.assertEqual(session.turns.acted_unit_ids, set())
        self.assertEqual(
            [unit.unit_id for unit in session.turns.get_pending_units()], [1, 2]
        )
        self.assertFalse(session.confirm_placement())

    def test_three_fighter_placement_confirmation_unlocks_all_three_actions(self):
        session = self.manager.create(99130, 1, [
            {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
            {"name": "Поко", "base_health": 250, "base_attack": 22, "level": 1},
            {"name": "Тик", "base_health": 150, "base_attack": 19, "level": 1},
        ])
        self.assertFalse(session.placement_complete)
        self.assertTrue(session.confirm_placement())
        self.assertTrue(session.placement_complete)
        self.assertEqual(session.turns.current_side, "player")
        self.assertEqual(
            [u.fighter_name for u in session.turns.get_pending_units()],
            ["Шелли", "Поко", "Тик"],
        )

        snapshot = self.manager.export(99130)
        restored = self.manager.restore(99131, 1, snapshot)
        self.assertTrue(restored.placement_complete)
        self.assertEqual(
            [u.fighter_name for u in restored.turns.get_pending_units()],
            ["Шелли", "Поко", "Тик"],
        )

    def test_confirm_placement_rejects_units_outside_player_rows(self):
        session = self.manager.create(99129, 1, self.fighters)
        session.battle.move_unit(1, 11)
        with self.assertRaises(ValueError):
            session.confirm_placement()
        self.assertFalse(session.placement_complete)

    def test_new_battle_uses_bottom_player_top_enemies_and_distinct_tutorial_hp(self):
        session = self.manager.create(9901, 1, [
            {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
            {"name": "Поко", "base_health": 190, "base_attack": 22, "level": 1},
        ])
        players = session.battle.get_alive_units("player")
        enemies = session.battle.get_alive_units("enemy")
        self.assertEqual([u.position for u in players], [21, 22])
        self.assertEqual([u.max_health for u in players], [285, 190])
        self.assertTrue(all(u.position in session.battle.PLAYER_POSITIONS for u in players))
        self.assertTrue(all(u.position in session.battle.ENEMY_POSITIONS for u in enemies))
        hp_by_name = {u.fighter_name: u.max_health for u in enemies}
        self.assertEqual(hp_by_name["Робот-боксёр"], 110)
        self.assertEqual(hp_by_name["Робот-стрелок"], 80)
        self.assertFalse(session.placement_complete)

    def test_old_saved_formation_is_mirrored_on_restore(self):
        session = self.manager.create(9902, 1, [self.fighters[0]])
        snapshot = self.manager.export(9902)
        snapshot.pop("formation_version", None)
        snapshot["units"][0]["position"] = 1
        snapshot["units"][0]["occupied_positions"] = [1]
        restored = self.manager.restore(9902, 1, snapshot)
        self.assertEqual(restored.battle.get_unit(1).position, 21)


    def test_completion_result_survives_session_restore(self):
        session = self.manager.create(9917, 1, self.fighters)
        session.battle.is_finished = True
        session.battle.winner = "player"
        session.completion_result = "🏆 ПОБЕДА! Уровень 1 пройден."
        snapshot = self.manager.export(9917)
        restored = self.manager.restore(9918, 1, snapshot)
        self.assertEqual(restored.completion_result, session.completion_result)
        self.assertTrue(restored.battle.is_finished)
        self.assertEqual(restored.battle.winner, "player")

    def test_campaign_has_25_valid_levels(self):
        validate_campaign()
        self.assertEqual(len(get_campaign_levels()), 25)
        self.assertIsNone(get_campaign_level(26))

    def test_session_uses_team_and_creates_enemy_wave(self):
        session = self.manager.create(123, 1, self.fighters)
        self.assertEqual(len(session.battle.get_alive_units("player")), 2)
        self.assertEqual(len(session.battle.get_alive_units("enemy")), 2)
        self.assertEqual([u.position for u in session.battle.get_alive_units("enemy")], [4, 8])
        self.assertEqual(session.turns.current_side, "player")



    def test_battle_unit_has_no_defense_attribute(self):
        session = self.manager.create(510, 1, [
            {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}
        ])
        self.assertFalse(hasattr(session.battle.get_unit(1), "defense"))

    def test_enemy_effects_tick_when_ai_has_no_action(self):
        session = self.manager.create(512, 2, [self.fighters[0]])
        enemy = session.battle.get_alive_units("enemy")[0]
        session.battle.apply_poison(enemy.unit_id, duration=1, damage=5)
        old_health = enemy.current_health
        session.turns.current_side = "enemy"
        session.ai.choose_action = lambda *args, **kwargs: None

        self.manager._run_enemy_phase(session)

        self.assertEqual(enemy.current_health, old_health - 5)
        self.assertNotIn("poison", enemy.effects)
        self.assertEqual(session.turns.current_side, "player")

    def test_last_action_is_recorded_and_restored(self):
        session = self.manager.create(513, 1, self.fighters)
        actor = session.battle.get_unit(1)
        target = session.battle.get_alive_units("enemy")[0]

        result, same_session = self.manager.act(513, actor.unit_id, target.unit_id)

        self.assertIs(same_session, session)
        self.assertEqual(session.last_action["unit_id"], actor.unit_id)
        self.assertEqual(session.last_action["kind"], "attack")
        self.assertEqual(session.last_action["damage"], result.damage)
        snapshot = self.manager.export(513)
        restored = self.manager.restore(513, 1, snapshot)
        self.assertEqual(restored.last_action, session.last_action)

    def test_super_charge_is_shared_by_the_whole_player_team(self):
        session = self.manager.create(520, 3, [
            {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
            {"name": "Поко", "base_health": 250, "base_attack": 22, "level": 1},
        ])
        shelly = session.battle.get_unit(1)
        poco = session.battle.get_unit(2)
        session.battle.charge_super(shelly.unit_id, 60)
        session.battle.charge_super(poco.unit_id, 40)
        self.assertEqual(session.battle.get_team_super_charge(), 100)
        self.assertEqual(shelly.super_charge, 100)
        self.assertEqual(poco.super_charge, 100)

        result, _ = self.manager.use_super(520, poco.unit_id)
        self.assertEqual(result.kind, "ability")
        self.assertEqual(session.battle.get_team_super_charge(), 0)
        self.assertEqual(shelly.super_charge, 0)
        self.assertEqual(poco.super_charge, 0)

    def test_shared_super_charge_survives_session_restore(self):
        session = self.manager.create(521, 3, [
            {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
            {"name": "Поко", "base_health": 250, "base_attack": 22, "level": 1},
        ])
        session.battle.charge_super(1, 45)
        session.battle.charge_super(2, 20)
        snapshot = self.manager.export(521)
        restored = self.manager.restore(521, 3, snapshot)
        self.assertEqual(restored.battle.get_team_super_charge(), 65)
        self.assertEqual(restored.battle.get_unit(1).super_charge, 65)
        self.assertEqual(restored.battle.get_unit(2).super_charge, 65)

    def test_registered_super_can_be_used_through_session_api(self):
        fighters = [{"name": "Эль Примо", "base_health": 375,
                     "base_attack": 27, "level": 1}]
        session = self.manager.create(501, 3, fighters)
        primo = session.battle.get_unit(1)
        primo.super_charge = 100
        result, same_session = self.manager.use_super(501, 1)
        self.assertIs(same_session, session)
        self.assertEqual(result.kind, "ability")
        # После супера враги отвечают, и пассивка Примо даёт +5% за каждый полученный удар.
        self.assertGreaterEqual(primo.super_charge, 0)
        self.assertLess(primo.super_charge, 100)
        self.assertEqual(session.turns.current_side, "player")
        self.assertGreaterEqual(session.turns.round_number, 2)

    def test_piper_super_is_registered_and_consumes_full_charge(self):
        session = self.manager.create(506, 3, [
            {"name": "Пайпер", "base_health": 195,
             "base_attack": 105, "level": 1}
        ])
        piper = session.battle.get_unit(1)
        piper.super_charge = 100

        result, same_session = self.manager.use_super(506, 1)

        self.assertIs(same_session, session)
        self.assertEqual(result.kind, "ability")
        self.assertEqual(result.damage, 55)
        self.assertEqual(piper.super_charge, 0)
        self.assertEqual(len(result.movements), 1)

    def test_session_rejects_super_before_full_charge(self):
        session = self.manager.create(507, 3, [
            {"name": "Пайпер", "base_health": 195,
             "base_attack": 105, "level": 1}
        ])
        piper = session.battle.get_unit(1)
        piper.super_charge = 99

        with self.assertRaisesRegex(ValueError, "не заряжен полностью"):
            self.manager.use_super(507, 1)

        self.assertEqual(piper.super_charge, 99)
        self.assertFalse(session.turns.has_unit_acted(1))

    def test_shelly_super_is_registered_and_uses_authored_damage(self):
        session = self.manager.create(503, 3, [
            {"name": "Шелли", "base_health": 285,
             "base_attack": 32, "level": 1}
        ])
        shelly = session.battle.get_unit(1)
        shelly.super_charge = 100
        result, _ = self.manager.use_super(503, 1)
        self.assertEqual(result.kind, "ability")
        self.assertEqual(result.damage, 105)
        self.assertEqual(shelly.super_charge, 0)

    def test_only_level_three_uses_tutorial_charge_bonus(self):
        fighter = [{"name": "Шелли", "base_health": 285,
                    "base_attack": 32, "level": 1}]
        normal = self.manager.create(504, 1, fighter)
        special = self.manager.create(505, 3, fighter)
        self.assertEqual(normal.battle.super_charge_per_attack, 9)
        self.assertEqual(special.battle.super_charge_per_attack, 30)

    def test_battle_snapshot_does_not_export_defense_stat(self):
        manager = BattleSessions()
        manager.create(512, 1, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}])
        snapshot = manager.export(512)
        self.assertNotIn("defense", snapshot["units"][0])

    def test_legacy_snapshot_defense_key_is_ignored(self):
        manager = BattleSessions()
        manager.create(513, 1, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}])
        snapshot = manager.export(513)
        snapshot["units"][0]["defense"] = 999
        restored = manager.restore(513, 1, snapshot)
        self.assertFalse(hasattr(restored.battle.get_unit(1), "defense"))

    def test_restore_preserves_level_three_super_charge_bonus(self):
        manager = BattleSessions()
        fighter = [{"name": "Шелли", "base_health": 285,
                    "base_attack": 32, "level": 1}]
        session = manager.create(508, 3, fighter)
        snapshot = manager.export(508)
        manager.remove(508)

        restored = manager.restore(508, 3, snapshot)

        self.assertEqual(session.battle.super_charge_per_attack, 30)
        self.assertEqual(restored.battle.super_charge_per_attack, 30)

    def test_legacy_level_three_snapshot_restores_tutorial_charge_bonus(self):
        manager = BattleSessions()
        session = manager.create(509, 3, [{"name": "Шелли", "base_health": 285,
                    "base_attack": 32, "level": 1}])
        snapshot = manager.export(509)
        snapshot.pop("super_charge_per_attack")
        manager.remove(509)

        restored = manager.restore(509, 3, snapshot)

        self.assertEqual(restored.battle.super_charge_per_attack, 30)

    def test_all_nine_fighter_supers_are_registered(self):
        names = ["Шелли", "Поко", "Пайпер", "Эль Примо", "Динамайк", "Мортис", "Ева", "Фрэнк", "Тик"]
        for index, name in enumerate(names, start=520):
            session = self.manager.create(index, 3, [{"name": name, "base_health": 520, "base_attack": 75, "level": 1}])
            self.assertTrue(session.executor.ability_handlers.get({
                "Шелли":"shelly_super", "Поко":"poco_super", "Пайпер":"piper_super",
                "Эль Примо":"el_primo_super", "Динамайк":"dynamike_super",
                "Мортис":"mortis_super", "Ева":"eve_super", "Фрэнк":"frank_super", "Тик":"tick_super"
            }[name]))

    def test_invalid_level_and_empty_team_are_rejected(self):
        with self.assertRaises(ValueError):
            self.manager.create(123, 26, self.fighters)
        with self.assertRaises(ValueError):
            self.manager.create(123, 1, [])

    def test_sessions_are_isolated_by_user(self):
        first = self.manager.create(1, 1, self.fighters)
        second = self.manager.create(2, 1, self.fighters)
        self.assertIsNot(first, second)
        self.assertIs(self.manager.get(1), first)
        self.assertIs(self.manager.get(2), second)

    def test_session_snapshot_can_be_restored(self):
        manager = BattleSessions()
        session = manager.create(77, 1, [{"name": "Шелли", "base_health": 500, "base_attack": 70, "level": 1}])
        snapshot = manager.export(77)
        manager.remove(77)
        restored = manager.restore(77, 1, snapshot)
        self.assertEqual(restored.level, session.level)
        self.assertEqual(restored.battle.get_alive_units("player")[0].fighter_name, "Шелли")
        self.assertEqual(restored.turns.current_side, "player")

    def test_campaign_level_25_kaiju_footprint_survives_restore(self):
        manager = BattleSessions()
        manager.create(82, 25, [{"name": "Шелли", "base_health": 520,
            "base_attack": 75, "level": 1}])
        snapshot = manager.export(82)
        manager.remove(82)

        restored = manager.restore(82, 25, snapshot)
        kaiju = next(unit for unit in restored.battle.get_alive_units("enemy")
                     if unit.fighter_name == "Кайдзю")

        self.assertEqual(kaiju.occupied_positions, (2, 3, 4, 7, 8, 9))
        self.assertEqual(len({restored.battle.get_unit_at(cell).unit_id
                              for cell in kaiju.occupied_positions}), 1)

    def test_restore_preserves_full_multicell_footprint(self):
        manager = BattleSessions()
        session = manager.create(78, 1, [{"name": "Шелли", "base_health": 500, "base_attack": 70, "level": 1}])
        snapshot = manager.export(78)
        snapshot["units"] = [unit for unit in snapshot["units"] if unit["side"] == "player"]
        snapshot["units"].append({
            "unit_id": 900, "fighter_name": "Кайдзю", "side": "enemy",
            "position": 18, "max_health": 1000, "attack": 100,
            "defense": 0, "current_health": 1000, "super_charge": 0,
            "is_alive": True, "occupied_positions": [17, 18, 19, 22, 23, 24],
            "effects": {},
        })
        manager.remove(78)

        restored = manager.restore(78, 1, snapshot)

        restored_kaiju = restored.battle.get_unit(900)
        self.assertEqual(restored_kaiju.position, 18)
        self.assertEqual(restored_kaiju.occupied_positions, (17, 18, 19, 22, 23, 24))
        for cell in restored_kaiju.occupied_positions:
            self.assertIs(restored.battle.get_unit_at(cell), restored_kaiju)

    def test_legacy_snapshot_without_occupied_positions_restores_as_single_cells(self):
        manager = BattleSessions()
        manager.create(83, 1, [{"name": "Шелли", "base_health": 500,
            "base_attack": 70, "level": 1}])
        snapshot = manager.export(83)
        for unit in snapshot["units"]:
            unit.pop("occupied_positions", None)
        manager.remove(83)

        restored = manager.restore(83, 1, snapshot)

        for unit in restored.battle.units.values():
            self.assertEqual(unit.occupied_positions, (unit.position,))

    def test_restore_rejects_multicell_footprint_outside_board(self):
        manager = BattleSessions()
        session = manager.create(79, 1, [{"name": "Шелли", "base_health": 500, "base_attack": 70, "level": 1}])
        snapshot = manager.export(79)
        snapshot["units"][0]["occupied_positions"] = [1, 2, 26]
        with self.assertRaisesRegex(ValueError, "вне поля"):
            manager.restore(79, 1, snapshot)

    def test_restore_rejects_inconsistent_alive_flag_and_health(self):
        manager = BattleSessions()
        manager.create(81, 1, [{"name": "Шелли", "base_health": 500, "base_attack": 70, "level": 1}])
        snapshot = manager.export(81)
        snapshot["units"][0]["current_health"] = 0
        snapshot["units"][0]["is_alive"] = True
        with self.assertRaisesRegex(ValueError, "состояние бойца и его здоровье"):
            manager.restore(81, 1, snapshot)

    def test_restore_rejects_overlapping_multicell_footprints(self):
        manager = BattleSessions()
        session = manager.create(80, 1, [{"name": "Шелли", "base_health": 500, "base_attack": 70, "level": 1}])
        snapshot = manager.export(80)
        snapshot["units"] = [unit for unit in snapshot["units"] if unit["side"] == "player"]
        snapshot["units"].append({
            "unit_id": 901, "fighter_name": "Кайдзю", "side": "enemy",
            "position": 18, "max_health": 1000, "attack": 100,
            "defense": 0, "current_health": 1000, "super_charge": 0,
            "is_alive": True, "occupied_positions": [17, 18, 19, 22, 23, 24],
            "effects": {},
        })
        snapshot["units"].append({
            "unit_id": 902, "fighter_name": "Второй Кайдзю", "side": "enemy",
            "position": 19, "max_health": 1000, "attack": 100,
            "defense": 0, "current_health": 1000, "super_charge": 0,
            "is_alive": True, "occupied_positions": [19, 20, 23, 24, 25],
            "effects": {},
        })
        with self.assertRaisesRegex(ValueError, "занята"):
            manager.restore(80, 1, snapshot)



    def test_defensive_abilities_are_registered_after_restore(self):
        # A restored battle must retain the same fighter-specific action handlers.
        session = sessions.create(99101, 2, [
            {"name": "Шелли", "base_health": 200, "base_attack": 30},
            {"name": "Поко", "base_health": 200, "base_attack": 30},
        ])
        snapshot = sessions.export(99101)
        restored = sessions.restore(99101, 2, snapshot)
        self.assertIn("Шелли", restored.executor.defensive_handlers)
        self.assertIn("Поко", restored.executor.defensive_handlers)
        sessions.remove(99101)

    def test_super_is_locked_before_campaign_level_three(self):
        session = sessions.create(99102, 2, [
            {"name": "Шелли", "base_health": 200, "base_attack": 30},
        ])
        session.battle.get_unit(1).super_charge = 100
        with self.assertRaisesRegex(ValueError, "3-го уровня"):
            sessions.use_super(99102, 1)
        sessions.remove(99102)


    def test_defensive_action_is_locked_before_campaign_level_two(self):
        session = self.manager.create(99103, 1, [
            {"name": "Шелли", "base_health": 200, "base_attack": 30},
        ])
        with self.assertRaisesRegex(ValueError, "со 2-го уровня"):
            self.manager.use_defensive(99103, 1, 1)
        self.manager.remove(99103)


    def test_defensive_effect_is_saved_and_ticks_after_enemy_phase(self):
        session = self.manager.create(99104, 2, [
            {"name": "Пайпер", "base_health": 195, "base_attack": 105},
            {"name": "Поко", "base_health": 460, "base_attack": 55},
        ])
        _, same = self.manager.use_defensive(99104, 1, 2)
        self.assertIs(same, session)
        effect = session.battle.get_unit(2).effects["damage_vampirism"]
        self.assertEqual(effect.duration, 2)
        self.assertTrue(effect.round_based)

        enemy = session.battle.get_alive_units("enemy")[0]
        self.manager.act(99104, 2, enemy.unit_id)
        self.assertEqual(effect.duration, 1)

        snapshot = self.manager.export(99104)
        restored = self.manager.restore(99104, 2, snapshot)
        restored_effect = restored.battle.get_unit(2).effects["damage_vampirism"]
        self.assertTrue(restored_effect.round_based)
        self.assertEqual(restored_effect.duration, 1)
        self.manager.remove(99104)


def test_player_fighter_level_does_not_change_health_or_attack():
    manager = BattleSessions()
    low = manager.create(8101, 1, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}])
    high = manager.create(8102, 1, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 20}])
    assert (low.battle.get_unit(1).max_health, low.battle.get_unit(1).attack) == (285, 32)
    assert (high.battle.get_unit(1).max_health, high.battle.get_unit(1).attack) == (285, 32)


def test_robot_base_stats_are_type_specific():
    from game.campaign import ENEMY_STATS
    expected = {
        "Робот-боксёр": (110, 9, 2),
        "Робот-боксёр 2": (160, 12, 2),
        "Робот-стрелок": (80, 15, 1),
        "Робот-собачка": (100, 16, 1),
        "Робот из прошлого": (140, 10, 1),
        "Робот в мусорке": (190, 18, 1),
        "Робот-стрелок 2": (110, 18, 1),
        "Робот-пирог": (105, 12, 1),
        "Робот-босс": (450, 0, 1),
        "Кайдзю": (950, 0, 1),
    }
    for name, expected_stats in expected.items():
        stats = ENEMY_STATS[name]
        actual = (stats["health"], stats["attack"], stats.get("attack_hits", 1))
        assert actual == expected_stats


def test_robot_boxer_makes_two_separate_hits():
    manager = BattleSessions()
    session = manager.create(8103, 1, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}])
    boxer = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-боксёр")
    shooter = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-стрелок")
    session.battle.apply_damage(shooter.unit_id, shooter.current_health)
    shelly = session.battle.get_unit(1)
    before = shelly.current_health
    session.turns.current_side = "enemy"
    manager._run_enemy_phase(session)
    assert before - shelly.current_health == 18


def test_robot_boxer_two_can_block_all_incoming_damage_for_one_player_turn():
    from game.ai import AIAction
    manager = BattleSessions()
    session = manager.create(8104, 2, [{"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1}])
    boxer = next(u for u in session.battle.get_alive_units("enemy") if u.fighter_name == "Робот-боксёр 2")
    session.ai.choose_action = lambda battle, enemy, options: AIAction(
        unit_id=enemy.unit_id, kind="defend", shield_percent=100, shield_duration=2
    )
    session.turns.current_side = "enemy"
    manager._run_enemy_phase(session)
    shield = boxer.effects.get(f"shield:{boxer.unit_id}")
    assert shield is not None and shield.power == 100 and shield.duration == 1
    before = boxer.current_health
    session.battle.apply_damage(boxer.unit_id, 100)
    assert boxer.current_health == before




if __name__ == "__main__":
    unittest.main()


def test_session_keeps_weapon_damage_bonus_and_restores_it():
    manager = BattleSessions()
    session = manager.create(991, 1, [{
        "name": "Шелли", "base_health": 285, "base_attack": 32,
        "weapon_damage_bonus": 13, "level": 1,
    }])
    unit = session.battle.get_unit(1)
    assert unit.attack == 32
    assert unit.damage_bonus == 13

    saved = manager.export(991)
    restored = manager.restore(991, 1, saved)
    assert restored.battle.get_unit(1).damage_bonus == 13


def test_old_battle_save_defaults_weapon_damage_bonus_to_zero():
    manager = BattleSessions()
    session = manager.create(992, 1, [{
        "name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1,
    }])
    saved = manager.export(992)
    saved["units"][0].pop("damage_bonus", None)
    restored = manager.restore(992, 1, saved)
    assert restored.battle.get_unit(1).damage_bonus == 0


def test_active_skin_survives_battle_snapshot_restore():
    from game.session import BattleSessions
    manager = BattleSessions()
    session = manager.create(987654, 1, [{
        "name": "Шелли", "base_health": 285, "base_attack": 32,
        "active_skin_name": "Бандитка Шелли",
    }])
    assert session.battle.get_unit(1).skin_name == "Бандитка Шелли"
    snapshot = manager.export(987654)
    manager.remove(987654)
    restored = manager.restore(987654, 1, snapshot)
    assert restored.battle.get_unit(1).skin_name == "Бандитка Шелли"
    manager.remove(987654)
