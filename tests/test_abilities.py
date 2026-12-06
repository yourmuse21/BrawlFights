import unittest

from game.battle import Battle, BattleUnit
from game.abilities import create_el_primo_super, create_piper_super
from game.targeting import get_column, get_row


class AbilityTests(unittest.TestCase):
    def make_battle(self):
        battle = Battle()
        primo = BattleUnit(
            unit_id=1,
            fighter_name="El Primo",
            side="player",
            position=1,
            max_health=500,
            attack=100,
        )
        enemy = BattleUnit(
            unit_id=2,
            fighter_name="Enemy",
            side="enemy",
            position=16,
            max_health=500,
            attack=50,
        )
        battle.add_unit(primo)
        battle.add_unit(enemy)
        return battle

    def test_el_primo_super_damages_target_and_moves_adjacent(self):
        battle = self.make_battle()
        handler = create_el_primo_super(55)

        result = handler(battle, 1, None)

        enemy = battle.get_unit(2)
        primo = battle.get_unit(1)

        self.assertEqual(result.target_id, 2)
        self.assertEqual(result.damage, 55)
        self.assertEqual(enemy.current_health, 445)
        self.assertEqual(len(result.movements), 1)

        distance = max(
            abs(get_row(primo.position) - get_row(enemy.position)),
            abs(get_column(primo.position) - get_column(enemy.position)),
        )
        self.assertEqual(distance, 1)

    def test_piper_super_attacks_nearest_enemy_before_moving(self):
        battle = Battle()
        piper = BattleUnit(
            unit_id=1,
            fighter_name="Piper",
            side="player",
            position=1,
            max_health=500,
            attack=100,
        )
        nearest = BattleUnit(
            unit_id=2,
            fighter_name="Nearest",
            side="enemy",
            position=16,
            max_health=500,
            attack=50,
        )
        farther = BattleUnit(
            unit_id=3,
            fighter_name="Farther",
            side="enemy",
            position=17,
            max_health=500,
            attack=50,
        )
        battle.add_unit(piper)
        battle.add_unit(nearest)
        battle.add_unit(farther)

        result = create_piper_super(55)(battle, 1, None)

        self.assertEqual(result.target_id, 2)
        self.assertEqual(result.damage, 55)
        self.assertEqual(nearest.current_health, 445)
        self.assertEqual(farther.current_health, 500)
        self.assertEqual(len(result.movements), 1)
        self.assertNotEqual(piper.position, 1)

    def test_piper_moves_to_cell_farthest_from_nearest_living_enemy(self):
        battle = Battle()
        piper = BattleUnit(
            unit_id=1,
            fighter_name="Piper",
            side="player",
            position=1,
            max_health=500,
            attack=100,
        )
        enemy_a = BattleUnit(
            unit_id=2,
            fighter_name="Enemy A",
            side="enemy",
            position=16,
            max_health=500,
            attack=50,
        )
        enemy_b = BattleUnit(
            unit_id=3,
            fighter_name="Enemy B",
            side="enemy",
            position=17,
            max_health=500,
            attack=50,
        )

        battle.add_unit(piper)
        battle.add_unit(enemy_a)
        battle.add_unit(enemy_b)

        result = create_piper_super(55)(battle, 1, None)

        self.assertEqual(result.target_id, 2)
        self.assertEqual(piper.position, 5)
        self.assertEqual(len(result.movements), 1)


    def test_piper_still_moves_after_killing_last_enemy(self):
        battle = Battle()
        piper = BattleUnit(1, "Пайпер", "player", 1, 500, 100)
        last_enemy = BattleUnit(2, "Последний враг", "enemy", 16, 40, 10)
        battle.add_unit(piper)
        battle.add_unit(last_enemy)

        result = create_piper_super(55)(battle, 1, None)

        self.assertEqual(result.target_id, 2)
        self.assertEqual(result.damage, 40)
        self.assertTrue(battle.is_finished)
        self.assertEqual(battle.winner, "player")
        self.assertNotEqual(piper.position, 1)
        self.assertEqual(len(result.movements), 1)

    def test_piper_chooses_cell_maximizing_distance_to_nearest_survivor(self):
        battle = Battle()
        piper = BattleUnit(1, "Пайпер", "player", 1, 500, 100)
        nearest = BattleUnit(2, "Ближний", "enemy", 16, 500, 10)
        second = BattleUnit(3, "Второй", "enemy", 18, 500, 10)
        third = BattleUnit(4, "Третий", "enemy", 25, 500, 10)
        for unit in (piper, nearest, second, third):
            battle.add_unit(unit)

        result = create_piper_super(55)(battle, 1, None)

        self.assertEqual(result.target_id, 2)
        chosen = piper.position
        def nearest_enemy_distance(position):
            row, col = get_row(position), get_column(position)
            return min(
                abs(get_row(enemy.position) - row)
                + abs(get_column(enemy.position) - col)
                for enemy in battle.get_alive_units("enemy")
            )
        best_distance = max(
            nearest_enemy_distance(position)
            for position in range(1, 26)
            if position == chosen or battle.get_unit_at(position) is None
        )
        self.assertEqual(nearest_enemy_distance(chosen), best_distance)
        self.assertEqual(len(result.movements), 1)

    def test_abilities_reject_negative_damage(self):
        with self.assertRaises(ValueError):
            create_el_primo_super(-1)

        with self.assertRaises(ValueError):
            create_piper_super(-1)


if __name__ == "__main__":
    unittest.main()

class ShellySuperTests(unittest.TestCase):
    def test_shelly_hits_highest_hp_and_enemy_behind_vertically(self):
        from game.abilities import create_shelly_super
        battle = Battle()
        shelly = BattleUnit(1, "Шелли", "player", 21, 500, 50)
        weak = BattleUnit(2, "Робот A", "enemy", 1, 100, 10)
        strong = BattleUnit(3, "Робот B", "enemy", 2, 200, 10)
        behind = BattleUnit(4, "Робот C", "enemy", 7, 100, 10)
        for unit in (shelly, weak, strong, behind):
            battle.add_unit(unit)
        result = create_shelly_super(70, 35)(battle, 1, None)
        self.assertEqual(result.target_id, 3)
        self.assertEqual(strong.current_health, 130)
        self.assertEqual(behind.current_health, 65)
        self.assertEqual(weak.current_health, 100)
        self.assertEqual(set(result.affected_target_ids), {3, 4})


def test_shelly_super_adds_weapon_bonus_to_each_direct_hit():
    from game.abilities import create_shelly_super
    battle = Battle()
    shelly = BattleUnit(1, "Шелли", "player", 21, 500, 50, damage_bonus=10)
    main_target = BattleUnit(2, "Основная цель", "enemy", 6, 200, 10)
    behind_target = BattleUnit(3, "Цель за ней", "enemy", 11, 100, 10)
    battle.add_unit(shelly)
    battle.add_unit(main_target)
    battle.add_unit(behind_target)

    result = create_shelly_super(70, 35)(battle, 1, None)

    # Обе цели находятся на одной вертикали с Шелли, поэтому пассивка
    # увеличивает прямой урон супера на 50% после бонуса оружия.
    assert result.damage == 187
    assert main_target.current_health == 80
    assert behind_target.current_health == 33
