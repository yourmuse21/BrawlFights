import asyncio
import unittest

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

    async def test_duplicate_queue_entry_is_rejected(self):
        manager = PvpManager()
        await manager.enqueue(1)
        with self.assertRaises(ValueError):
            await manager.enqueue(1)
        await manager.shutdown()


if __name__ == "__main__":
    unittest.main()
