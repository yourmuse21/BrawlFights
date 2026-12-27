
import unittest

from game.ai import AIAction
from game.action_executor import (
    ActionCommand,
    ActionExecutor,
    ActionResult,
)
from game.battle import Battle, BattleUnit
from game.turn_manager import TurnManager


class ActionExecutorTests(unittest.TestCase):

    def setUp(self):
        self.battle = Battle()

        self.player = BattleUnit(
            unit_id=1,
            fighter_name="Тестовый боец",
            side="player",
            position=1,
            max_health=500,
            attack=100,
        )

        self.enemy = BattleUnit(
            unit_id=2,
            fighter_name="Враг",
            side="enemy",
            position=16,
            max_health=500,
            attack=80,
        )

        self.battle.add_unit(self.player)
        self.battle.add_unit(self.enemy)

        self.turns = TurnManager(self.battle)
        self.executor = ActionExecutor(self.battle, self.turns)

    def test_trashcan_robot_attack_applies_two_turn_poison(self):
        self.enemy.fighter_name = "Робот в мусорке"
        self.enemy.attack = 18
        self.turns.current_side = "enemy"

        result = self.executor.execute(
            ActionCommand(unit_id=2, kind="attack", target_id=1)
        )

        self.assertEqual(result.damage, 18)
        self.assertEqual(self.player.current_health, 482)
        self.assertIn("poison", self.player.effects)
        self.assertEqual(self.player.effects["poison"].duration, 2)
        self.assertEqual(self.player.effects["poison"].power, 8)

    def test_trashcan_robot_reapplies_poison_without_stacking(self):
        from game.battle import Effect
        self.player.effects["poison"] = Effect("poison", duration=1, power=3)
        self.enemy.fighter_name = "Робот в мусорке"
        self.enemy.attack = 18
        self.turns.current_side = "enemy"

        self.executor.execute(
            ActionCommand(unit_id=2, kind="attack", target_id=1)
        )

        self.assertEqual(self.player.effects["poison"].duration, 2)
        self.assertEqual(self.player.effects["poison"].power, 8)

    def test_skin_attack_does_not_inherit_thrower_or_piercing_targeting(self):
        attacker = BattleUnit(
            unit_id=10, fighter_name="Динамайк", side="player",
            position=25, max_health=300, attack=30,
            skin_name="Взрывной волшебник Диномайк",
        )
        front = BattleUnit(11, "Передний враг", "enemy", 21, 200, 0)
        behind = BattleUnit(12, "Задний враг", "enemy", 16, 200, 0)
        battle = Battle()
        for unit in (attacker, front, behind):
            battle.add_unit(unit)
        turns = TurnManager(battle)
        executor = ActionExecutor(battle, turns)

        # Даже если вызывающая сторона передала thrower/piercing,
        # атака активного скина должна ограничить выбор передней линией.
        with self.assertRaisesRegex(ValueError, "цель недоступна"):
            executor.execute(ActionCommand(
                unit_id=attacker.unit_id, kind="attack",
                target_id=behind.unit_id, attack_type="thrower",
            ))

        self.assertEqual(behind.current_health, 200)
        self.assertFalse(turns.has_unit_acted(attacker.unit_id))

    def test_normal_attack(self):
        result = self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="attack",
                target_id=2,
            )
        )

        self.assertEqual(result.damage, 100)
        self.assertEqual(self.enemy.current_health, 400)

    def test_eve_basic_attack_fires_three_eggs_with_declining_damage(self):
        self.player.fighter_name = "Ева"
        self.player.attack = 24
        result = self.executor.execute(ActionCommand(unit_id=1, kind="attack", target_id=2))
        self.assertEqual(result.damage, 56)
        self.assertEqual(self.enemy.current_health, 444)
        self.assertEqual(result.affected_target_ids, (2,))

    def test_eve_basic_attack_stops_when_target_dies_mid_volley(self):
        self.player.fighter_name = "Ева"
        self.enemy.current_health = 30
        result = self.executor.execute(ActionCommand(unit_id=1, kind="attack", target_id=2))
        self.assertEqual(result.damage, 30)
        self.assertFalse(self.enemy.is_alive)

    def test_volt_level_three_can_select_enemy_behind_front_line(self):
        volt = BattleUnit(10, "Вольт", "player", 25, 240, 28)
        front = BattleUnit(11, "Front", "enemy", 21, 100, 0)
        behind = BattleUnit(12, "Behind", "enemy", 16, 100, 0)
        volt.effects["volt_level"].power = 3
        battle = Battle()
        battle.add_unit(volt)
        battle.add_unit(front)
        battle.add_unit(behind)
        turns = TurnManager(battle)
        executor = ActionExecutor(battle, turns)

        result = executor.execute(ActionCommand(
            unit_id=volt.unit_id, kind="attack", target_id=behind.unit_id,
        ))

        self.assertEqual(result.affected_target_ids, (behind.unit_id, front.unit_id))
        self.assertEqual(behind.current_health, 72)
        self.assertEqual(front.current_health, 86)

    def test_normal_attack_adds_weapon_damage_bonus(self):
        self.player.damage_bonus = 15
        result = self.executor.execute(
            ActionCommand(unit_id=1, kind="attack", target_id=2)
        )
        self.assertEqual(result.damage, 115)
        self.assertEqual(self.enemy.current_health, 385)

    def test_attack_charges_super(self):
        self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="attack",
                target_id=2,
            )
        )

        self.assertEqual(self.player.super_charge, 9)

    def test_attack_uses_percent_shield(self):
        self.battle.apply_percent_shield(
            target_id=2,
            source_id=1,
            duration=3,
            reduction_percent=30,
        )

        result = self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="attack",
                target_id=2,
            )
        )

        self.assertEqual(result.damage, 70)
        self.assertEqual(self.enemy.current_health, 430)

    def test_invalid_target_does_not_consume_action(self):
        with self.assertRaises(ValueError):
            self.executor.execute(
                ActionCommand(
                    unit_id=1,
                    kind="attack",
                    target_id=999,
                )
            )

        self.assertFalse(self.turns.has_unit_acted(1))
        self.assertEqual(self.turns.get_current_side(), "player")

    def test_unit_cannot_act_twice(self):
        self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="attack",
                target_id=2,
            )
        )

        with self.assertRaises(ValueError):
            self.executor.execute(
                ActionCommand(
                    unit_id=1,
                    kind="attack",
                    target_id=2,
                )
            )

    def test_defend_applies_shield(self):
        result = self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="defend",
                shield_percent=30,
                shield_duration=3,
            )
        )

        self.assertTrue(result.shield_applied)
        self.assertIn("shield:1", self.player.effects)
        self.assertEqual(self.turns.get_current_side(), "enemy")

    def test_defend_rejects_ally_target_without_consuming_action(self):
        ally = BattleUnit(
            unit_id=3, fighter_name="Поко", side="player", position=2,
            max_health=400, attack=50,
        )
        self.battle.add_unit(ally)

        with self.assertRaisesRegex(ValueError, "только к себе"):
            self.executor.execute(ActionCommand(
                unit_id=1, kind="defend", target_id=3,
                shield_percent=25, shield_duration=2,
            ))

        self.assertFalse(self.turns.has_unit_acted(1))
        self.assertNotIn("shield:1", ally.effects)

    def test_defend_rejects_enemy_target_without_consuming_action(self):
        with self.assertRaisesRegex(ValueError, "только к себе"):
            self.executor.execute(ActionCommand(
                unit_id=1, kind="defend", target_id=2,
                shield_percent=25, shield_duration=2,
            ))

        self.assertFalse(self.turns.has_unit_acted(1))
        self.assertNotIn("shield:1", self.enemy.effects)

    def test_defend_reduces_incoming_damage(self):
        self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="defend",
                shield_percent=25,
                shield_duration=3,
            )
        )

        damage = self.battle.apply_damage(1, 100)

        self.assertEqual(damage, 75)
        self.assertEqual(self.player.current_health, 425)

    def test_registered_ability(self):
        def heal_ability(battle, unit_id, target_id):
            healed = battle.heal(target_id, 50)

            return ActionResult(
                unit_id=unit_id,
                kind="ability",
                target_id=target_id,
                damage=-healed,
            )

        self.player.current_health = 400
        self.player.super_charge = 100

        self.executor.register_ability(
            "test_heal",
            heal_ability,
        )

        result = self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="ability",
                target_id=1,
                ability_id="test_heal",
            )
        )

        self.assertEqual(self.player.current_health, 450)
        self.assertEqual(result.damage, -50)
        self.assertEqual(self.turns.get_current_side(), "enemy")

    def test_ability_requires_full_super_charge(self):
        called = []

        def ability(battle, unit_id, target_id):
            called.append(True)
            return ActionResult(unit_id=unit_id, kind="ability")

        self.executor.register_ability("charged", ability)
        self.player.super_charge = 99

        with self.assertRaises(ValueError):
            self.executor.execute(ActionCommand(
                unit_id=1, kind="ability", ability_id="charged",
            ))

        self.assertEqual(called, [])
        self.assertEqual(self.player.super_charge, 99)
        self.assertFalse(self.turns.has_unit_acted(1))

    def test_successful_ability_consumes_super_charge(self):
        def ability(battle, unit_id, target_id):
            return ActionResult(unit_id=unit_id, kind="ability")

        self.executor.register_ability("charged", ability)
        self.player.super_charge = 100

        self.executor.execute(ActionCommand(
            unit_id=1, kind="ability", ability_id="charged",
        ))

        self.assertEqual(self.player.super_charge, 0)

    def test_failed_ability_does_not_consume_super_charge(self):
        def ability(battle, unit_id, target_id):
            raise ValueError("Ability failed.")

        self.executor.register_ability("broken", ability)
        self.player.super_charge = 100

        with self.assertRaises(ValueError):
            self.executor.execute(ActionCommand(
                unit_id=1, kind="ability", ability_id="broken",
            ))

        self.assertEqual(self.player.super_charge, 100)
        self.assertFalse(self.turns.has_unit_acted(1))

    def test_unregistered_ability_does_not_consume_action(self):
        with self.assertRaises(ValueError):
            self.executor.execute(
                ActionCommand(
                    unit_id=1,
                    kind="ability",
                    ability_id="unknown",
                )
            )

        self.assertFalse(self.turns.has_unit_acted(1))

    def test_poison_can_defeat_actor_after_action_without_breaking_turn_phase(self):
        ally = BattleUnit(
            unit_id=3, fighter_name="Поко", side="player", position=2,
            max_health=200, attack=20,
        )
        self.battle.add_unit(ally)
        self.player.current_health = 5
        self.battle.apply_poison(self.player.unit_id, duration=1, damage=5)

        result = self.executor.execute(ActionCommand(
            unit_id=self.player.unit_id, kind="attack", target_id=self.enemy.unit_id,
        ))

        self.assertFalse(self.player.is_alive)
        self.assertTrue(self.battle.get_unit(ally.unit_id).is_alive)
        self.assertIn(self.player.unit_id, self.turns.acted_unit_ids)
        self.assertEqual(result.damage, 100)
        self.assertFalse(self.battle.is_finished)

    def test_stunned_unit_skips_action(self):
        self.battle.apply_stun(1, 1)

        result = self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="attack",
                target_id=2,
            )
        )

        self.assertTrue(result.skipped)
        self.assertEqual(self.enemy.current_health, 500)
        self.assertEqual(self.turns.get_current_side(), "enemy")

    def test_battle_finishes_after_last_enemy_is_defeated(self):
        self.enemy.current_health = 100

        result = self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="attack",
                target_id=2,
            )
        )

        self.assertTrue(self.battle.is_finished)
        self.assertEqual(self.battle.winner, "player")
        self.assertTrue(result.battle_finished)
        self.assertEqual(result.winner, "player")

    def test_ai_action_execution(self):
        self.executor.execute(
            ActionCommand(
                unit_id=1,
                kind="attack",
                target_id=2,
            )
        )

        result = self.executor.execute_ai_action(
            AIAction(
                unit_id=2,
                kind="attack",
                target_id=1,
                attack_type="normal",
            )
        )

        self.assertEqual(result.damage, 80)
        self.assertEqual(self.player.current_health, 420)

    def test_enemy_cannot_act_during_player_phase(self):
        with self.assertRaises(ValueError):
            self.executor.execute_ai_action(
                AIAction(
                    unit_id=2,
                    kind="attack",
                    target_id=1,
                    attack_type="normal",
                )
            )




    def test_normal_attack_hits_frontline_instead_of_selected_target(self):
        self.enemy.position = 21

        frontline = BattleUnit(
            unit_id=3, fighter_name="Frontline", side="enemy",
            position=16, max_health=500, attack=50,
        )
        self.battle.add_unit(frontline)

        result = self.executor.execute(ActionCommand(
            unit_id=1, kind="attack", target_id=2,
        ))

        # В этом старом тестовом расположении выбранный враг в ряду 5
        # ближе к игроку, чем враг в ряду 4.
        self.assertEqual(frontline.current_health, 500)
        self.assertEqual(self.enemy.current_health, 400)
        self.assertEqual(result.affected_target_ids, (2,))
        self.assertEqual(result.damage, 100)

    def test_piercing_attack_hits_selected_target_behind_frontline(self):
        self.enemy.position = 21

        frontline = BattleUnit(
            unit_id=3, fighter_name="Frontline", side="enemy",
            position=16, max_health=500, attack=50,
        )
        self.battle.add_unit(frontline)

        result = self.executor.execute(ActionCommand(
            unit_id=1, kind="attack", target_id=2,
            attack_type="piercing",
        ))

        self.assertEqual(frontline.current_health, 500)
        self.assertEqual(self.enemy.current_health, 400)
        self.assertEqual(result.affected_target_ids, (2,))
        self.assertEqual(result.damage, 100)

    def test_column_attack_hits_all_enemies_in_selected_column(self):
        self.enemy.position = 21

        frontline = BattleUnit(
            unit_id=3, fighter_name="Frontline", side="enemy",
            position=16, max_health=500, attack=50,
        )
        other_column = BattleUnit(
            unit_id=4, fighter_name="Other", side="enemy",
            position=17, max_health=500, attack=50,
        )
        self.battle.add_unit(frontline)
        self.battle.add_unit(other_column)

        result = self.executor.execute(ActionCommand(
            unit_id=1, kind="attack", target_id=2,
            attack_type="column",
        ))

        self.assertEqual(frontline.current_health, 400)
        self.assertEqual(self.enemy.current_health, 400)
        self.assertEqual(other_column.current_health, 500)
        self.assertEqual(result.affected_target_ids, (2, 3))
        self.assertEqual(result.damage, 200)

    def test_all_attack_hits_every_enemy_on_the_field(self):
        second_enemy = BattleUnit(
            unit_id=3, fighter_name="Second", side="enemy",
            position=17, max_health=500, attack=50,
        )
        self.battle.add_unit(second_enemy)

        result = self.executor.execute(ActionCommand(
            unit_id=1, kind="attack", attack_type="all",
        ))

        self.assertEqual(self.enemy.current_health, 400)
        self.assertEqual(second_enemy.current_health, 400)
        self.assertEqual(result.affected_target_ids, (2, 3))
        self.assertEqual(result.damage, 200)


if __name__ == "__main__":
    unittest.main()

class FighterSpecificTargetingTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle()
        self.player = BattleUnit(1, "Тестовый боец", "player", 1, 500, 100)
        self.front = BattleUnit(2, "Передний враг", "enemy", 21, 500, 10)
        self.back = BattleUnit(3, "Задний враг", "enemy", 16, 500, 10)
        for unit in (self.player, self.front, self.back):
            self.battle.add_unit(unit)
        self.turns = TurnManager(self.battle)
        self.executor = ActionExecutor(self.battle, self.turns)

    def test_regular_fighter_can_only_select_front_enemy(self):
        result = self.executor.execute(ActionCommand(1, "attack", target_id=2))
        self.assertEqual(result.affected_target_ids, (2,))
        self.assertEqual(self.front.current_health, 400)
        self.assertEqual(self.back.current_health, 500)

    def test_tick_can_choose_target_behind_frontline(self):
        self.player.fighter_name = "Тик"
        result = self.executor.execute(ActionCommand(1, "attack", target_id=3))
        self.assertEqual(result.kind, "charge")
        self.assertEqual(self.battle.delayed_events[-1]["target_id"], 3)

    def test_dynamike_can_choose_any_target_and_keeps_it_as_bonus_target(self):
        self.player.fighter_name = "Динамайк"
        result = self.executor.execute(ActionCommand(1, "attack", target_id=3))
        self.assertEqual(result.kind, "charge")
        self.assertEqual(self.battle.delayed_events[-1]["target_id"], 3)

    def test_poco_hits_every_enemy_on_selected_vertical_line(self):
        self.player.fighter_name = "Поко"
        result = self.executor.execute(ActionCommand(1, "attack", target_id=3))
        self.assertEqual(set(result.affected_target_ids), {2, 3})
        self.assertEqual(self.front.current_health, 400)
        self.assertEqual(self.back.current_health, 400)

    def test_robot_hits_first_player_from_top_down(self):
        battle = Battle()
        upper = BattleUnit(1, "Верхний боец", "player", 1, 500, 10)
        lower = BattleUnit(2, "Нижний боец", "player", 21, 500, 10)
        robot = BattleUnit(3, "Робот-стрелок", "enemy", 6, 500, 80)
        for unit in (upper, lower, robot):
            battle.add_unit(unit)
        turns = TurnManager(battle)
        turns.current_side = "enemy"
        executor = ActionExecutor(battle, turns)
        result = executor.execute(ActionCommand(3, "attack", target_id=1))
        self.assertEqual(result.affected_target_ids, (1,))
        self.assertEqual(upper.current_health, 420)
        self.assertEqual(lower.current_health, 500)
