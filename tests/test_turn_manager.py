
import unittest

from game.battle import Battle, BattleUnit
from game.turn_manager import TurnManager


class TurnManagerTests(unittest.TestCase):

    def setUp(self):
        self.battle = Battle()

        self.player1 = BattleUnit(
            unit_id=1,
            fighter_name="Шелли",
            side="player",
            position=1,
            max_health=500,
            attack=100,
        )

        self.player2 = BattleUnit(
            unit_id=2,
            fighter_name="Поко",
            side="player",
            position=2,
            max_health=500,
            attack=80,
        )

        self.enemy1 = BattleUnit(
            unit_id=3,
            fighter_name="Враг 1",
            side="enemy",
            position=16,
            max_health=400,
            attack=70,
        )

        self.enemy2 = BattleUnit(
            unit_id=4,
            fighter_name="Враг 2",
            side="enemy",
            position=17,
            max_health=400,
            attack=70,
        )

        for unit in (
            self.player1,
            self.player2,
            self.enemy1,
            self.enemy2,
        ):
            self.battle.add_unit(unit)

        self.turns = TurnManager(self.battle)

    def test_player_starts(self):
        self.assertEqual(self.turns.get_current_side(), "player")

    def test_player_must_finish_before_enemy(self):
        self.turns.complete_action(1)

        self.assertEqual(self.turns.get_current_side(), "player")

        self.turns.complete_action(2)

        self.assertEqual(self.turns.get_current_side(), "enemy")

    def test_enemy_must_finish_before_player(self):
        self.turns.complete_action(1)
        self.turns.complete_action(2)

        self.turns.complete_action(3)

        self.assertEqual(self.turns.get_current_side(), "enemy")

        self.turns.complete_action(4)

        self.assertEqual(self.turns.get_current_side(), "player")

    def test_round_increases_after_enemy_phase(self):
        self.turns.complete_action(1)
        self.turns.complete_action(2)
        self.turns.complete_action(3)
        self.turns.complete_action(4)

        self.assertEqual(self.turns.get_round_number(), 2)

    def test_phase_auto_advances_after_last_pending_unit_dies(self):
        self.turns.complete_action(1)
        self.battle.apply_damage(2, 500)
        self.turns.advance_if_phase_complete()
        self.assertEqual(self.turns.get_current_side(), "enemy")

    def test_player_can_end_turn_early(self):
        self.turns.complete_action(1)
        self.turns.end_current_phase()
        self.assertEqual(self.turns.get_current_side(), "enemy")
        self.assertEqual(self.turns.acted_unit_ids, set())

    def test_player_can_end_turn_when_remaining_fighter_died(self):
        self.turns.complete_action(1)
        self.battle.apply_damage(2, 500)
        self.turns.end_current_phase()
        self.assertEqual(self.turns.get_current_side(), "enemy")

    def test_cannot_end_enemy_phase_with_player_button(self):
        self.turns.complete_action(1)
        self.turns.complete_action(2)
        with self.assertRaises(ValueError):
            self.turns.end_current_phase()

    def test_unit_cannot_act_twice(self):
        self.turns.complete_action(1)

        with self.assertRaises(ValueError):
            self.turns.complete_action(1)

    def test_wrong_side_cannot_act(self):
        with self.assertRaises(ValueError):
            self.turns.complete_action(3)

    def test_dead_unit_does_not_block_phase(self):
        self.battle.apply_damage(2, 500)

        self.turns.complete_action(1)

        self.assertEqual(self.turns.get_current_side(), "enemy")

    def test_stunned_unit_skips_action(self):
        self.battle.apply_stun(1, 1)

        skipped = self.turns.try_skip_stunned_unit(1)

        self.assertTrue(skipped)
        self.assertTrue(self.turns.has_unit_acted(1))

    def test_stunned_unit_does_not_block_phase(self):
        self.battle.apply_stun(1, 1)

        self.turns.try_skip_stunned_unit(1)
        self.turns.complete_action(2)

        self.assertEqual(self.turns.get_current_side(), "enemy")

    def test_pending_units(self):
        pending = self.turns.get_pending_units()

        self.assertEqual(
            [unit.unit_id for unit in pending],
            [1, 2],
        )

        self.turns.complete_action(1)

        pending = self.turns.get_pending_units()

        self.assertEqual(
            [unit.unit_id for unit in pending],
            [2],
        )


if __name__ == "__main__":
    unittest.main()
