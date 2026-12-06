
import unittest

from game.battle import Battle, BattleUnit
from game.targeting import get_available_targets, select_target, resolve_attack_targets


class TargetingTests(unittest.TestCase):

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

        self.battle.add_unit(self.player)

    def add_enemy(self, unit_id, position):
        enemy = BattleUnit(
            unit_id=unit_id,
            fighter_name=f"Враг {unit_id}",
            side="enemy",
            position=position,
            max_health=300,
            attack=50,
        )
        self.battle.add_unit(enemy)
        return enemy

    def test_normal_target_list_contains_only_front_enemy(self):
        # Игрок находится сверху: нижний враг в колонке является передним.
        front = self.add_enemy(2, 21)
        self.add_enemy(3, 16)

        targets = get_available_targets(self.battle, self.player)

        self.assertEqual(
            [unit.unit_id for unit in targets],
            [front.unit_id],
        )

    def test_normal_attack_hits_frontline_instead_of_selected_target(self):
        # Игрок находится снизу: враг в нижнем ряду ближе к игроку.
        front = self.add_enemy(2, 21)
        behind = self.add_enemy(3, 16)

        targets = resolve_attack_targets(
            self.battle,
            self.player,
            behind,
            attack_type="normal",
        )

        self.assertEqual([unit.unit_id for unit in targets], [front.unit_id])

    def test_piercing_attack_hits_selected_target_behind_frontline(self):
        self.add_enemy(2, 21)
        behind = self.add_enemy(3, 16)

        targets = resolve_attack_targets(
            self.battle,
            self.player,
            behind,
            attack_type="piercing",
        )

        self.assertEqual([unit.unit_id for unit in targets], [behind.unit_id])

    def test_column_attack_hits_all_enemies_in_vertical_column(self):
        first = self.add_enemy(2, 21)
        second = self.add_enemy(3, 16)
        third = self.add_enemy(4, 17)

        targets = resolve_attack_targets(
            self.battle,
            self.player,
            second,
            attack_type="column",
        )

        self.assertEqual(
            {unit.unit_id for unit in targets},
            {first.unit_id, second.unit_id},
        )
        self.assertNotIn(third, targets)

    def test_different_columns_are_not_blocked(self):
        first = self.add_enemy(2, 16)
        second = self.add_enemy(3, 17)

        targets = get_available_targets(self.battle, self.player)

        self.assertEqual(
            {unit.unit_id for unit in targets},
            {first.unit_id, second.unit_id},
        )

    def test_piercing_can_target_behind_frontline(self):
        front = self.add_enemy(2, 16)
        behind = self.add_enemy(3, 21)

        targets = get_available_targets(
            self.battle,
            self.player,
            attack_type="piercing",
        )

        self.assertEqual(
            {unit.unit_id for unit in targets},
            {front.unit_id, behind.unit_id},
        )

    def test_thrower_can_target_behind_frontline(self):
        front = self.add_enemy(2, 16)
        behind = self.add_enemy(3, 21)

        targets = get_available_targets(
            self.battle,
            self.player,
            attack_type="thrower",
        )

        self.assertEqual(
            {unit.unit_id for unit in targets},
            {front.unit_id, behind.unit_id},
        )

    def test_all_attack_returns_every_enemy(self):
        enemies = [
            self.add_enemy(2, 16),
            self.add_enemy(3, 21),
            self.add_enemy(4, 17),
        ]

        targets = get_available_targets(
            self.battle,
            self.player,
            attack_type="all",
        )

        self.assertEqual(
            {unit.unit_id for unit in targets},
            {unit.unit_id for unit in enemies},
        )

    def test_target_order_is_left_to_right_then_top_to_bottom(self):
        self.add_enemy(2, 18)
        self.add_enemy(3, 16)
        self.add_enemy(4, 17)

        targets = get_available_targets(
            self.battle,
            self.player,
            attack_type="all",
        )

        self.assertEqual(
            [unit.position for unit in targets],
            [16, 17, 18],
        )

    def test_select_target_returns_first_available(self):
        self.add_enemy(2, 18)
        expected = self.add_enemy(3, 16)
        self.add_enemy(4, 17)

        target = select_target(self.battle, self.player)

        self.assertEqual(target.unit_id, expected.unit_id)

    def test_dead_enemy_does_not_block(self):
        front = self.add_enemy(2, 21)
        behind = self.add_enemy(3, 16)

        self.battle.apply_damage(front.unit_id, 300)

        targets = get_available_targets(self.battle, self.player)

        self.assertEqual([unit.unit_id for unit in targets], [behind.unit_id])

    def test_no_enemies_returns_empty_list(self):
        targets = get_available_targets(self.battle, self.player)

        self.assertEqual(targets, [])
        self.assertIsNone(select_target(self.battle, self.player))

    def test_dead_attacker_cannot_attack(self):
        self.add_enemy(2, 16)
        self.battle.apply_damage(self.player.unit_id, 500)

        targets = get_available_targets(self.battle, self.player)

        self.assertEqual(targets, [])

    def test_unknown_attack_type_raises_error(self):
        with self.assertRaises(ValueError):
            get_available_targets(
                self.battle,
                self.player,
                attack_type="unknown",
            )


if __name__ == "__main__":
    unittest.main()


def test_mass_damage_order_is_bottom_up_for_enemies_attacked_by_player():
    battle = Battle()
    player = BattleUnit(1, "Шелли", "player", 21, 500, 100)
    battle.add_unit(player)
    enemies = [
        BattleUnit(2, "Верхний", "enemy", 1, 300, 10),
        BattleUnit(3, "Нижний", "enemy", 16, 300, 10),
        BattleUnit(4, "Средний", "enemy", 6, 300, 10),
    ]
    for unit in enemies:
        battle.add_unit(unit)
    assert [u.unit_id for u in resolve_attack_targets(battle, player, None, "all")] == [3, 4, 2]


def test_mass_damage_order_is_top_down_for_player_team_attacked_by_enemy():
    battle = Battle()
    enemy = BattleUnit(1, "Робот", "enemy", 1, 300, 10)
    battle.add_unit(enemy)
    players = [
        BattleUnit(2, "Нижний", "player", 21, 300, 10),
        BattleUnit(3, "Верхний", "player", 16, 300, 10),
        BattleUnit(4, "Средний", "player", 11, 300, 10),
    ]
    for unit in players:
        battle.add_unit(unit)
    assert [u.unit_id for u in resolve_attack_targets(battle, enemy, None, "all")] == [4, 3, 2]



def test_player_attacks_use_bottom_up_frontline_and_robot_attacks_top_down():
    battle = Battle()
    player = BattleUnit(1, "Шелли", "player", 21, 500, 10)
    near_player = BattleUnit(2, "Ближний враг", "enemy", 6, 300, 10)
    far_enemy = BattleUnit(3, "Дальний враг", "enemy", 1, 300, 10)
    for unit in (player, near_player, far_enemy):
        battle.add_unit(unit)
    assert [u.unit_id for u in resolve_attack_targets(battle, player, far_enemy, "normal")] == [2]

    robot_battle = Battle()
    upper = BattleUnit(4, "Верхний боец", "player", 1, 300, 10)
    lower = BattleUnit(5, "Нижний боец", "player", 21, 300, 10)
    robot = BattleUnit(6, "Робот", "enemy", 6, 300, 10)
    for unit in (upper, lower, robot):
        robot_battle.add_unit(unit)
    assert [u.unit_id for u in resolve_attack_targets(robot_battle, robot, lower, "normal")] == [4]
