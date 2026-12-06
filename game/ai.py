
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Literal

from game.battle import Battle, BattleUnit
from game.targeting import AttackType, get_available_targets


ActionKind = Literal["attack", "ability", "defend"]


@dataclass
class AIOption:
    """
    Вариант действия, который доступен конкретному врагу.

    attack:
        Обычная атака. Использует attack_type.

    ability:
        Способность. ability_id задаётся игровой логикой.
        target_ids можно указать, если способность требует цель.

    defend:
        Защита. Добавлять этот вариант только тогда,
        когда врагу разрешено защищаться.
    """
    kind: ActionKind
    attack_type: AttackType = "normal"
    ability_id: str | None = None
    target_ids: list[int] | None = None
    shield_percent: int | None = None
    shield_duration: int | None = None


@dataclass
class AIAction:
    """Решение ИИ на один ход."""
    unit_id: int
    kind: ActionKind
    target_id: int | None = None
    attack_type: AttackType | None = None
    ability_id: str | None = None
    shield_percent: int | None = None
    shield_duration: int | None = None


class EnemyAI:
    def __init__(self):
        self.acted_unit_ids: set[int] = set()

    def begin_turn(self) -> None:
        """Начинает новый ход команды противников."""
        self.acted_unit_ids.clear()

    def _get_ability_targets(
        self,
        battle: Battle,
        attacker: BattleUnit,
        option: AIOption,
    ) -> list[BattleUnit]:
        """Возвращает допустимые цели способности."""
        if option.target_ids is None:
            return []

        # Способность Робота-пирога Z выбирает союзника, остальные
        # способности с target_ids по умолчанию выбирают противника.
        target_side = attacker.side if option.ability_id in {"pie_ally_heal", "past_robot_interference"} else (
            "player" if attacker.side == "enemy" else "enemy"
        )
        enemies = battle.get_alive_units(target_side)

        allowed_ids = set(option.target_ids)

        return [
            unit for unit in enemies
            if unit.unit_id in allowed_ids
        ]

    def _prepare_option(
        self,
        battle: Battle,
        attacker: BattleUnit,
        option: AIOption,
    ) -> AIAction | None:
        """Проверяет вариант действия и готовит его к выполнению."""

        if option.kind == "attack":
            targets = get_available_targets(
                battle,
                attacker,
                attack_type=option.attack_type,
            )

            if not targets:
                return None

            target = random.choice(targets)

            return AIAction(
                unit_id=attacker.unit_id,
                kind="attack",
                target_id=target.unit_id,
                attack_type=option.attack_type,
            )

        if option.kind == "ability":
            if not option.ability_id:
                raise ValueError(
                    "Для способности необходимо указать ability_id."
                )

            target_id = None

            if option.target_ids is not None:
                targets = self._get_ability_targets(
                    battle,
                    attacker,
                    option,
                )

                if not targets:
                    return None

                target = random.choice(targets)
                target_id = target.unit_id

            return AIAction(
                unit_id=attacker.unit_id,
                kind="ability",
                target_id=target_id,
                ability_id=option.ability_id,
            )

        if option.kind == "defend":
            return AIAction(
                unit_id=attacker.unit_id,
                kind="defend",
                shield_percent=option.shield_percent,
                shield_duration=option.shield_duration,
            )

        raise ValueError(f"Неизвестное действие ИИ: {option.kind}")

    def choose_action(
        self,
        battle: Battle,
        attacker: BattleUnit,
        available_options: list[AIOption],
    ) -> AIAction | None:
        """
        Выбирает случайное доступное действие.

        Один враг может получить не более одного действия
        за один ход команды противников.
        """
        if battle.is_finished:
            return None

        if attacker.side != "enemy":
            raise ValueError("EnemyAI может управлять только врагами.")

        if not attacker.is_alive:
            return None

        if attacker.unit_id in self.acted_unit_ids:
            return None

        valid_actions = []

        for option in available_options:
            action = self._prepare_option(
                battle,
                attacker,
                option,
            )

            if action is not None:
                valid_actions.append(action)

        if not valid_actions:
            return None

        selected_action = random.choice(valid_actions)

        self.acted_unit_ids.add(attacker.unit_id)

        return selected_action
	