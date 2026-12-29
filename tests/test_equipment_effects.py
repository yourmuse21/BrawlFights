import unittest
from pathlib import Path
from game.battle import Battle, BattleUnit, Effect


ROOT = Path(__file__).resolve().parents[1]


class EquipmentMessageMarkupTests(unittest.TestCase):
    def test_equipment_message_edit_helper_parses_custom_emoji_as_html(self):
        source = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")
        start = source.index("async def _edit_message(")
        end = source.index("\n\nasync def _show_battle_result", start)
        helper = source[start:end]
        self.assertIn('if has_custom_emoji(text):', helper)
        self.assertIn('parse_mode="HTML"', helper)

    def test_equipment_screen_and_slot_views_use_html_parse_mode(self):
        source = (ROOT / "bot" / "handlers.py").read_text(encoding="utf-8")
        start = source.index('@router.message(F.text=="Экипировка")')
        end = source.index('@router.callback_query(F.data.startswith("equip:"))', start)
        equipment_views = source[start:end]
        self.assertGreaterEqual(equipment_views.count('parse_mode="HTML"'), 3)
        self.assertIn('await _edit_message(c.message,text,reply_markup=keyboard)', equipment_views)



class EquipmentEffectTests(unittest.TestCase):
    def make_battle(self, attacker_effects=None, target_effects=None, attacker_hp=100):
        battle = Battle()
        attacker = BattleUnit(1, "Тестовый боец", "player", 21, 100, 100,
                              current_health=attacker_hp,
                              gear_effects=attacker_effects or [])
        target = BattleUnit(2, "Противник", "enemy", 1, 300, 10,
                            gear_effects=target_effects or [])
        battle.add_unit(attacker)
        battle.add_unit(target)
        return battle, attacker, target

    def test_armored_reduces_all_incoming_damage_by_five_percent(self):
        battle, attacker, target = self.make_battle(target_effects=[{"id": "armored"}])
        self.assertEqual(battle.apply_damage(target.unit_id, 100), 95)

    def test_amplifier_adds_fifteen_percent_below_half_health(self):
        battle, attacker, target = self.make_battle(
            attacker_effects=[{"id": "amplifier"}], attacker_hp=49
        )
        self.assertEqual(battle.apply_attack_damage(attacker.unit_id, target.unit_id, 100), 115)

    def test_supercharged_adds_three_charge_points(self):
        battle, attacker, target = self.make_battle(
            attacker_effects=[{"id": "supercharged"}]
        )
        self.assertEqual(battle.charge_super(attacker.unit_id), 12)

    def test_white_cloud_reflection_includes_white_weapon_bonus(self):
        battle = Battle()
        attacker = BattleUnit(1, "Противник", "enemy", 1, 300, 10)
        white = BattleUnit(
            2, "Вайт", "player", 21, 170, 20, damage_bonus=7,
        )
        white.effects["white_clouds"].power = 1
        battle.add_unit(attacker)
        battle.add_unit(white)

        battle.apply_attack_damage(attacker.unit_id, white.unit_id, 10)

        self.assertEqual(attacker.current_health, 300 - 35)

    def test_other_reflection_effect_does_not_gain_weapon_bonus(self):
        battle = Battle()
        attacker = BattleUnit(1, "Противник", "enemy", 1, 300, 10)
        defender = BattleUnit(2, "Тестовый боец", "player", 21, 170, 20, damage_bonus=7)
        defender.effects["damage_reflect"] = Effect(
            "damage_reflect", 2, 28, defender.unit_id
        )
        battle.add_unit(attacker)
        battle.add_unit(defender)

        battle.apply_attack_damage(attacker.unit_id, defender.unit_id, 10)

        self.assertEqual(attacker.current_health, 300 - 28)

    def test_lifesteal_restores_eight_percent_of_damage(self):
        battle, attacker, target = self.make_battle(
            attacker_effects=[{"id": "lifesteal"}]
        )
        attacker.current_health = 50
        battle.apply_attack_damage(attacker.unit_id, target.unit_id, 100)
        self.assertEqual(attacker.current_health, 58)


if __name__ == "__main__":
    unittest.main()
