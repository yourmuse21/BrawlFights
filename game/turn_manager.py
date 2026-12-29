
from typing import Literal

from game.battle import Battle, BattleUnit

TurnSide = Literal["player", "enemy"]


class TurnManager:
    def __init__(self, battle: Battle):
        self.battle = battle
        self.current_side: TurnSide = "player"
        self.round_number = 1

        self.acted_unit_ids: set[int] = set()

    def get_pending_units(self) -> list[BattleUnit]:
        """
        Возвращает живых бойцов текущей стороны,
        которые ещё не совершили действие в этом раунде.
        """
        if self.battle.is_finished:
            return []

        return [
            unit
            for unit in self.battle.get_alive_units(self.current_side)
            if not unit.is_summon and unit.unit_id not in self.acted_unit_ids
        ]

    def is_phase_complete(self) -> bool:
        """Проверяет, совершили ли все живые бойцы действие."""
        return len(self.get_pending_units()) == 0

    def complete_action(self, unit_id: int, allow_extra_action: bool = False) -> None:
        """
        Засчитывает действие бойца и при необходимости
        переключает очередь.
        """
        if self.battle.is_finished:
            raise RuntimeError("Бой уже завершён.")

        unit = self.battle.get_unit(unit_id)

        if unit is None:
            raise ValueError("Боец не найден.")

        if not unit.is_alive:
            raise ValueError("Мёртвый боец не может совершить действие.")

        if unit.side != self.current_side:
            raise ValueError("Сейчас очередь другой стороны.")

        if unit_id in self.acted_unit_ids:
            raise ValueError("Этот боец уже совершил действие.")

        self.acted_unit_ids.add(unit_id)
        self.battle.unit_action_counts[unit_id] = self.battle.unit_action_counts.get(unit_id, 0) + 1
        limit = self.battle.special_turn_limits.get(unit_id)
        if limit is not None and self.battle.unit_action_counts[unit_id] >= limit:
            # Робот уровня 8 исчезает после семи собственных ходов.
            unit.current_health = 0
            unit.is_alive = False
            unit.effects.clear()
            self.battle.is_finished = True
            self.battle.winner = "player"
            return
        if allow_extra_action:
            self.acted_unit_ids.discard(unit_id)
            return
        self._advance_if_complete()

    def try_skip_stunned_unit(self, unit_id: int) -> bool:
        """
        Проверяет оглушение бойца.

        Если боец оглушён, он пропускает действие,
        но его ход засчитывается.
        """
        if self.battle.is_finished:
            return False

        unit = self.battle.get_unit(unit_id)

        if unit is None or not unit.is_alive:
            return False

        if unit.side != self.current_side:
            raise ValueError("Сейчас очередь другой стороны.")

        if unit_id in self.acted_unit_ids:
            raise ValueError("Этот боец уже совершил действие.")

        if self.battle.consume_stun(unit_id):
            self.complete_action(unit_id)
            return True

        return False

    def _advance_if_complete(self) -> None:
        """Переключает сторону, когда все живые бойцы сходили."""
        if self.battle.is_finished:
            return

        if not self.is_phase_complete():
            return

        self.acted_unit_ids.clear()

        if self.current_side == "player":
            self.current_side = "enemy"
        else:
            self.current_side = "player"
            self.round_number += 1

    def advance_if_phase_complete(self) -> None:
        """Проверяет фазу повторно после эффектов, которые могли убить бойца."""
        self._advance_if_complete()

    def end_current_phase(self) -> None:
        """Принудительно завершает текущую фазу, засчитывая пропущенные действия."""
        if self.battle.is_finished:
            raise RuntimeError("Бой уже завершён.")
        if self.current_side != "player":
            raise ValueError("Сейчас нельзя завершить ход игрока.")

        # Все оставшиеся живые бойцы считаются пропустившими действие.
        # Это также закрывает фазу, если один из бойцов погиб до своего хода.
        self.acted_unit_ids.update(
            unit.unit_id for unit in self.get_pending_units()
        )
        self._advance_if_complete()

    def get_current_side(self) -> TurnSide:
        return self.current_side

    def get_round_number(self) -> int:
        return self.round_number

    def has_unit_acted(self, unit_id: int) -> bool:
        return unit_id in self.acted_unit_ids
