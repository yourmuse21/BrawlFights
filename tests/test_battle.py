
import unittest

from game.battle import Battle, BattleUnit, Effect


class BattleTests(unittest.TestCase):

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


    def test_shelly_deals_50_percent_more_damage_on_same_row(self):
        shelly = BattleUnit(10, "Шелли", "player", 21, 300, 100)
        enemy = BattleUnit(11, "Робот", "enemy", 23, 300, 10)
        battle = Battle()
        battle.add_unit(shelly)
        battle.add_unit(enemy)

        dealt = battle.apply_attack_damage(shelly.unit_id, enemy.unit_id, 100)

        self.assertEqual(dealt, 150)
        self.assertEqual(enemy.current_health, 150)

    def test_shelly_deals_50_percent_more_damage_on_same_column(self):
        shelly = BattleUnit(10, "Шелли", "player", 21, 300, 100)
        enemy = BattleUnit(11, "Робот", "enemy", 6, 300, 10)
        battle = Battle()
        battle.add_unit(shelly)
        battle.add_unit(enemy)

        dealt = battle.apply_attack_damage(shelly.unit_id, enemy.unit_id, 100)

        self.assertEqual(dealt, 150)

    def test_shelly_passive_does_not_apply_off_line(self):
        shelly = BattleUnit(10, "Шелли", "player", 21, 300, 100)
        enemy = BattleUnit(11, "Робот", "enemy", 17, 300, 10)
        battle = Battle()
        battle.add_unit(shelly)
        battle.add_unit(enemy)

        dealt = battle.apply_attack_damage(shelly.unit_id, enemy.unit_id, 100)

        self.assertEqual(dealt, 100)

    def test_other_fighters_do_not_get_shelly_passive(self):
        fighter = BattleUnit(10, "Поко", "player", 21, 300, 100)
        enemy = BattleUnit(11, "Робот", "enemy", 23, 300, 10)
        battle = Battle()
        battle.add_unit(fighter)
        battle.add_unit(enemy)

        dealt = battle.apply_attack_damage(fighter.unit_id, enemy.unit_id, 100)

        self.assertEqual(dealt, 100)

    def test_player_can_move_to_enemy_side(self):
        result = self.battle.move_unit(self.player.unit_id, 25)

        self.assertTrue(result)
        self.assertEqual(self.player.position, 25)

    def test_enemy_can_move_to_player_side(self):
        result = self.battle.move_unit(self.enemy.unit_id, 2)

        self.assertTrue(result)
        self.assertEqual(self.enemy.position, 2)

    def test_cannot_move_to_occupied_cell(self):
        result = self.battle.move_unit(self.player.unit_id, 16)

        self.assertFalse(result)
        self.assertEqual(self.player.position, 1)

    def test_dead_unit_cannot_move(self):
        another_player = BattleUnit(
            unit_id=3,
            fighter_name="?????? ?????",
            side="player",
            position=2,
            max_health=300,
            attack=50,
        )
        self.battle.add_unit(another_player)

        self.battle.apply_damage(self.player.unit_id, 500)

        result = self.battle.move_unit(self.player.unit_id, 3)

        self.assertFalse(result)
        self.assertEqual(self.player.position, 1)

    def test_invalid_position_rejected(self):
        with self.assertRaises(ValueError):
            self.battle.move_unit(self.player.unit_id, 26)

    def test_moving_to_same_position_succeeds(self):
        result = self.battle.move_unit(self.player.unit_id, 1)

        self.assertTrue(result)
        self.assertEqual(self.player.position, 1)

    def test_cannot_move_after_battle_finished(self):
        self.battle.apply_damage(self.player.unit_id, 500)

        with self.assertRaises(RuntimeError):
            self.battle.move_unit(self.enemy.unit_id, 2)

    def test_effect_rejects_invalid_duration_and_power(self):
        with self.assertRaises(ValueError):
            Effect(name="poison", duration=0, power=5)
        with self.assertRaises(ValueError):
            Effect(name="poison", duration=2, power=-1)
        with self.assertRaises(ValueError):
            Effect(name="", duration=2, power=1)

    def test_battle_unit_rejects_negative_attack(self):
        with self.assertRaises(ValueError):
            BattleUnit(
                unit_id=99, fighter_name="Некорректный боец", side="player",
                position=3, max_health=100, attack=-1,
            )

    def test_board_size(self):
        board = self.battle.get_board()

        self.assertEqual(len(board), 5)
        self.assertTrue(all(len(row) == 5 for row in board))

    def test_dead_unit_cannot_be_healed(self):
        self.battle.apply_damage(self.player.unit_id, 500)

        result = self.battle.heal(self.player.unit_id, 100)

        self.assertFalse(result)

    def test_duplicate_position_rejected(self):
        another = BattleUnit(
            unit_id=3,
            fighter_name="Другой враг",
            side="enemy",
            position=16,
            max_health=300,
            attack=50,
        )

        with self.assertRaises(ValueError):
            self.battle.add_unit(another)

    def test_healing_limit(self):
        self.battle.apply_damage(self.player.unit_id, 200)

        self.battle.heal(self.player.unit_id, 500)

        self.assertEqual(self.player.current_health, 500)

    def test_normal_super_charge(self):
        self.battle.charge_super(self.player.unit_id)

        self.assertEqual(self.player.super_charge, 9)

    def test_poison_refreshes(self):
        self.battle.apply_poison(self.enemy.unit_id, 2, 10)
        self.battle.apply_poison(self.enemy.unit_id, 4, 20)

        poison = self.enemy.effects["poison"]

        self.assertEqual(poison.duration, 4)
        self.assertEqual(poison.power, 20)

    def test_stun_skips_turn(self):
        self.battle.apply_stun(self.enemy.unit_id, 1)

        result = self.battle.consume_stun(self.enemy.unit_id)

        self.assertTrue(result)
        self.assertNotIn("stun", self.enemy.effects)

    def test_stun_stops_super_charge(self):
        self.battle.apply_stun(self.player.unit_id, 1)

        self.battle.charge_super(self.player.unit_id)

        self.assertEqual(self.player.super_charge, 0)

    def test_default_super_charge_is_nine_percent(self):
        tutorial_battle = Battle(tutorial=True)

        player = BattleUnit(
            unit_id=1,
            fighter_name="Шелли",
            side="player",
            position=1,
            max_health=500,
            attack=100,
        )

        tutorial_battle.add_unit(player)
        tutorial_battle.charge_super(player.unit_id)

        self.assertEqual(player.super_charge, 9)

    def test_victory_detection(self):
        self.battle.apply_damage(self.enemy.unit_id, 300)

        self.assertTrue(self.battle.is_finished)
        self.assertEqual(self.battle.winner, "player")


if __name__ == "__main__":
    unittest.main()


def test_weapon_damage_bonus_is_added_to_direct_damage_only():
    battle = Battle()
    attacker = BattleUnit(1, "Боец", "player", 1, 100, 20, damage_bonus=7)
    target = BattleUnit(2, "Враг", "enemy", 16, 100, 10)
    battle.add_unit(attacker)
    battle.add_unit(target)

    dealt = battle.apply_attack_damage(attacker.unit_id, target.unit_id, 30)

    assert dealt == 37
    assert target.current_health == 63


def test_weapon_damage_bonus_does_not_apply_to_effect_damage():
    battle = Battle()
    attacker = BattleUnit(1, "Боец", "player", 1, 100, 20, damage_bonus=7)
    target = BattleUnit(2, "Враг", "enemy", 16, 100, 10)
    battle.add_unit(attacker)
    battle.add_unit(target)

    dealt = battle.apply_damage(target.unit_id, 30)

    assert dealt == 30
    assert target.current_health == 70


def test_trashcan_robot_death_passive_damages_all_living_player_fighters():
    battle = Battle()
    allies = [
        BattleUnit(1, "Шелли", "player", 16, 100, 20),
        BattleUnit(2, "Поко", "player", 17, 120, 20),
        BattleUnit(3, "Пайпер", "player", 18, 90, 20),
    ]
    robot = BattleUnit(10, "Робот в мусорке", "enemy", 1, 190, 18)
    for unit in [*allies, robot]:
        battle.add_unit(unit)

    battle.apply_damage(robot.unit_id, 190)

    assert not robot.is_alive
    assert [ally.current_health for ally in allies] == [75, 95, 65]


def test_trashcan_robot_death_passive_respects_player_shields():
    battle = Battle()
    ally = BattleUnit(1, "Шелли", "player", 16, 100, 20)
    ally.effects["percent_shield"] = Effect("percent_shield", 2, 40)
    robot = BattleUnit(2, "Робот в мусорке", "enemy", 1, 190, 18)
    battle.add_unit(ally)
    battle.add_unit(robot)

    battle.apply_damage(robot.unit_id, 190)

    assert ally.current_health == 85


def test_other_robot_death_does_not_trigger_trashcan_explosion():
    battle = Battle()
    ally = BattleUnit(1, "Шелли", "player", 16, 100, 20)
    robot = BattleUnit(2, "Робот-стрелок", "enemy", 1, 80, 18)
    battle.add_unit(ally)
    battle.add_unit(robot)

    battle.apply_damage(robot.unit_id, 80)

    assert ally.current_health == 100
