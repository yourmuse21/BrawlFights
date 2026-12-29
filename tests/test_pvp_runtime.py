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

    async def test_duplicate_search_does_not_erase_first_team_snapshot(self):
        self.runtime = PvpRuntime()
        await self.runtime.enqueue(91, team("Шелли"))
        with self.assertRaises(ValueError):
            await self.runtime.enqueue(91, team("Поко"))
        matched = await self.runtime.enqueue(92, team("Динамайк"))
        self.assertEqual(matched.status, "matched")
        self.assertIsNotNone(self.runtime.get(91))
        self.assertEqual(
            self.runtime.get(91)[1].visible_units(91)[0].fighter_name,
            "Шелли",
        )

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

    async def test_test_bot_match_auto_confirms_bot_placement(self):
        self.runtime = PvpRuntime()
        await self.runtime.enqueue(777, team("Поко"))
        result = await self.runtime.enqueue_bot(
            515, team("Шелли"),
            team("Динамайк") + team("Поко") + team("Мортис"),
        )
        self.assertEqual(result.status, "matched")
        self.assertIn(777, self.runtime.manager.waiting)
        self.assertIsNone(self.runtime.get(777))
        match = result.match
        self.assertIsNotNone(match)
        bot_id = next(uid for uid in match.player_ids if uid < 0)
        self.assertIn(bot_id, self.runtime.bot_players)
        self.assertIn(bot_id, match.ready)
        self.assertNotIn(515, match.ready)
        self.assertEqual(len(self.runtime.get(515)[1].visible_units(bot_id)), 3)

        accepted, started, _ = await self.runtime.confirm_placement(515)
        self.assertTrue(accepted)
        self.assertTrue(started)
        self.assertEqual(match.phase, "battle")
        self.assertIn(match.current_player_id, (515, bot_id))

    async def test_test_bot_waits_then_makes_a_legal_attack(self):
        self.runtime = PvpRuntime()
        result = await self.runtime.enqueue_bot(
            616, team("Шелли", health=150, attack=10),
            team("Динамайк", health=150, attack=25),
        )
        match = result.match
        human_id = 616
        bot_id = next(uid for uid in match.player_ids if uid < 0)
        await self.runtime.confirm_placement(human_id)
        battle = self.runtime.get(human_id)[1]
        battle.turns.current_side = battle.side_for(bot_id)
        await self.runtime.manager.start_turn_timer(match, bot_id)
        human_unit = battle.visible_units(human_id)[0]
        before = human_unit.current_health

        await self.runtime._run_bot_turn(match.match_id)

        self.assertLess(human_unit.current_health, before)
        self.assertEqual(match.current_player_id, human_id)

    async def test_attack_switches_turn_and_updates_server_timer_owner(self):
        self.runtime = PvpRuntime()
        await self.runtime.enqueue(31, team("Шелли", health=120, attack=20))
        match = (await self.runtime.enqueue(32, team("Поко", health=120, attack=20))).match
        await self.runtime.confirm_placement(31)
        await self.runtime.confirm_placement(32)

        actor_id = match.current_player_id
        opponent_id = match.opponent(actor_id)
        _, battle = self.runtime.get(actor_id)
        actor = battle.visible_units(actor_id)[0]
        target = battle.visible_units(opponent_id)[0]
        before = target.current_health

        result, shared_battle, status = await self.runtime.act(
            actor_id, actor.unit_id, target.unit_id
        )
        self.assertIs(shared_battle, battle)
        self.assertGreater(result.damage, 0)
        self.assertLess(target.current_health, before)
        self.assertEqual(match.current_player_id, opponent_id)
        self.assertEqual(status, "opponent")

    async def test_player_can_end_phase_when_remaining_fighters_cannot_act(self):
        self.runtime = PvpRuntime()
        two = team("Шелли") + team("Поко")
        await self.runtime.enqueue(41, two)
        match = (await self.runtime.enqueue(42, two)).match
        await self.runtime.confirm_placement(41)
        await self.runtime.confirm_placement(42)
        acting = match.current_player_id
        opponent = match.opponent(acting)
        result, battle, status = await self.runtime.end_turn(acting)
        self.assertEqual(match.current_player_id, opponent)
        self.assertEqual(status, "opponent")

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
