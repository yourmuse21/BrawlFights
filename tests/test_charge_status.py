import unittest

from game.battle import Battle, BattleUnit, Effect
from game.charge_status import get_charge_statuses


class ChargeStatusTests(unittest.TestCase):
    def setUp(self):
        self.battle = Battle()
        self.dynamike = BattleUnit(1, "Динамайк", "player", 21, 225, 31)
        self.frank = BattleUnit(2, "Фрэнк", "player", 22, 430, 30)
        self.tick = BattleUnit(3, "Тик", "player", 23, 150, 19)
        self.target = BattleUnit(4, "Союзник", "player", 24, 250, 22)
        for unit in (self.dynamike, self.frank, self.tick, self.target):
            self.battle.add_unit(unit)

    def test_frank_super_charge_is_visible(self):
        self.battle.delayed_events.append({
            "kind": "frank_charge", "source_id": 2, "remaining_rounds": 2, "total_rounds": 3,
        })
        self.assertEqual(
            get_charge_statuses(self.battle, self.frank),
            ["ЗАРЯДКА СУПЕРА · 2/3"],
        )

    def test_frank_super_charge_starts_at_one_of_three(self):
        self.battle.delayed_events.append({
            "kind": "frank_charge", "source_id": 2, "remaining_rounds": 3, "total_rounds": 3,
        })
        self.assertEqual(get_charge_statuses(self.battle, self.frank), ["ЗАРЯДКА СУПЕРА · 1/3"])

    def test_dynamike_skin_defense_charge_is_visible_with_target(self):
        self.dynamike.effects["skin_charge_dynamike"] = Effect(
            "skin_charge_dynamike", 1, self.target.unit_id, self.dynamike.unit_id, True,
        )
        self.assertEqual(
            get_charge_statuses(self.battle, self.dynamike),
            ["ЗАРЯДКА Z · 2/2 → Союзник"],
        )

    def test_dynamike_skin_defense_starts_at_one_of_two(self):
        self.dynamike.effects["skin_charge_dynamike"] = Effect(
            "skin_charge_dynamike", 2, self.target.unit_id, self.dynamike.unit_id, True,
            skip_first_tick=True,
        )
        self.assertEqual(
            get_charge_statuses(self.battle, self.dynamike),
            ["ЗАРЯДКА Z · 1/2 → Союзник"],
        )

    def test_delayed_super_effects_are_visible(self):
        self.battle.delayed_events.extend([
            {"kind": "dynamike_bomb", "source_id": 1, "remaining_rounds": 2, "total_rounds": 3},
            {"kind": "eve_egg", "source_id": 2, "remaining_rounds": 1, "total_rounds": 3},
            {"kind": "tick_head", "source_id": 3, "remaining_rounds": 1, "total_rounds": 2},
        ])
        self.assertIn("БОМБА ВЗОРВЁТСЯ · 1/3", get_charge_statuses(self.battle, self.dynamike))
        self.assertIn("ЯЙЦО ЕВЫ СРАБОТАЕТ · 2/3", get_charge_statuses(self.battle, self.frank))
        self.assertIn("ГОЛОВА ТИКА АТАКУЕТ · 1/2", get_charge_statuses(self.battle, self.tick))
    def test_boss_and_kaiju_charge_progress_is_displayed(self):
        boss = BattleUnit(10, "Робот-босс", "enemy", 1, 450, 0)
        kaiju = BattleUnit(11, "Кайдзю", "enemy", 2, 950, 0)
        self.battle.add_unit(boss)
        self.battle.add_unit(kaiju)
        self.battle.delayed_events.extend([
            {"kind": "robot_boss_rockets_charge", "source_id": 10,
             "remaining_rounds": 1, "total_rounds": 2},
            {"kind": "kaiju_jump_charge", "source_id": 11,
             "remaining_rounds": 2, "total_rounds": 3},
        ])
        self.assertEqual(
            get_charge_statuses(self.battle, boss),
            ["ЗАРЯДКА РАКЕТНОГО ЗАЛПА · 1/2"],
        )
        self.assertEqual(
            get_charge_statuses(self.battle, kaiju),
            ["ЗАРЯДКА ПРЫЖКА · 1/3"],
        )


if __name__ == "__main__":
    unittest.main()
