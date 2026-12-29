"""Application-level PvP coordinator joining matchmaking and shared battles.

This module deliberately has no Telegram dependency. One coordinator instance is
created by the bot process and owns isolated battle state for every match.
"""
from __future__ import annotations

import asyncio
import random
import logging
from dataclasses import dataclass
from typing import Any

from game.pvp import PvpManager, PvpMatch
from game.pvp_battle import PvpBattle
from game.targeting import get_available_targets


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
        self.db_pool: Any = None
        self._processed_match_results: set[int] = set()
        self.logger = logging.getLogger(__name__)
        self.bot_players: set[int] = set()
        self.bot_tasks: dict[int, asyncio.Task] = {}
        self._next_bot_id = -1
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

    async def enqueue_bot(self, user_id: int, fighters: list[dict], bot_fighters: list[dict]) -> PvpQueueResult:
        """Starts a private test match against a server-controlled bot."""
        user_id = int(user_id)
        if not fighters or len(fighters) > 3 or not bot_fighters or len(bot_fighters) > 3:
            raise ValueError("Для тестового PvP нужны две команды по 1–3 бойца.")
        async with self._queue_lock:
            if user_id in self.teams or self.manager.get_match(user_id) is not None or user_id in self.manager.waiting:
                raise ValueError("Сначала отмени текущий поиск PvP.")
            bot_id = self._next_bot_id
            self._next_bot_id -= 1
            self.teams[user_id] = [dict(row) for row in fighters]
            self.teams[bot_id] = [dict(row) for row in bot_fighters]
            self.bot_players.add(bot_id)
            try:
                match = await self.manager.create_private_match(user_id, bot_id)
                self.battles[match.match_id] = PvpBattle.create(
                    match.match_id, match.player_ids,
                    {uid: self.teams[uid] for uid in match.player_ids},
                )
                self._match_locks[match.match_id] = asyncio.Lock()
                battle = self.battles[match.match_id]
                # Bot units are created directly in their default top-side cells.
                battle.confirm_placement(bot_id)
                accepted, started = await self.manager.confirm_placement(bot_id)
                if not accepted or started:
                    raise RuntimeError("Не удалось подтвердить расстановку бота.")
                return PvpQueueResult("matched", match)
            except Exception:
                match = self.manager.get_match(user_id)
                if match is not None:
                    await self.manager.finish_match(match, None, None)
                self.battles.pop(match.match_id, None) if match is not None else None
                self._match_locks.pop(match.match_id, None) if match is not None else None
                self.teams.pop(user_id, None)
                self.teams.pop(bot_id, None)
                self.bot_players.discard(bot_id)
                raise

    def schedule_bot_turn(self, match: PvpMatch) -> None:
        bot_id = match.current_player_id
        if bot_id not in self.bot_players or match.phase != "battle":
            return
        existing = self.bot_tasks.get(match.match_id)
        if existing is not None and not existing.done():
            return
        self.bot_tasks[match.match_id] = asyncio.create_task(self._run_bot_turn(match.match_id))

    async def _run_bot_turn(self, match_id: int) -> None:
        try:
            while True:
                match = self.manager.matches.get(match_id)
                if match is None or match.phase != "battle":
                    return
                bot_id = match.current_player_id
                if bot_id not in self.bot_players:
                    return
                current = self.get(bot_id)
                if current is None:
                    return
                _, battle = current
                pending = [u for u in battle.turns.get_pending_units() if battle.owns(bot_id, u.unit_id)]
                if not pending:
                    try:
                        await self.end_turn(bot_id)
                        await self._refresh_match_messages(match)
                    except (ValueError, RuntimeError):
                        return
                    return
                # A short, variable pause makes the bot's turn readable and
                # avoids instant multi-action bursts in Telegram.
                await asyncio.sleep(random.uniform(2.2, 4.0))
                current = self.get(bot_id)
                if current is None or current[0].current_player_id != bot_id:
                    return
                _, battle = current
                pending = [u for u in battle.turns.get_pending_units() if battle.owns(bot_id, u.unit_id)]
                if not pending:
                    continue
                choices = []
                for unit in pending:
                    attack_type = battle.attack_type_for(unit)
                    targets = get_available_targets(battle.battle, unit, attack_type=attack_type)
                    if targets:
                        target = min(
                            targets,
                            key=lambda t: (t.current_health / max(1, t.max_health), t.current_health, -t.attack),
                        )
                        choices.append((unit, target))
                if not choices:
                    await self.end_turn(bot_id)
                    return
                # Prefer a likely knockout, then a stronger attacker.
                unit, target = max(
                    choices,
                    key=lambda pair: (
                        pair[1].current_health <= pair[0].attack,
                        pair[0].attack,
                        -pair[1].current_health,
                    ),
                )
                try:
                    _, _, status = await self.act(bot_id, unit.unit_id, target.unit_id)
                    await self._refresh_match_messages(match)
                except (ValueError, RuntimeError):
                    return
                if status != "same":
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            # Keep the Telegram update loop alive if an AI turn encounters an
            # unexpected ability/targeting edge case.
            return
        finally:
            self.bot_tasks.pop(match_id, None)

    async def _refresh_match_messages(self, match: PvpMatch) -> None:
        """Push the current PvP state to both human players after a bot action."""
        if self.bot is None or match.match_id not in self.battles:
            return
        try:
            # Lazy import avoids a module cycle during bot startup.
            from bot.handlers import _pvp_refresh_match
            await _pvp_refresh_match(match, self.bot)
        except Exception:
            # A presentation failure must not stop the bot's turn engine.
            return

    async def _process_match_result(self, match: PvpMatch) -> None:
        """Award trophies only for completed human-vs-human matches."""
        if match.winner_id is None or match.loser_id is None:
            return
        if match.winner_id in self.bot_players or match.loser_id in self.bot_players:
            return
        if match.match_id in self._processed_match_results:
            return
        self._processed_match_results.add(match.match_id)
        if self.db_pool is None:
            self.logger.error("PvP result not recorded: database pool is not attached (match %s)", match.match_id)
            return
        try:
            from game.trophies import apply_pvp_result
            results = await apply_pvp_result(self.db_pool, match.winner_id, match.loser_id)
            # PvP-победа также входит в ежедневные первые три победы,
            # за каждую из которых выдаётся отдельный Starr Drop.
            try:
                from database.queries import record_campaign_win
                daily = await record_campaign_win(self.db_pool, match.winner_id)
                if daily.get("drop_earned"):
                    self.logger.info(
                        "PvP win counted toward daily Starr Drop for %s (win %s)",
                        match.winner_id, daily.get("wins"),
                    )
            except Exception:
                # Не откатываем уже начисленные PvP-трофеи из-за ошибки
                # отдельной системы ежедневных наград.
                self.logger.exception(
                    "Failed to count PvP win toward daily Starr Drops for %s",
                    match.winner_id,
                )
            for uid, result in results.items():
                delta = int(result["delta"])
                change = f"+{delta}" if delta > 0 else str(delta)
                league = result["league"]
                line = (
                    f"🏆 <b>PvP-трофеи</b>\n"
                    f"{'Победа' if result['won'] else 'Поражение'}: {change} трофеев\n"
                    f"Баланс: <b>{result['after']}/500</b>\n"
                    f"Лига матча: <b>{league}</b>"
                )
                if uid in self.messages and self.bot is not None:
                    try:
                        await self.bot.send_message(self.messages[uid][0], line, parse_mode="HTML")
                    except Exception:
                        self.logger.warning("Could not send trophy result to %s", uid, exc_info=True)
        except Exception:
            self._processed_match_results.discard(match.match_id)
            self.logger.exception("Failed to apply PvP trophies for match %s", match.match_id)

    def attach_message(self, user_id: int, chat_id: int, message_id: int, bot: Any) -> None:
        self.bot = bot
        self.messages[int(user_id)] = (int(chat_id), int(message_id))

    async def notify(self, match: PvpMatch, text: str) -> None:
        if self.bot is None:
            return
        for uid in match.player_ids:
            if uid in self.bot_players:
                continue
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
            await self._process_match_result(match)
            await self.notify(match, self._result_text(match))
            self._cleanup(match)
            return result, battle, "finished"

        next_player = match.current_player_id
        status = "opponent" if next_player != int(user_id) else "same"
        if next_player in self.bot_players:
            self.schedule_bot_turn(match)
        return result, battle, status

    async def forfeit(self, user_id: int) -> PvpMatch:
        current = self.get(user_id)
        if current is None:
            raise ValueError("Активный PvP-матч не найден.")
        match, _ = current
        await self.manager.forfeit(int(user_id))
        await self._process_match_result(match)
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
        if kind == "turn":
            await self._process_match_result(match)
        await self.notify(match, self._result_text(match))
        self._cleanup(match)

    def _cleanup(self, match: PvpMatch) -> None:
        task = self.bot_tasks.pop(match.match_id, None)
        if task is not None and task is not asyncio.current_task():
            task.cancel()
        self.battles.pop(match.match_id, None)
        self._match_locks.pop(match.match_id, None)
        for uid in match.player_ids:
            self.messages.pop(uid, None)
        for uid in match.player_ids:
            self.teams.pop(uid, None)
            self.bot_players.discard(uid)

    async def shutdown(self) -> None:
        tasks = list(self.bot_tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.bot_tasks.clear()
        await self.manager.shutdown()
        self.battles.clear()
        self._match_locks.clear()
        self.teams.clear()
        self.messages.clear()


pvp_runtime = PvpRuntime()
