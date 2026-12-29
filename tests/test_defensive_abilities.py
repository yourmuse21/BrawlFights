import unittest
from game.action_executor import ActionCommand, ActionExecutor
from game.battle import Battle, BattleUnit, Effect
from game.defensive_abilities import create_defensive_handler, register_defensive_abilities
from game.turn_manager import TurnManager


class DefensiveAbilityTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle()
        self.shelly = BattleUnit(1, "Шелли", "player", 21, 200, 30)
        self.ally = BattleUnit(2, "Поко", "player", 22, 200, 30, current_health=100)
        self.enemy = BattleUnit(101, "Робот", "enemy", 1, 300, 100)
        for unit in (self.shelly, self.ally, self.enemy):
            self.battle.add_unit(unit)
        self.turns = TurnManager(self.battle)
        self.executor = ActionExecutor(self.battle, self.turns)
        register_defensive_abilities(self.executor)

    def apply(self, fighter, actor_id=1, target_id=2):
        actor = self.battle.get_unit(actor_id)
        actor.fighter_name = fighter
        return self.executor.execute(ActionCommand(
            unit_id=actor_id, kind="defensive", target_id=target_id,
        ))

    def test_shelly_heals_selected_ally_25(self):
        self.apply("Шелли")
        self.assertEqual(self.ally.current_health, 125)

    def test_poco_heals_all_living_allies_14(self):
        self.shelly.current_health = 100
        self.ally.current_health = 100
        self.apply("Поко", actor_id=2, target_id=1)
        self.assertEqual(self.shelly.current_health, 114)
        self.assertEqual(self.ally.current_health, 114)

    def test_poco_does_not_require_selected_ally(self):
        self.ally.current_health = 100
        self.shelly.current_health = 100
        self.apply("Поко", actor_id=2, target_id=None)
        self.assertEqual(self.ally.current_health, 114)
        self.assertEqual(self.shelly.current_health, 114)

    def test_dynamike_damages_selected_ally_30_and_each_enemy_25(self):
        self.apply("Динамайк")
        self.assertEqual(self.ally.current_health, 70)
        self.assertEqual(self.enemy.current_health, 275)

    def test_el_primo_redirects_30_percent_to_primo(self):
        self.apply("Эль Примо")
        self.battle.apply_damage(self.ally.unit_id, 100)
        self.assertEqual(self.ally.current_health, 30)
        self.assertEqual(self.shelly.current_health, 170)

    def test_piper_vampirism_heals_25_percent(self):
        self.apply("Пайпер")
        self.ally.current_health = 100
        self.battle.apply_attack_damage(self.ally.unit_id, self.enemy.unit_id, 80)
        self.assertEqual(self.ally.current_health, 120)

    def test_mortis_vampirism_applies_to_ally_35_percent(self):
        self.apply("Мортис")
        self.ally.current_health = 100
        self.battle.apply_attack_damage(self.ally.unit_id, self.enemy.unit_id, 80)
        self.assertEqual(self.ally.current_health, 128)

    def test_eve_poison_guard_poisons_attacker(self):
        self.apply("Ева")
        self.battle.apply_attack_damage(self.enemy.unit_id, self.ally.unit_id, 50)
        self.assertEqual(self.enemy.effects["poison"].duration, 3)
        self.assertEqual(self.enemy.effects["poison"].power, 12)

    def test_frank_cleanses_and_prevents_negative_effects(self):
        self.ally.effects["poison"] = Effect("poison", 2, 10)
        self.apply("Фрэнк")
        self.assertNotIn("poison", self.ally.effects)
        self.assertFalse(self.battle.apply_stun(self.ally.unit_id, 1))

    def test_tick_shields_75_percent_and_reflects_15(self):
        self.apply("Тик")
        before_enemy = self.enemy.current_health
        dealt = self.battle.apply_attack_damage(self.enemy.unit_id, self.ally.unit_id, 100)
        self.assertEqual(dealt, 25)
        self.assertEqual(self.enemy.current_health, before_enemy - 15)

    def test_defensive_action_consumes_one_turn_without_super_charge(self):
        result = self.apply("Шелли")
        self.assertEqual(result.kind, "defensive")
        self.assertTrue(self.turns.has_unit_acted(1))
        self.assertEqual(self.shelly.super_charge, 0)

    def test_defensive_effect_duration_ticks_by_enemy_round_not_ally_action(self):
        self.apply("Тик")
        shield = self.ally.effects["percent_shield"]
        self.battle.tick_effects(self.ally.unit_id)
        self.assertEqual(shield.duration, 1)
        self.battle.tick_round_effects("player")
        self.assertNotIn("percent_shield", self.ally.effects)

    def test_tick_reflects_even_if_shield_reduces_damage_to_zero(self):
        self.apply("Тик")
        self.battle.apply_attack_damage(self.enemy.unit_id, self.ally.unit_id, 1)
        self.assertEqual(self.enemy.current_health, 285)
        self.assertEqual(self.ally.current_health, 100)


if __name__ == "__main__":
    unittest.main()
