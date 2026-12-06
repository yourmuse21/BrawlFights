
import unittest

from game.battle import Battle, BattleUnit
from game.ai import EnemyAI, AIOption


class EnemyAITests(unittest.TestCase):

    def setUp(self):
        self.battle = Battle()

        self.player = BattleUnit(
            unit_id=1,
            fighter_name="Шелли",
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
            max_health=300,
            attack=50,
        )

        self.battle.add_unit(self.player)
        self.battle.add_unit(self.enemy)

        self.ai = EnemyAI()

    def test_enemy_can_choose_normal_attack(self):
        action = self.ai.choose_action(
            self.battle,
            self.enemy,
            [AIOption(kind="attack")],
        )

        self.assertIsNotNone(action)
        self.assertEqual(action.kind, "attack")
        self.assertEqual(action.target_id, self.player.unit_id)

    def test_enemy_can_choose_ability(self):
        action = self.ai.choose_action(
            self.battle,
            self.enemy,
            [AIOption(kind="ability", ability_id="test_ability")],
        )

        self.assertIsNotNone(action)
        self.assertEqual(action.kind, "ability")
        self.assertEqual(action.ability_id, "test_ability")

    def test_enemy_can_choose_defense(self):
        action = self.ai.choose_action(
            self.battle,
            self.enemy,
            [AIOption(kind="defend")],
        )

        self.assertIsNotNone(action)
        self.assertEqual(action.kind, "defend")

    def test_enemy_can_act_only_once_per_turn(self):
        options = [AIOption(kind="attack")]

        first_action = self.ai.choose_action(
            self.battle,
            self.enemy,
            options,
        )

        second_action = self.ai.choose_action(
            self.battle,
            self.enemy,
            options,
        )

        self.assertIsNotNone(first_action)
        self.assertIsNone(second_action)

    def test_enemy_can_act_again_after_new_turn(self):
        options = [AIOption(kind="attack")]

        self.ai.choose_action(self.battle, self.enemy, options)
        self.ai.begin_turn()

        action = self.ai.choose_action(
            self.battle,
            self.enemy,
            options,
        )

        self.assertIsNotNone(action)

    def test_dead_enemy_cannot_act(self):
        self.battle.apply_damage(self.enemy.unit_id, 300)

        action = self.ai.choose_action(
            self.battle,
            self.enemy,
            [AIOption(kind="attack")],
        )

        self.assertIsNone(action)

    def test_finished_battle_blocks_ai(self):
        self.battle.apply_damage(self.enemy.unit_id, 300)

        action = self.ai.choose_action(
            self.battle,
            self.enemy,
            [AIOption(kind="attack")],
        )

        self.assertIsNone(action)

    def test_ai_rejects_player_unit(self):
        with self.assertRaises(ValueError):
            self.ai.choose_action(
                self.battle,
                self.player,
                [AIOption(kind="attack")],
            )

    def test_attack_without_targets_returns_none(self):
        self.battle.apply_damage(self.player.unit_id, 500)

        action = self.ai.choose_action(
            self.battle,
            self.enemy,
            [AIOption(kind="attack")],
        )

        self.assertIsNone(action)

    def test_ability_can_select_specific_targets(self):
        second_player = BattleUnit(
            unit_id=3,
            fighter_name="Поко",
            side="player",
            position=2,
            max_health=400,
            attack=80,
        )
        self.battle.add_unit(second_player)

        action = self.ai.choose_action(
            self.battle,
            self.enemy,
            [
                AIOption(
                    kind="ability",
                    ability_id="targeted_ability",
                    target_ids=[3],
                )
            ],
        )

        self.assertIsNotNone(action)
        self.assertEqual(action.target_id, 3)

    def test_ability_without_valid_targets_returns_none(self):
        action = self.ai.choose_action(
            self.battle,
            self.enemy,
            [
                AIOption(
                    kind="ability",
                    ability_id="targeted_ability",
                    target_ids=[999],
                )
            ],
        )

        self.assertIsNone(action)


if __name__ == "__main__":
    unittest.main()
