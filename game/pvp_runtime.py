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
        self._queue_lock = asyncio.Lock()
        self.messages: dict[int, tuple[int, int]] = {}
        self.bot: Any = None
        self.manager = PvpManager(on_timeout=self._on_timeout)

    async def enqueue(self, user_id: int, fighters: list[dict]) -> PvpQueueResult:
        user_id = int(user_id)
        if not fighters or len(fighters) > 3:
            raise ValueError("Для PvP нужна команда из 1–3 бойцов.")
        async with self._queue_lock:
            # Protect the team snapshot and queue operation as one transaction;
            # concurrent taps from the same user must not erase a queued team.
            if user_id in self.teams or self.manager.get_match(user_id) is not None or user_id in self.manager.waiting:
                raise ValueError("Ты уже ищешь соперника или находишься в PvP-матче.")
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
                    await self.manager.finish_match(match, None, None)
                    for uid in match.player_ids:
                        self.teams.pop(uid, None)
                    raise
            return PvpQueueResult(status, match)

    def attach_message(self, user_id: int, chat_id: int, message_id: int, bot: Any) -> None:
        self.bot = bot
        self.messages[int(user_id)] = (int(chat_id), int(message_id))

    async def notify(self, match: PvpMatch, text: str) -> None:
        if self.bot is None:
            return
        for uid in match.player_ids:
            target = self.messages.get(uid)
            if target is None:
                continue
            try:
                await self.bot.send_message(target[0], text)
            except Exception:
                # A closed chat must not interrupt the opponent's match result.
                pass

    async def cancel_search(self, user_id: int) -> bool:
        user_id = int(user_id)
        async with self._queue_lock:
            removed = await self.manager.cancel_search(user_id)
            if removed:
                self.teams.pop(user_id, None)
                self.messages.pop(user_id, None)
            return removed

    def is_busy(self, user_id: int) -> bool:
        user_id = int(user_id)
        return user_id in self.teams or user_id in self.manager.waiting or self.manager.get_match(user_id) is not None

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
            # Both layers track readiness: the battle validates its own
            # placement state, while the manager owns the shared phase/timer.
            # The battle method returns True only for the second confirmation,
            # so do not use that value as the per-player acceptance result.
            battle.confirm_placement(user_id)
            accepted, started = await self.manager.confirm_placement(user_id)
            if not accepted:
                raise ValueError("Расстановка уже завершена или время вышло.")
            if started:
                battle.start_battle(int(match.current_player_id))
            return accepted, started, match

    async def act(self, user_id: int, unit_id: int, target_id: int | None,
                  secondary_target_id: int | None = None,
                  followup_super_target_id: int | None = None):
        return await self._execute(
            user_id,
            lambda battle: battle.act(
                user_id, unit_id, target_id,
                secondary_target_id=secondary_target_id,
                followup_super_target_id=followup_super_target_id,
            ),
        )

    async def defend(self, user_id: int, unit_id: int, target_id: int | None):
        return await self._execute(user_id, lambda battle: battle.use_defensive(user_id, unit_id, target_id))

    async def end_turn(self, user_id: int):
        return await self._execute(user_id, lambda battle: battle.end_turn(user_id))

    async def super(self, user_id: int, unit_id: int, target_id: int | None):
        return await self._execute(user_id, lambda battle: battle.use_super(user_id, unit_id, target_id))

    async def _execute(self, user_id: int, operation):
        current = self.get(user_id)
        if current is None:
            raise ValueError("PvP-матч не найден.")
        match, battle = current

        def apply():
            result = operation(battle)
            if battle.finished:
                loser_id = None if battle.winner_id is None else (
                    match.opponent(int(user_id))
                    if battle.winner_id == int(user_id)
                    else int(user_id)
                )
                return result, None, True, battle.winner_id, loser_id
            side = battle.turns.current_side
            next_player = battle.player_ids[0] if side == "player" else battle.player_ids[1]
            return result, next_player, False, None, None

        result, finished = await self.manager.run_turn_action(match, int(user_id), apply)
        if finished:
            await self.notify(match, self._result_text(match))
            self._cleanup(match)
            return result, battle, "finished"

        next_player = match.current_player_id
        status = "opponent" if next_player != int(user_id) else "same"
        return result, battle, status

    async def forfeit(self, user_id: int) -> PvpMatch:
        current = self.get(user_id)
        if current is None:
            raise ValueError("Активный PvP-матч не найден.")
        match, _ = current
        await self.manager.forfeit(int(user_id))
        await self.notify(match, self._result_text(match))
        self._cleanup(match)
        return match

    def _result_text(self, match: PvpMatch) -> str:
        if match.winner_id is None and match.loser_id is None:
            if len(match.ready) < 2:
                return "⏱ PvP отменён: время расстановки истекло. Победителя нет."
            return "🤝 PvP завершён вничью: обе команды выбыли одновременно."
        if match.winner_id is None:
            return "⏱ PvP завершён без победителя."
        return f"🏆 PvP завершён! Победитель: игрок {match.winner_id}."

    async def _on_timeout(self, match: PvpMatch, kind: str) -> None:
        await self.notify(match, self._result_text(match))
        self._cleanup(match)

    def _cleanup(self, match: PvpMatch) -> None:
        self.battles.pop(match.match_id, None)
        self._match_locks.pop(match.match_id, None)
        for uid in match.player_ids:
            self.messages.pop(uid, None)
        for uid in match.player_ids:
            self.teams.pop(uid, None)

    async def shutdown(self) -> None:
        await self.manager.shutdown()
        self.battles.clear()
        self._match_locks.clear()
        self.teams.clear()
        self.messages.clear()


pvp_runtime = PvpRuntime()
