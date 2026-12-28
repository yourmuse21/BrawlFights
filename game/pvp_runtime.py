"""Application-level PvP coordinator joining matchmaking and shared battles.

This module deliberately has no Telegram dependency. One coordinator instance is
created by the bot process and owns isolated battle state for every match.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from game.pvp import PvpManager, PvpMatch
from game.pvp_battle import PvpBattle


@dataclass
class PvpQueueResult:
    status: str
    match: PvpMatch | None = None


class PvpRuntime:
    def __init__(self):
        self.battles: dict[int, PvpBattle] = {}
        self.teams: dict[int, list[dict]] = {}
        self._match_locks: dict[int, asyncio.Lock] = {}
        self.manager = PvpManager(on_timeout=self._on_timeout)

    async def enqueue(self, user_id: int, fighters: list[dict]) -> PvpQueueResult:
        user_id = int(user_id)
        if not fighters or len(fighters) > 3:
            raise ValueError("Для PvP нужна команда из 1–3 бойцов.")
        # Copy DB rows to ordinary dictionaries before retaining them.
        self.teams[user_id] = [dict(row) for row in fighters]
        try:
            status, match = await self.manager.enqueue(user_id)
        except Exception:
            self.teams.pop(user_id, None)
            raise
        if status == "matched" and match is not None:
            try:
                teams = {uid: self.teams[uid] for uid in match.player_ids}
                self.battles[match.match_id] = PvpBattle.create(
                    match.match_id, match.player_ids, teams
                )
                self._match_locks[match.match_id] = asyncio.Lock()
            except Exception:
                # Never leave either player trapped in a half-created match.
                await self.manager.finish_match(match, None, None)
                for uid in match.player_ids:
                    self.teams.pop(uid, None)
                raise
        return PvpQueueResult(status, match)

    async def cancel_search(self, user_id: int) -> bool:
        removed = await self.manager.cancel_search(int(user_id))
        if removed:
            self.teams.pop(int(user_id), None)
        return removed

    def get(self, user_id: int) -> tuple[PvpMatch, PvpBattle] | None:
        match = self.manager.get_match(int(user_id))
        if match is None:
            return None
        battle = self.battles.get(match.match_id)
        if battle is None:
            return None
        return match, battle

    async def place(self, user_id: int, unit_id: int, position: int) -> None:
        current = self.get(user_id)
        if current is None:
            raise ValueError("PvP-матч не найден.")
        match, battle = current
        async with self._match_locks[match.match_id]:
            if match.phase != "placement":
                raise ValueError("Расстановка уже завершена.")
            battle.place(user_id, unit_id, position)

    async def confirm_placement(self, user_id: int) -> tuple[bool, bool, PvpMatch]:
        current = self.get(user_id)
        if current is None:
            raise ValueError("PvP-матч не найден.")
        match, battle = current
        async with self._match_locks[match.match_id]:
            accepted = battle.confirm_placement(user_id)
            if not accepted:
                return False, False, match
            accepted, started = await self.manager.confirm_placement(user_id)
            if started:
                battle.start_battle(int(match.current_player_id))
            return accepted, started, match

    async def act(self, user_id: int, unit_id: int, target_id: int | None):
        return await self._execute(user_id, lambda battle: battle.act(user_id, unit_id, target_id))

    async def defend(self, user_id: int, unit_id: int, target_id: int | None):
        return await self._execute(user_id, lambda battle: battle.use_defensive(user_id, unit_id, target_id))

    async def super(self, user_id: int, unit_id: int, target_id: int | None):
        return await self._execute(user_id, lambda battle: battle.use_super(user_id, unit_id, target_id))

    async def _execute(self, user_id: int, operation):
        current = self.get(user_id)
        if current is None:
            raise ValueError("PvP-матч не найден.")
        match, battle = current
        async with self._match_locks[match.match_id]:
            if match.phase != "battle":
                raise ValueError("Сейчас нельзя совершать боевые действия.")
            if match.current_player_id != int(user_id):
                raise ValueError("Сейчас ход соперника.")
            result = operation(battle)
            if battle.finished:
                await self.manager.finish_match(match, battle.winner_id, user_id if battle.winner_id != user_id else match.opponent(user_id))
                self._cleanup(match)
                return result, battle, "finished"
            side = battle.turns.current_side
            next_player = battle.player_ids[0] if side == "player" else battle.player_ids[1]
            if next_player != int(user_id):
                await self.manager.start_turn_timer(match, next_player)
                return result, battle, "opponent"
            # Same player may still have unused fighters this phase.
            return result, battle, "same"

    async def forfeit(self, user_id: int) -> PvpMatch:
        current = self.get(user_id)
        if current is None:
            raise ValueError("Активный PvP-матч не найден.")
        match, _ = current
        await self.manager.forfeit(int(user_id))
        self._cleanup(match)
        return match

    async def _on_timeout(self, match: PvpMatch, kind: str) -> None:
        self._cleanup(match)

    def _cleanup(self, match: PvpMatch) -> None:
        self.battles.pop(match.match_id, None)
        self._match_locks.pop(match.match_id, None)
        for uid in match.player_ids:
            self.teams.pop(uid, None)

    async def shutdown(self) -> None:
        await self.manager.shutdown()
        self.battles.clear()
        self._match_locks.clear()
        self.teams.clear()


pvp_runtime = PvpRuntime()
