import unittest

from game.battle import Battle, BattleUnit
from game.battle_view import format_battle_board


class BattleViewTests(unittest.TestCase):
    def test_renders_player_and_enemy_positions_with_legend(self):
        battle = Battle()
        battle.add_unit(BattleUnit(1, "Шелли", "player", 3, 200, 30))
        battle.add_unit(BattleUnit(2, "Поко", "player", 7, 180, 20))
        battle.add_unit(BattleUnit(101, "Робот-боксёр", "enemy", 18, 150, 25))

        board = format_battle_board(battle)

        self.assertIn("ПОЛЕ БОЯ 5×5", board)
        header = board.splitlines()[1]
        self.assertIn("1", header)
        self.assertIn("5", header)
        self.assertNotIn("[<tg-emoji", board)
        self.assertNotIn("</tg-emoji>]", board)
        self.assertIn('emoji-id="5235686707168326327"', board)
        self.assertIn('emoji-id="5235904526434741430"', board)
        self.assertIn('emoji-id="5235951865564276042"', board)
        self.assertIn("P1 — <tg-emoji", board)
        self.assertIn(" Шелли", board)
        self.assertIn("E1 — <tg-emoji", board)

    def test_equipped_skin_is_visible_in_battle_legend(self):
        battle = Battle()
        battle.add_unit(BattleUnit(1, "Шелли", "player", 21, 200, 30, skin_name="Бандитка Шелли"))
        board = format_battle_board(battle)
        self.assertIn("P1 — <tg-emoji emoji-id=\"5233598232076004762\">👤</tg-emoji> Шелли · Бандитка Шелли", board)

    def test_multicell_enemy_uses_same_marker_in_every_cell(self):
        battle = Battle()
        battle.add_unit(BattleUnit(
            101, "Кайдзю", "enemy", 18, 1000, 100,
            occupied_positions=(17, 18, 19, 22, 23, 24),
        ))

        board = format_battle_board(battle)

        self.assertEqual(board.count('emoji-id="5235841098357711929"'), 7)
        self.assertIn("E1 — <tg-emoji", board)

    def test_dead_units_are_not_shown(self):
        battle = Battle()
        battle.add_unit(BattleUnit(1, "Шелли", "player", 1, 100, 20))
        battle.apply_damage(1, 100)

        board = format_battle_board(battle)

        self.assertNotIn("P1", board)
        self.assertIn("На поле никого нет", board)

    def test_overlapping_footprints_are_rejected(self):
        battle = Battle()
        battle.add_unit(BattleUnit(1, "Кайдзю", "enemy", 17, 1000, 100, occupied_positions=(17, 18)))
        battle.add_unit(BattleUnit(2, "Робот", "enemy", 19, 100, 20))
        # Simulate corrupted runtime state to ensure the view does not hide it.
        battle.units[2].occupied_positions = (18, 19)

        with self.assertRaises(ValueError):
            format_battle_board(battle)


if __name__ == "__main__":
    unittest.main()
