import unittest

from game.pvp_battle import PvpBattle


def fighter(name):
    return {
        "name": name,
        "base_health": 300,
        "base_attack": 30,
        "weapon_damage_bonus": 0,
        "equipment_effects": [],
        "active_skin_name": "default",
    }


class PvpBattleRuntimeTests(unittest.TestCase):
    def make_battle(self):
        return PvpBattle.create(
            7, (101, 202),
            {101: [fighter("Шелли"), fighter("Поко")],
             202: [fighter("Шелли"), fighter("Поко")]},
        )

    def test_each_player_can_only_see_and_control_own_units(self):
        match = self.make_battle()
        self.assertEqual({u.unit_id for u in match.visible_units(101)}, {1, 2})
        self.assertEqual({u.unit_id for u in match.visible_units(202)}, {101, 102})
        with self.assertRaises(ValueError):
            match.place(101, 101, 16)
        with self.assertRaises(ValueError):
            match.act(101, 101, 1)

    def test_placement_is_private_and_requires_both_confirmations(self):
        match = self.make_battle()
        match.place(101, 1, 17)
        match.place(202, 101, 6)
        self.assertFalse(match.confirm_placement(101))
        self.assertEqual(match.turns.current_side, "player")
        self.assertTrue(match.confirm_placement(202))
        match.start_battle(202)
        self.assertEqual(match.turns.current_side, "enemy")

    def test_fighter_specific_basic_attack_types_are_preserved(self):
        match = self.make_battle()
        poco = next(u for u in match.visible_units(101) if u.fighter_name == "Поко")
        self.assertEqual(match.attack_type_for(poco), "column")
        white = PvpBattle.create(8, (303, 404), {
            303: [fighter("Вайт")], 404: [fighter("Шелли")]
        })
        self.assertEqual(white.attack_type_for(white.visible_units(303)[0]), "all")
        dynamike = PvpBattle.create(9, (505, 606), {
            505: [fighter("Динамайк")], 606: [fighter("Шелли")]
        })
        self.assertEqual(dynamike.attack_type_for(dynamike.visible_units(505)[0]), "direct")

    def test_super_meters_are_independent_between_pvp_teams(self):
        match = self.make_battle()
        match.battle.charge_super(1, 60)
        self.assertEqual(match.battle.get_team_super_charge("player"), 60)
        self.assertEqual(match.battle.get_team_super_charge("enemy"), 0)
        match.battle.charge_super(101, 35)
        self.assertEqual(match.battle.get_team_super_charge("player"), 60)
        self.assertEqual(match.battle.get_team_super_charge("enemy"), 35)
        match.battle.reset_team_super_charge(10, side="enemy")
        self.assertEqual(match.battle.get_team_super_charge("enemy"), 10)
        self.assertEqual(match.battle.get_team_super_charge("player"), 60)


if __name__ == "__main__":
    unittest.main()
