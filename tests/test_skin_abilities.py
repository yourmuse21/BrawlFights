import unittest
from unittest.mock import patch

from game.action_executor import ActionCommand, ActionExecutor
from game.battle import Battle, BattleUnit
from game.defensive_abilities import register_defensive_abilities
from game.turn_manager import TurnManager


class SkinAttackTests(unittest.TestCase):
    def make_battle(self, fighter, skin, enemy_positions=(1,)):
        battle = Battle()
        actor = BattleUnit(1, fighter, "player", 21, 300, 30, skin_name=skin)
        battle.add_unit(actor)
        enemies = []
        for i, pos in enumerate(enemy_positions, start=101):
            enemy = BattleUnit(i, "Враг", "enemy", pos, 500, 10)
            battle.add_unit(enemy)
            enemies.append(enemy)
        turns = TurnManager(battle)
        executor = ActionExecutor(battle, turns)
        register_defensive_abilities(executor)
        return battle, actor, enemies, turns, executor

    def attack(self, fighter, skin, enemy_positions=(1,), target_index=0):
        battle, actor, enemies, turns, executor = self.make_battle(fighter, skin, enemy_positions)
        result = executor.execute(ActionCommand(actor.unit_id, "attack", enemies[target_index].unit_id))
        return battle, actor, enemies, turns, result

    def test_bandit_shelly_attack_and_weakness(self):
        battle, actor, enemies, _, result = self.attack("Шелли", "Бандитка Шелли")
        self.assertEqual(result.damage, 40)
        self.assertEqual(enemies[0].effects["weakness"].power, 20)
        self.assertEqual(battle.apply_attack_damage(enemies[0].unit_id, actor.unit_id, 100), 80)

    def test_pink_piper_heals_from_actual_damage(self):
        battle, actor, enemies, turns, executor = self.make_battle("Пайпер", "Розовая Пайпер")
        actor.current_health = 100
        executor.execute(ActionCommand(actor.unit_id, "attack", enemies[0].unit_id))
        self.assertEqual(actor.current_health, 106)

    def test_vampire_primo_attack_heals_35_percent(self):
        battle, actor, enemies, turns, executor = self.make_battle("Эль Примо", "Вампир Эль Примо")
        actor.current_health = 100
        executor.execute(ActionCommand(actor.unit_id, "attack", enemies[0].unit_id))
        self.assertEqual(actor.current_health, 110)

    def test_phantom_poco_hits_entire_column(self):
        _, _, enemies, _, result = self.attack("Поко", "Фантом Поко", (1, 6, 2))
        self.assertEqual([e.current_health for e in enemies], [482, 482, 500])
        self.assertEqual(result.damage, 36)

    def test_phantom_poco_applies_incoming_damage_vulnerability_to_selected_target(self):
        battle, _, enemies, _, _ = self.attack("Поко", "Фантом Поко", (1, 6, 2))
        effect = enemies[0].effects["damage_taken_up"]
        self.assertEqual(effect.power, 15)
        self.assertEqual(effect.duration, 1)
        self.assertEqual(battle.apply_damage(enemies[0].unit_id, 100), 115)

    def test_explosive_dynamike_hits_all_and_heals(self):
        battle, actor, enemies, turns, executor = self.make_battle("Динамайк", "Взрывной волшебник Диномайк", (1, 2, 3))
        actor.current_health = 100
        executor.execute(ActionCommand(actor.unit_id, "attack", enemies[0].unit_id))
        self.assertEqual([e.current_health for e in enemies], [485, 485, 485])
        self.assertEqual(actor.current_health, 106)

    def test_theatre_mortis_can_redirect_to_random_enemy(self):
        battle, actor, enemies, _, _ = self.make_battle("Мортис", "Театральный Мортис", (1, 2))
        with patch("game.skin_abilities.random.random", return_value=0.1), patch("game.skin_abilities.random.choice", return_value=enemies[1]):
            result = ActionExecutor(battle, TurnManager(battle)).execute(ActionCommand(1, "attack", enemies[0].unit_id))
        self.assertEqual(enemies[0].current_health, 500)
        self.assertEqual(enemies[1].current_health, 460)
        self.assertEqual(result.damage, 45)

    def test_apple_eve_has_three_hits(self):
        with patch("game.skin_abilities.random.random", return_value=1.0):
            _, _, enemies, _, result = self.attack("Ева", "Яблочная Ева")
        self.assertEqual(enemies[0].current_health, 470)
        self.assertEqual(result.damage, 30)

    def test_beach_frank_applies_40_percent_weakness(self):
        battle, _, enemies, _, _ = self.attack("Фрэнк", "Пляжный Фрэнк")
        self.assertEqual(enemies[0].effects["weakness"].power, 40)
        self.assertEqual(battle.apply_attack_damage(enemies[0].unit_id, 1, 100), 60)

    def test_cold_blood_nadjiya_vase_cleanses_and_frost_snake_hits_and_stuns(self):
        from game.battle import Effect
        battle, actor, enemies, _, executor = self.make_battle(
            "Наджия", "Хладнокровная Наджия", (6, 1, 2)
        )
        enemies[0].effects["negative_immunity"] = Effect("negative_immunity", 2, 1)
        enemies[1].effects["damage_boost"] = Effect("damage_boost", 2, 25)

        result = executor.execute(ActionCommand(
            actor.unit_id, "attack", enemies[0].unit_id,
            secondary_target_id=enemies[2].unit_id,
        ))

        # Ваза поражает пронзаемую линию на 8 и снимает положительные эффекты.
        self.assertEqual(enemies[0].current_health, 492)
        self.assertNotIn("negative_immunity", enemies[0].effects)
        self.assertEqual(enemies[1].current_health, 492)
        self.assertNotIn("damage_boost", enemies[1].effects)

        # Морозная змея — отдельный прямой удар на 22, а не яд.
        self.assertEqual(enemies[2].current_health, 478)
        self.assertIn("stun", enemies[2].effects)
        self.assertEqual(enemies[2].effects["stun"].duration, 1)
        self.assertNotIn("nadjiya_poison", enemies[2].effects)
        self.assertIn("stun", actor.effects)
        self.assertEqual(actor.effects["stun"].duration, 2)
        from game.battle_view import format_battle_board
        board = format_battle_board(battle)
        self.assertIn("2 хода", board)
        self.assertIn('emoji-id="5235677185225831962"', board)
        self.assertIn("nadjiya_self_stun", actor.effects)
        self.assertEqual(result.damage, 38)

        # На следующем собственном ходу Наджия обязана пропустить действие,
        # даже если UI прислал полноценную команду атаки.
        enemy_health = enemies[0].current_health
        executor.turn_manager.current_side = "player"
        executor.turn_manager.acted_unit_ids.clear()
        skipped = executor.execute(ActionCommand(
            actor.unit_id, "attack", enemies[0].unit_id,
        ))
        self.assertTrue(skipped.skipped)
        self.assertEqual(enemies[0].current_health, enemy_health)
        self.assertNotIn("stun", actor.effects)
        self.assertNotIn("nadjiya_self_stun", actor.effects)

    def test_egg_tick_hits_three_times_and_silences(self):
        _, _, enemies, _, result = self.attack("Тик", "Яичный Тик")
        self.assertEqual(enemies[0].current_health, 476)
        self.assertIn("silence", enemies[0].effects)
        self.assertEqual(enemies[0].effects["silence"].duration, 1)
        self.assertFalse(enemies[0].effects["silence"].round_based)
        self.assertEqual(result.damage, 66)


class SkinDefenseTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle()
        self.actor = BattleUnit(1, "Шелли", "player", 21, 300, 30)
        self.ally = BattleUnit(2, "Поко", "player", 22, 200, 30, current_health=100)
        self.enemy = BattleUnit(101, "Враг", "enemy", 1, 500, 50)
        for unit in (self.actor, self.ally, self.enemy):
            self.battle.add_unit(unit)
        self.executor = ActionExecutor(self.battle, TurnManager(self.battle))
        register_defensive_abilities(self.executor)

    def apply(self, fighter, skin, target=2):
        self.actor.fighter_name = fighter
        self.actor.skin_name = skin
        return self.executor.execute(ActionCommand(1, "defensive", target))

    def test_bandit_buff_applies_to_ally_next_attack(self):
        self.apply("Шелли", "Бандитка Шелли")
        self.assertEqual(self.ally.effects["next_attack_damage_boost"].power, 20)
        self.assertFalse(self.ally.effects["next_attack_damage_boost"].round_based)

    def test_pink_piper_heals_and_cleanses(self):
        from game.battle import Effect
        self.ally.effects["poison"] = Effect("poison", 2, 10)
        self.apply("Пайпер", "Розовая Пайпер")
        self.assertEqual(self.ally.current_health, 120)
        self.assertNotIn("poison", self.ally.effects)

    def test_vampire_primo_reflects_each_direct_hit(self):
        self.apply("Эль Примо", "Вампир Эль Примо")
        self.battle.apply_attack_damage(self.enemy.unit_id, self.ally.unit_id, 10)
        self.assertEqual(self.enemy.current_health, 482)

    def test_phantom_poco_heals_and_reflects(self):
        self.actor.fighter_name = "Поко"
        self.apply("Поко", "Фантом Поко")
        self.assertEqual(self.ally.current_health, 125)
        self.battle.apply_attack_damage(self.enemy.unit_id, self.ally.unit_id, 10)
        self.assertEqual(self.enemy.current_health, 482)

    def test_dynamike_charge_activates_after_two_rounds(self):
        self.actor.fighter_name = "Динамайк"
        self.apply("Динамайк", "Взрывной волшебник Диномайк")
        self.battle.tick_round_effects("player")
        self.assertNotIn("percent_shield", self.ally.effects)
        self.battle.tick_round_effects("player")
        self.assertEqual(self.ally.effects["percent_shield"].power, 35)
        self.assertEqual(self.ally.effects["damage_boost"].power, 15)

    def test_mortis_grants_30_percent_dodge(self):
        self.actor.fighter_name = "Мортис"
        self.apply("Мортис", "Театральный Мортис")
        self.assertEqual(self.ally.effects["dodge_chance"].power, 30)

    def test_eve_heals_team(self):
        self.actor.fighter_name = "Ева"
        with patch("random.random", return_value=1.0):
            self.apply("Ева", "Яблочная Ева", target=None)
        self.assertEqual(self.ally.current_health, 120)

    def test_beach_frank_heals_fraction_of_current_health(self):
        self.actor.fighter_name = "Фрэнк"
        self.actor.current_health = 200
        with patch("random.random", return_value=1.0):
            self.apply("Фрэнк", "Пляжный Фрэнк")
        self.assertEqual(self.ally.current_health, 160)

    def test_egg_tick_heals_and_boosts(self):
        self.actor.fighter_name = "Тик"
        self.apply("Тик", "Яичный Тик")
        self.assertEqual(self.ally.current_health, 142)
        self.assertEqual(self.ally.effects["damage_boost"].power, 15)

    def test_cold_blood_blocks_ally_outgoing_damage_and_boosts_next_frost_snake(self):
        from game.battle import Effect
        self.actor.fighter_name = "Наджия"
        self.actor.skin_name = "Хладнокровная Наджия"
        second_enemy = BattleUnit(102, "Враг 2", "enemy", 2, 500, 50)
        self.battle.add_unit(second_enemy)

        # Наджия применяет защиту на Поко.
        self.apply("Наджия", "Хладнокровная Наджия")
        self.assertEqual(self.ally.effects["nadjiya_cold_blood"].power, 100)

        # Входящий урон по Поко не уменьшается.
        incoming = self.battle.apply_attack_damage(self.enemy.unit_id, self.ally.unit_id, 10)
        self.assertEqual(incoming, 10)

        # Следующее действие Поко полностью блокируется; бонус равен
        # половине рассчитанного исходящего урона.
        before = self.enemy.current_health
        self.executor.execute(ActionCommand(
            self.ally.unit_id, "attack", self.enemy.unit_id
        ))
        self.assertEqual(self.enemy.current_health, before)
        self.assertNotIn("nadjiya_cold_blood", self.ally.effects)
        self.assertEqual(self.actor.effects["nadjiya_snake_damage_boost"].power, 15)

        # После одного действия защита исчезает.
        self.assertEqual(
            self.battle.apply_attack_damage(self.ally.unit_id, second_enemy.unit_id, 30),
            30,
        )

        # Бонус не должен исчезать на границе раунда, даже если
        # союзник успел сходить раньше Наджии или между действиями прошёл
        # дополнительный раунд.
        for _ in range(3):
            self.battle.tick_round_effects("player")
        self.assertEqual(self.actor.effects["nadjiya_snake_damage_boost"].power, 15)
        self.executor.turn_manager.current_side = "player"
        self.executor.turn_manager.acted_unit_ids.clear()

        vase_result = self.executor.execute(ActionCommand(
            self.actor.unit_id, "attack", self.enemy.unit_id,
            secondary_target_id=second_enemy.unit_id,
        ))

        # Ваза остаётся на базовых 8, а +15 добавляется только к змее: 37.
        self.assertEqual(self.enemy.current_health, before - 8)
        self.assertEqual(second_enemy.current_health, 500 - 30 - 37)
        self.assertEqual(vase_result.damage, 45)
        self.assertNotIn("nadjiya_snake_damage_boost", self.actor.effects)
        self.assertIn("stun", second_enemy.effects)
        self.assertIn("stun", self.actor.effects)
        self.assertNotIn("nadjiya_poison", second_enemy.effects)

        # Бонус не переносится на ещё одну змею/атаку.
        self.battle.tick_round_effects("player")
        self.assertNotIn("nadjiya_snake_damage_boost", self.actor.effects)

    def test_cold_blood_blocks_every_hit_of_one_multihit_action(self):
        self.actor.fighter_name = "Наджия"
        self.actor.skin_name = "Хладнокровная Наджия"
        self.apply("Наджия", "Хладнокровная Наджия")

        def triple_hit(battle, unit_id, target_id):
            total = 0
            for _ in range(3):
                total += battle.apply_attack_damage(unit_id, target_id, 30)
            return self.executor._result(
                unit_id=unit_id, kind="ability", target_id=target_id,
                damage=total,
            )

        self.executor.register_ability("test_triple_hit", triple_hit)
        self.battle.reset_team_super_charge(100)
        before = self.enemy.current_health
        result = self.executor.execute(ActionCommand(
            self.ally.unit_id, "ability", target_id=self.enemy.unit_id,
            ability_id="test_triple_hit",
        ))

        self.assertEqual(result.damage, 0)
        self.assertEqual(self.enemy.current_health, before)
        self.assertNotIn("nadjiya_cold_blood", self.ally.effects)
        self.assertEqual(
            self.actor.effects["nadjiya_snake_damage_boost"].power, 45
        )

    def test_cold_blood_blocks_direct_apply_damage_from_protected_ally(self):
        from game.battle import Effect
        battle = Battle()
        nadjiya = BattleUnit(1, "Наджия", "player", 21, 300, 30, skin_name="Хладнокровная Наджия")
        ally = BattleUnit(2, "Поко", "player", 22, 300, 30)
        enemy = BattleUnit(101, "Враг", "enemy", 1, 500, 10)
        for unit in (nadjiya, ally, enemy):
            battle.add_unit(unit)
        turns = TurnManager(battle)
        executor = ActionExecutor(battle, turns)
        register_defensive_abilities(executor)

        executor.execute(ActionCommand(nadjiya.unit_id, "defensive", ally.unit_id))
        self.assertIn("nadjiya_cold_blood", ally.effects)

        # Способности некоторых бойцов вызывают apply_damage напрямую,
        # минуя обычный метод расчёта атаки. Проверяем через ActionExecutor,
        # чтобы удостовериться, что источник действия передаётся автоматически.
        def direct_damage(battle_state, unit_id, target_id):
            dealt_damage = battle_state.apply_damage(target_id, 40)
            return executor._result(
                unit_id=unit_id, kind="ability", target_id=target_id,
                damage=dealt_damage,
            )

        executor.register_ability("test_direct_damage", direct_damage)
        battle.reset_team_super_charge(100)
        result = executor.execute(ActionCommand(
            ally.unit_id, "ability", target_id=enemy.unit_id,
            ability_id="test_direct_damage",
        ))
        self.assertEqual(result.damage, 0)
        self.assertEqual(enemy.current_health, 500)
        self.assertNotIn("nadjiya_cold_blood", ally.effects)
        self.assertEqual(nadjiya.effects["nadjiya_snake_damage_boost"].power, 20)

    def test_nadjiya_effects_show_requested_damage_icons_and_values(self):
        from game.battle import Effect
        from game.effect_display import format_effect_status

        protection = Effect("nadjiya_cold_blood", 1, 100, 1)
        boost = Effect("nadjiya_snake_damage_boost", 1, 15, 1, True)
        protection_text = format_effect_status(protection)
        boost_text = format_effect_status(boost)

        self.assertIn("−100% наносимого урона", protection_text)
        self.assertIn("+15 урона", boost_text)

    def test_silence_prevents_super_use(self):
        from game.battle import Effect
        self.actor.effects["silence"] = Effect("silence", 1, 0)
        self.executor.register_ability("test_super", lambda battle, unit_id, target_id: None)
        self.actor.super_charge = 100
        with self.assertRaisesRegex(ValueError, "запретом"):
            self.executor.execute(ActionCommand(1, "ability", ability_id="test_super"))


if __name__ == "__main__":
    unittest.main()

class MortisCurtainTests(unittest.TestCase):
    def test_curtain_has_one_30_percent_miss_roll_for_whole_multihit_attack(self):
        from unittest.mock import patch
        from game.battle import Effect
        battle = Battle()
        enemy = BattleUnit(101, "Робот", "enemy", 1, 300, 20, attack_hits=3)
        ally = BattleUnit(1, "Поко", "player", 21, 200, 30)
        ally.effects["dodge_chance"] = Effect("dodge_chance", 2, 30, 2, True)
        battle.add_unit(enemy)
        battle.add_unit(ally)
        turns = TurnManager(battle)
        turns.current_side = "enemy"
        executor = ActionExecutor(battle, turns)
        with patch("game.action_executor.random.random", return_value=0.1):
            executor.execute(ActionCommand(enemy.unit_id, "attack", ally.unit_id))
        self.assertEqual(ally.current_health, ally.max_health)


class FinalSkinBatchTests(unittest.TestCase):
    def make_battle(self, fighter, skin, enemy_positions=(1, 2)):
        battle = Battle()
        actor = BattleUnit(1, fighter, "player", 22, 300, 30, skin_name=skin)
        ally = BattleUnit(2, "Поко", "player", 21, 200, 30, current_health=100)
        enemies = [
            BattleUnit(101 + i, "Враг", "enemy", pos, 500, 10)
            for i, pos in enumerate(enemy_positions)
        ]
        for unit in (actor, ally, *enemies):
            battle.add_unit(unit)
        turns = TurnManager(battle)
        executor = ActionExecutor(battle, turns)
        register_defensive_abilities(executor)
        return battle, actor, ally, enemies, turns, executor

    def test_logmas_spike_hits_selected_target_and_every_enemy_on_its_row(self):
        _, _, _, enemies, _, executor = self.make_battle(
            "Спайк", "Бревновогодний Спайк", (1, 2, 6)
        )
        result = executor.execute(ActionCommand(1, "attack", 101))
        self.assertEqual(enemies[0].current_health, 460)
        self.assertEqual(enemies[1].current_health, 485)
        self.assertEqual(enemies[2].current_health, 500)
        self.assertEqual(result.damage, 55)

    def test_secret_agent_volt_strike_lands_at_target_next_turn(self):
        _, _, ally, enemies, turns, executor = self.make_battle(
            "Вольт", "Секретный Агент Вольт", (1,)
        )
        executor.execute(ActionCommand(1, "attack", enemies[0].unit_id))
        self.assertEqual(enemies[0].current_health, 500)
        self.assertEqual(enemies[0].effects["volt_delayed_strike"].power, 30)
        turns.current_side = "enemy"
        result = executor.execute(ActionCommand(enemies[0].unit_id, "attack", ally.unit_id))
        self.assertEqual(enemies[0].current_health, 470)
        self.assertNotIn("volt_delayed_strike", enemies[0].effects)
        self.assertGreaterEqual(result.damage, 30)


    def test_secret_agent_volt_level_four_delayed_damage_is_36(self):
        _, actor, _, enemies, _, executor = self.make_battle(
            "Вольт", "Секретный Агент Вольт", (1,)
        )
        actor.effects["volt_level"].power = 4
        executor.execute(ActionCommand(actor.unit_id, "attack", enemies[0].unit_id))
        self.assertEqual(enemies[0].effects["volt_delayed_strike"].power, 36)

    def test_dark_chester_self_damage_and_enemy_damage(self):
        from unittest.mock import patch
        _, actor, _, enemies, _, executor = self.make_battle(
            "Честер", "Темный Честер", (1,)
        )
        with patch("game.skin_abilities.random.choice", return_value=actor):
            result = executor.execute(ActionCommand(1, "attack", enemies[0].unit_id))
        self.assertEqual(actor.current_health, 291)
        self.assertEqual(enemies[0].current_health, 481)
        self.assertEqual(result.damage, 19)

    def test_coffee_white_hits_all_and_can_gain_extra_action(self):
        from unittest.mock import patch
        _, _, _, enemies, _, executor = self.make_battle(
            "Вайт", "Кофейный Вайт", (1, 2)
        )
        with patch("game.skin_abilities.random.random", return_value=0.1):
            result = executor.execute(ActionCommand(1, "attack", enemies[0].unit_id))
        self.assertEqual([enemy.current_health for enemy in enemies], [492, 492])
        self.assertTrue(result.extra_action)

    def test_penguin_icy_fish_attack_is_32_damage(self):
        _, _, _, enemies, _, executor = self.make_battle(
            "Айси", "Пингвиненок Айси", (1,)
        )
        executor.execute(ActionCommand(1, "attack", enemies[0].unit_id))
        self.assertEqual(enemies[0].current_health, 468)

    def test_roller_sky_attack_moves_next_to_target(self):
        battle, actor, _, enemies, _, executor = self.make_battle(
            "Скай", "Роликовая Скай", (1,)
        )
        executor.execute(ActionCommand(1, "attack", enemies[0].unit_id))
        self.assertEqual(enemies[0].current_health, 472)
        self.assertEqual(
            abs((actor.position - 1) // 5 - (enemies[0].position - 1) // 5)
            + abs((actor.position - 1) % 5 - (enemies[0].position - 1) % 5),
            1,
        )
        self.assertIs(battle.get_unit_at(actor.position), actor)

    def test_roller_sky_damages_enemy_on_movement_path(self):
        _, _, _, enemies, _, executor = self.make_battle(
            "Скай", "Роликовая Скай", (1, 7)
        )
        executor.execute(ActionCommand(1, "attack", enemies[0].unit_id))
        self.assertEqual(enemies[0].current_health, 472)
        self.assertEqual(enemies[1].current_health, 486)

    def test_logmas_spike_defense_heals_selected_and_same_row_allies(self):
        _, actor, ally, _, _, executor = self.make_battle(
            "Спайк", "Бревновогодний Спайк", (1,)
        )
        actor.current_health = 100
        result = executor.execute(ActionCommand(1, "defensive", ally.unit_id))
        self.assertEqual(ally.current_health, 132)
        self.assertEqual(actor.current_health, 112)
        self.assertEqual(result.damage, -44)

    def test_secret_agent_volt_bodyguard_redirects_attack(self):
        from unittest.mock import patch
        battle, actor, ally, enemies, turns, executor = self.make_battle(
            "Вольт", "Секретный Агент Вольт", (1,)
        )
        executor.execute(ActionCommand(1, "defensive", ally.unit_id))
        turns.current_side = "enemy"
        with patch("random.random", return_value=0.1):
            battle.apply_attack_damage(enemies[0].unit_id, ally.unit_id, 50)
        self.assertEqual(ally.current_health, 100)
        self.assertEqual(actor.current_health, 250)

    def test_dark_chester_defense_heals_and_applies_vulnerability(self):
        battle, _, ally, _, _, executor = self.make_battle(
            "Честер", "Темный Честер", (1,)
        )
        ally.position = 16
        ally.occupied_positions = (16,)
        battle.units[ally.unit_id].position = 16
        result = executor.execute(ActionCommand(1, "defensive", ally.unit_id))
        self.assertEqual(ally.current_health, 130)
        self.assertEqual(ally.effects["damage_taken_up"].power, 15)
        self.assertEqual(battle.apply_damage(ally.unit_id, 100), 115)
        self.assertEqual(result.damage, -30)

    def test_coffee_white_defense_grants_ally_extra_action_and_damage(self):
        _, _, ally, _, turns, executor = self.make_battle(
            "Вайт", "Кофейный Вайт", (1,)
        )
        turns.acted_unit_ids.add(ally.unit_id)
        executor.execute(ActionCommand(1, "defensive", ally.unit_id))
        self.assertNotIn(ally.unit_id, turns.acted_unit_ids)
        self.assertEqual(ally.effects["damage_boost"].power, 25)

    def test_penguin_icy_defense_adds_70_percent_dodge(self):
        _, _, ally, _, _, executor = self.make_battle(
            "Айси", "Пингвиненок Айси", (1,)
        )
        executor.execute(ActionCommand(1, "defensive", ally.unit_id))
        self.assertEqual(ally.effects["dodge_chance"].power, 70)

    def test_roller_sky_defense_adds_two_turn_reflection(self):
        _, _, ally, _, _, executor = self.make_battle(
            "Скай", "Роликовая Скай", (1,)
        )
        executor.execute(ActionCommand(1, "defensive", ally.unit_id))
        self.assertEqual(ally.effects["damage_reflect"].power, 20)
        self.assertEqual(ally.effects["damage_reflect"].duration, 2)
