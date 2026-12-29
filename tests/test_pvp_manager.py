import asyncio
import unittest

import game.pvp as pvp_module
from game.pvp import PvpManager


class PvpManagerTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_players_are_paired_once(self):
        manager = PvpManager()
        self.assertEqual(await manager.enqueue(10), ("queued", None))
        status, match = await manager.enqueue(20)
        self.assertEqual(status, "matched")
        self.assertEqual(match.player_ids, (10, 20))
        self.assertIs(manager.get_match(10), match)
        self.assertIs(manager.get_match(20), match)
        await manager.shutdown()

    async def test_search_can_be_cancelled_without_match(self):
        manager = PvpManager()
        await manager.enqueue(10)
        self.assertTrue(await manager.cancel_search(10))
        self.assertFalse(await manager.cancel_search(10))
        status, match = await manager.enqueue(20)
        self.assertEqual((status, match), ("queued", None))
        await manager.shutdown()

    async def test_matches_are_isolated(self):
        manager = PvpManager()
        await manager.enqueue(1)
        _, first = await manager.enqueue(2)
        await manager.enqueue(3)
        _, second = await manager.enqueue(4)
        self.assertNotEqual(first.match_id, second.match_id)
        self.assertIs(manager.get_match(1), first)
        self.assertIs(manager.get_match(4), second)
        await manager.shutdown()

    async def test_both_confirm_to_start_battle_phase(self):
        manager = PvpManager()
        await manager.enqueue(1)
        _, match = await manager.enqueue(2)
        self.assertEqual(await manager.confirm_placement(1), (True, False))
        self.assertEqual(await manager.confirm_placement(2), (True, True))
        self.assertEqual(match.phase, "battle")
        self.assertIn(match.current_player_id, match.player_ids)
        await manager.shutdown()

    async def test_action_and_turn_timer_advance_atomically(self):
        manager = PvpManager()
        await manager.enqueue(51)
        _, match = await manager.enqueue(52)
        await manager.confirm_placement(51)
        await manager.confirm_placement(52)
        acting = match.current_player_id
        opponent = match.opponent(acting)

        def action():
            return "ok", opponent, False, None, None

        result, finished = await manager.run_turn_action(match, acting, action)
        self.assertEqual(result, "ok")
        self.assertFalse(finished)
        self.assertEqual(match.current_player_id, opponent)
        self.assertEqual(match.phase, "battle")
        await manager.shutdown()

    async def test_duplicate_queue_entry_is_rejected(self):
        manager = PvpManager()
        await manager.enqueue(1)
        with self.assertRaises(ValueError):
            await manager.enqueue(1)
        await manager.shutdown()

    async def test_placement_timeout_cancels_match_without_loser(self):
        old = pvp_module.PLACEMENT_SECONDS
        pvp_module.PLACEMENT_SECONDS = 0.01
        try:
            manager = PvpManager()
            await manager.enqueue(31)
            _, match = await manager.enqueue(32)
            await asyncio.sleep(0.04)
            self.assertEqual(match.phase, "finished")
            self.assertIsNone(match.winner_id)
            self.assertIsNone(match.loser_id)
            self.assertIsNone(manager.get_match(31))
            await manager.shutdown()
        finally:
            pvp_module.PLACEMENT_SECONDS = old

    async def test_turn_timeout_awards_win_to_opponent(self):
        old_place, old_turn = pvp_module.PLACEMENT_SECONDS, pvp_module.TURN_SECONDS
        pvp_module.PLACEMENT_SECONDS = 1
        pvp_module.TURN_SECONDS = 0.01
        try:
            manager = PvpManager()
            await manager.enqueue(41)
            _, match = await manager.enqueue(42)
            await manager.confirm_placement(41)
            await manager.confirm_placement(42)
            loser = match.current_player_id
            winner = match.opponent(loser)
            await asyncio.sleep(0.04)
            self.assertEqual(match.phase, "finished")
            self.assertEqual(match.loser_id, loser)
            self.assertEqual(match.winner_id, winner)
            self.assertIsNone(manager.get_match(41))
            await manager.shutdown()
        finally:
            pvp_module.PLACEMENT_SECONDS, pvp_module.TURN_SECONDS = old_place, old_turn


    async def test_timeout_callback_can_safely_reenter_manager(self):
        old = pvp_module.PLACEMENT_SECONDS
        pvp_module.PLACEMENT_SECONDS = 0.01
        callback_calls = []
        manager = None

        async def on_timeout(match, kind):
            callback_calls.append((match.match_id, kind))
            await manager.finish_match(match, None, None)

        try:
            manager = PvpManager(on_timeout=on_timeout)
            await manager.enqueue(61)
            _, match = await manager.enqueue(62)
            await asyncio.sleep(0.05)
            self.assertEqual(callback_calls, [(match.match_id, "placement")])
            self.assertIsNone(manager.get_match(61))
            self.assertIsNone(manager.get_match(62))
        finally:
            pvp_module.PLACEMENT_SECONDS = old
            if manager is not None:
                await manager.shutdown()

    async def test_forfeit_finishes_match_and_releases_both_players(self):
        manager = PvpManager()
        await manager.enqueue(51)
        _, match = await manager.enqueue(52)
        result = await manager.forfeit(51)
        self.assertIs(result, match)
        self.assertEqual(match.phase, "finished")
        self.assertEqual(match.winner_id, 52)
        self.assertEqual(match.loser_id, 51)
        self.assertIsNone(manager.get_match(51))
        self.assertIsNone(manager.get_match(52))
        await manager.shutdown()


if __name__ == "__main__":
    unittest.main()
