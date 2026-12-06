
import unittest

from game.battle import Battle, BattleUnit


class ShieldTests(unittest.TestCase):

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
            max_health=500,
            attack=100,
        )

        self.battle.add_unit(self.player)
        self.battle.add_unit(self.enemy)

    def test_single_percent_shield(self):
        self.battle.apply_percent_shield(1, 2, 3, 30)

        damage = self.battle.apply_damage(1, 100)

        self.assertEqual(damage, 70)
        self.assertEqual(self.player.current_health, 430)

    def test_shields_from_different_sources_apply_sequentially(self):
        self.battle.apply_percent_shield(1, 2, 3, 20)
        self.battle.apply_percent_shield(1, 3, 3, 20)

        damage = self.battle.apply_damage(1, 100)

        self.assertEqual(damage, 64)

    def test_same_source_refreshes_duration(self):
        self.battle.apply_percent_shield(1, 2, 2, 30)
        self.battle.apply_percent_shield(1, 2, 5, 30)

        shield = self.player.effects["shield:2"]

        self.assertEqual(shield.duration, 5)
        self.assertEqual(shield.power, 30)

    def test_same_source_does_not_create_second_shield(self):
        self.battle.apply_percent_shield(1, 2, 2, 30)
        self.battle.apply_percent_shield(1, 2, 5, 30)

        shields = [
            effect
            for effect in self.player.effects.values()
            if effect.name == "percent_shield"
        ]

        self.assertEqual(len(shields), 1)

    def test_same_source_cannot_change_shield_percent(self):
        self.battle.apply_percent_shield(1, 2, 2, 30)

        with self.assertRaises(ValueError):
            self.battle.apply_percent_shield(1, 2, 5, 40)

    def test_shield_expires_after_duration(self):
        self.battle.apply_percent_shield(1, 2, 1, 30)

        self.battle.tick_effects(1)

        self.assertNotIn("shield:2", self.player.effects)

    def test_shield_does_not_reduce_damage_after_expiration(self):
        self.battle.apply_percent_shield(1, 2, 1, 30)
        self.battle.tick_effects(1)

        damage = self.battle.apply_damage(1, 100)

        self.assertEqual(damage, 100)

    def test_dead_unit_cannot_receive_shield(self):
        self.battle.apply_damage(1, 500)

        result = self.battle.apply_percent_shield(1, 2, 3, 30)

        self.assertFalse(result)


if __name__ == "__main__":
    unittest.main()
