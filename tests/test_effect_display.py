import unittest
from game.battle import Effect
from game.effect_display import format_effect_status


class EffectDisplayTests(unittest.TestCase):
    def test_skin_damage_buffs_and_weakness_are_visible(self):
        self.assertIn('emoji-id="5233345176897892050"', format_effect_status(Effect("damage_boost", 1, 20)))
        self.assertIn("+20% · 1 ход", format_effect_status(Effect("damage_boost", 1, 20)))
        self.assertIn("+15% · 3 хода", format_effect_status(Effect("damage_boost", 3, 15)))
        self.assertIn("−40% · 1 ход", format_effect_status(Effect("weakness", 1, 40)))

    def test_mortis_curtain_and_robot_interference_are_visible(self):
        self.assertIn('emoji-id="5235520268595669102"', format_effect_status(Effect("dodge_chance", 2, 30)))
        self.assertIn("30% · 2 хода", format_effect_status(Effect("dodge_chance", 2, 30)))
        self.assertIn('emoji-id="5235520268595669102"', format_effect_status(Effect("interference", 2, 30)))
        self.assertIn("30% · 2 хода", format_effect_status(Effect("interference", 2, 30)))
