import unittest

from game.pvp_runtime import PvpRuntime


def team(name, health=100, attack=20):
    return [{
        "name": name,
        "base_health": health,
        "base_attack": attack,
        "weapon_damage_bonus": 0,
        "equipment_effects": [],
        "active_skin_name": "default",
    }]


class PvpRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        if getattr(self, "runtime", None) is not None:
            await self.runtime.shutdown()

    async def test_match_starts_after_both_private_placements_confirm(self):
        self.runtime = PvpRuntime()
        first = await self.runtime.enqueue(101, team("Шелли"))
        self.assertEqual(first.status, "queued")
        second = await self.runtime.enqueue(202, team("Поко"))
        self.assertEqual(second.status, "matched")
        match = second.match
        self.assertIsNotNone(match)

        battle_one = self.runtime.get(101)[1]
        battle_two = self.runtime.get(202)[1]
        self.assertIs(battle_one, battle_two)
        self.assertEqual(len(battle_one.visible_units(101)), 1)
        self.assertEqual(len(battle_one.visible_units(202)), 1)

        own_id = battle_one.visible_units(101)[0].unit_id
        with self.assertRaises(ValueError):
            await self.runtime.place(101, own_id, 1)
        await self.runtime.place(101, own_id, 20)

        accepted, started, _ = await self.runtime.confirm_placement(101)
        self.assertTrue(accepted)
        self.assertFalse(started)
        accepted, started, _ = await self.runtime.confirm_placement(202)
        self.assertTrue(accepted)
        self.assertTrue(started)
        self.assertEqual(match.phase, "battle")
        self.assertIn(match.current_player_id, (101, 202))

    async def test_simultaneous_matches_are_isolated(self):
        self.runtime = PvpRuntime()
        await self.runtime.enqueue(1, team("Шелли"))
        m1 = (await self.runtime.enqueue(2, team("Поко"))).match
        await self.runtime.enqueue(3, team("Динамайк"))
        m2 = (await self.runtime.enqueue(4, team("Мортис"))).match
        self.assertNotEqual(m1.match_id, m2.match_id)
        self.assertIsNot(self.runtime.get(1)[1], self.runtime.get(3)[1])
        self.assertEqual(self.runtime.get(1)[1].player_ids, (1, 2))
        self.assertEqual(self.runtime.get(3)[1].player_ids, (3, 4))

    async def test_forfeit_cleans_runtime_and_releases_both_players(self):
        self.runtime = PvpRuntime()
        await self.runtime.enqueue(11, team("Шелли"))
        match = (await self.runtime.enqueue(22, team("Поко"))).match
        await self.runtime.forfeit(11)
        self.assertEqual(match.winner_id, 22)
        self.assertEqual(match.loser_id, 11)
        self.assertIsNone(self.runtime.get(11))
        self.assertIsNone(self.runtime.get(22))
        self.assertEqual((await self.runtime.enqueue(11, team("Шелли"))).status, "queued")


if __name__ == "__main__":
    unittest.main()
