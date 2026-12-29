"""Изолированная инфраструктура матчмейкинга и таймеров PvP.

Модуль не зависит от Telegram и боевой сессии: это позволяет тестировать
очередь, параллельные матчи и дедлайны отдельно от UI.
"""
from __future__ import annotations

import asyncio
import time
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Awaitable, Callable


PLACEMENT_SECONDS = 300
TURN_SECONDS = 300


@dataclass
class PvpMatch:
    match_id: int
    player_ids: tuple[int, int]
    phase: str = "placement"
    ready: set[int] = field(default_factory=set)
    current_player_id: int | None = None
    deadline: float = 0.0
    winner_id: int | None = None
    loser_id: int | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    timer_task: asyncio.Task | None = field(default=None, repr=False)

    def opponent(self, user_id: int) -> int:
        if user_id not in self.player_ids:
            raise ValueError("Игрок не входит в этот PvP-матч.")
        return self.player_ids[1] if self.player_ids[0] == user_id else self.player_ids[0]


TimeoutHandler = Callable[[PvpMatch, str], Awaitable[None]]


class PvpManager:
    """Потокобезопасная очередь и независимые таймеры для каждого матча."""

    def __init__(self, on_timeout: TimeoutHandler | None = None):
        self.waiting: deque[int] = deque()
        self.matches: dict[int, PvpMatch] = {}
        self.user_to_match: dict[int, int] = {}
        self._queue_lock = asyncio.Lock()
        self._next_match_id = 1
        self._on_timeout = on_timeout

    async def enqueue(self, user_id: int) -> tuple[str, PvpMatch | None]:
        """Возвращает ('queued', None) или ('matched', match)."""
        user_id = int(user_id)
        async with self._queue_lock:
            if user_id in self.user_to_match:
                raise ValueError("Ты уже находишься в PvP-матче.")
            if user_id in self.waiting:
                raise ValueError("Ты уже ищешь соперника.")

            opponent = None
            while self.waiting:
                candidate = self.waiting.popleft()
                if candidate != user_id and candidate not in self.user_to_match:
                    opponent = candidate
                    break
            if opponent is None:
                self.waiting.append(user_id)
                return "queued", None

            match = PvpMatch(self._next_match_id, (opponent, user_id))
            self._next_match_id += 1
            self.matches[match.match_id] = match
            self.user_to_match[opponent] = match.match_id
            self.user_to_match[user_id] = match.match_id
            self._arm_timer(match, PLACEMENT_SECONDS, "placement")
            return "matched", match

    async def create_private_match(self, user_id: int, opponent_id: int) -> PvpMatch:
        """Create a dedicated match without consuming the public matchmaking queue."""
        user_id, opponent_id = int(user_id), int(opponent_id)
        if user_id == opponent_id:
            raise ValueError("Для матча нужны два разных участника.")
        async with self._queue_lock:
            if user_id in self.user_to_match or opponent_id in self.user_to_match:
                raise ValueError("Один из участников уже находится в матче.")
            if user_id in self.waiting or opponent_id in self.waiting:
                raise ValueError("Сначала выйдите из обычной очереди поиска.")
            match = PvpMatch(self._next_match_id, (user_id, opponent_id))
            self._next_match_id += 1
            self.matches[match.match_id] = match
            self.user_to_match[user_id] = match.match_id
            self.user_to_match[opponent_id] = match.match_id
            self._arm_timer(match, PLACEMENT_SECONDS, "placement")
            return match

    async def cancel_search(self, user_id: int) -> bool:
        async with self._queue_lock:
            try:
                self.waiting.remove(int(user_id))
                return True
            except ValueError:
                return False

    def get_match(self, user_id: int) -> PvpMatch | None:
        match_id = self.user_to_match.get(int(user_id))
        return self.matches.get(match_id) if match_id is not None else None

    async def confirm_placement(self, user_id: int) -> tuple[bool, bool]:
        """Возвращает (принято, матч_стартовал)."""
        match = self.get_match(user_id)
        if match is None:
            raise ValueError("PvP-матч не найден.")
        async with match.lock:
            if match.phase != "placement":
                return False, match.phase == "battle"
            if user_id not in match.player_ids:
                raise ValueError("Игрок не входит в этот PvP-матч.")
            match.ready.add(int(user_id))
            if len(match.ready) == 2:
                match.phase = "battle"
                match.current_player_id = random.choice(match.player_ids)
                self._arm_timer(match, TURN_SECONDS, "turn")
                return True, True
            return True, False

    async def start_turn_timer(self, match: PvpMatch, user_id: int) -> None:
        async with match.lock:
            if match.phase != "battle" or user_id not in match.player_ids:
                raise ValueError("Нельзя запустить таймер этого хода.")
            match.current_player_id = int(user_id)
            self._arm_timer(match, TURN_SECONDS, "turn")

    async def run_turn_action(self, match: PvpMatch, user_id: int, operation):
        """Run one synchronous battle action atomically against the turn timer.

        operation returns (result, next_player_id, finished, winner_id, loser_id).
        """
        finished = False
        async with match.lock:
            if match.phase != "battle" or match.current_player_id != int(user_id):
                raise ValueError("Сейчас не твой ход или матч уже завершён.")
            result, next_player_id, finished, winner_id, loser_id = operation()
            if finished:
                match.phase = "finished"
                match.winner_id = winner_id
                match.loser_id = loser_id
                if match.timer_task and match.timer_task is not asyncio.current_task():
                    match.timer_task.cancel()
            elif next_player_id is not None and int(next_player_id) != int(user_id):
                if int(next_player_id) not in match.player_ids:
                    raise ValueError("Некорректный следующий игрок.")
                match.current_player_id = int(next_player_id)
                self._arm_timer(match, TURN_SECONDS, "turn")
        if finished:
            await self._remove_finished_match(match)
        return result, bool(finished)

    async def finish_match(self, match: PvpMatch, winner_id: int | None, loser_id: int | None) -> None:
        """Атомарно завершает матч и освобождает обоих участников."""
        async with match.lock:
            if match.phase == "finished":
                return
            match.phase = "finished"
            match.winner_id = winner_id
            match.loser_id = loser_id
            if match.timer_task and match.timer_task is not asyncio.current_task():
                match.timer_task.cancel()
        await self._remove_finished_match(match)

    async def _remove_finished_match(self, match: PvpMatch) -> None:
        # Не держим match.lock во время захвата _queue_lock: обработчики
        # таймера и поиска используют эти блокировки независимо, без
        # вложенного обратного порядка.
        async with self._queue_lock:
            if self.matches.get(match.match_id) is not match:
                return
            for uid in match.player_ids:
                if self.user_to_match.get(uid) == match.match_id:
                    self.user_to_match.pop(uid, None)
            self.matches.pop(match.match_id, None)

    def _arm_timer(self, match: PvpMatch, seconds: int, kind: str) -> None:
        if match.timer_task:
            match.timer_task.cancel()
        match.deadline = time.monotonic() + seconds
        match.timer_task = asyncio.create_task(self._timer(match, seconds, kind))

    async def forfeit(self, user_id: int) -> PvpMatch:
        """Завершает найденный матч поражением отказавшегося игрока."""
        match = self.get_match(user_id)
        if match is None:
            raise ValueError("Активный PvP-матч не найден.")
        opponent = match.opponent(int(user_id))
        await self.finish_match(match, opponent, int(user_id))
        return match

    async def _timer(self, match: PvpMatch, seconds: int, kind: str) -> None:
        try:
            await asyncio.sleep(seconds)
            timed_out = False
            async with match.lock:
                if match.phase == "finished":
                    return
                if kind == "placement" and match.phase == "placement":
                    # Неполная расстановка — техническая отмена без поражения.
                    match.phase = "finished"
                    match.winner_id = None
                    match.loser_id = None
                    timed_out = True
                elif kind == "turn" and match.phase == "battle":
                    loser = match.current_player_id
                    if loser not in match.player_ids:
                        return
                    match.phase = "finished"
                    match.loser_id = loser
                    match.winner_id = match.opponent(loser)
                    timed_out = True
                else:
                    return

            if timed_out:
                # Callback может обновлять Telegram и обращаться к менеджеру.
                # Вызываем его вне match.lock, иначе возможен deadlock.
                try:
                    if self._on_timeout is not None:
                        await self._on_timeout(match, kind)
                finally:
                    await self._remove_finished_match(match)
        except asyncio.CancelledError:
            return

    async def shutdown(self) -> None:
        tasks = [m.timer_task for m in self.matches.values() if m.timer_task]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
