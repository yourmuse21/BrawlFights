
from __future__ import annotations

from typing import Literal

from game.battle import Battle, BattleUnit, Side


AttackType = Literal[
    "normal",
    "piercing",
    "thrower",
    "direct",
    "column",
    "all",
]

VALID_ATTACK_TYPES = {
    "normal",
    "piercing",
    "thrower",
    "direct",
    "column",
    "all",
}


def get_opposite_side(side: Side) -> Side:
    return "enemy" if side == "player" else "player"


def get_row(position: int) -> int:
    return (position - 1) // 5


def get_column(position: int) -> int:
    return (position - 1) % 5


def _target_order(
    unit: BattleUnit,
    attacker_side: Side,
) -> tuple[int, int]:
    """
    Сортировка целей слева направо,
    затем от ближайшего ряда к дальнему.
    Игрок атакует снизу вверх, враги — сверху вниз.
    """
    row = get_row(unit.position)

    if attacker_side == "player":
        return get_column(unit.position), -row

    return get_column(unit.position), row


def _damage_order(
    unit: BattleUnit,
    attacker_side: Side,
) -> tuple[int, int]:
    """Порядок получения массового урона: сначала ближайшие цели."""
    row = get_row(unit.position)

    if attacker_side == "player":
        return -row, get_column(unit.position)

    return row, get_column(unit.position)


def _is_valid_attacker(
    battle: Battle,
    attacker: BattleUnit,
) -> bool:
    if not attacker.is_alive:
        return False

    return any(
        unit.unit_id == attacker.unit_id
        for unit in battle.get_alive_units(attacker.side)
    )


def _get_front_targets(
    enemies: list[BattleUnit],
    attacker_side: Side,
) -> list[BattleUnit]:
    """
    Возвращает только передних врагов в каждой колонке.
    Игрок атакует снизу вверх, противники — сверху вниз.
    """
    front_by_column: dict[int, BattleUnit] = {}

    for enemy in enemies:
        column = get_column(enemy.position)
        current = front_by_column.get(column)

        if current is None:
            front_by_column[column] = enemy
            continue

        enemy_row = get_row(enemy.position)
        current_row = get_row(current.position)

        if attacker_side == "player":
            if enemy_row > current_row:
                front_by_column[column] = enemy
        else:
            if enemy_row < current_row:
                front_by_column[column] = enemy

    return sorted(
        front_by_column.values(),
        key=lambda unit: _target_order(unit, attacker_side),
    )


def get_available_targets(
    battle: Battle,
    attacker: BattleUnit,
    attack_type: AttackType = "normal",
) -> list[BattleUnit]:
    """
    Возвращает цели, доступные для выбранного типа атаки.

    normal:
        Только передние враги в каждой колонке.

    piercing, thrower, direct:
        Любой живой противник.

    column:
        Любой живой противник — выбор цели определяет колонку.

    all:
        Все живые противники.
    """
    if attack_type not in VALID_ATTACK_TYPES:
        raise ValueError(f"Неизвестный тип атаки: {attack_type}")

    if not _is_valid_attacker(battle, attacker):
        return []

    enemies = battle.get_alive_units(
        get_opposite_side(attacker.side)
    )

    if attack_type == "normal":
        return _get_front_targets(enemies, attacker.side)

    return sorted(
        enemies,
        key=lambda unit: _target_order(unit, attacker.side),
    )


def resolve_attack_targets(
    battle: Battle,
    attacker: BattleUnit,
    target: BattleUnit | None,
    attack_type: AttackType = "normal",
) -> list[BattleUnit]:
    """
    Определяет фактических получателей урона.

    normal:
        Ближайший противник в выбранной колонке.

    piercing, thrower, direct:
        Выбранная цель без блокировки.

    column:
        Все противники в выбранной колонке.

    all:
        Все живые противники.
    """
    if attack_type not in VALID_ATTACK_TYPES:
        raise ValueError(f"Неизвестный тип атаки: {attack_type}")

    if not _is_valid_attacker(battle, attacker):
        return []

    enemies = battle.get_alive_units(
        get_opposite_side(attacker.side)
    )

    enemies_by_id = {
        unit.unit_id: unit
        for unit in enemies
    }

    if attack_type == "all":
        return sorted(
            enemies,
            key=lambda unit: _damage_order(unit, attacker.side),
        )

    if target is None or target.unit_id not in enemies_by_id:
        return []

    selected_target = enemies_by_id[target.unit_id]

    if attack_type in ("piercing", "thrower", "direct"):
        return [selected_target]

    target_column = get_column(selected_target.position)

    same_column = [
        enemy
        for enemy in enemies
        if get_column(enemy.position) == target_column
    ]

    if attack_type == "column":
        return sorted(
            same_column,
            key=lambda unit: _damage_order(unit, attacker.side),
        )

    # Обычная атака: выбираем ближайшего врага в колонке.
    if attacker.side == "player":
        actual_target = max(
            same_column,
            key=lambda unit: get_row(unit.position),
        )
    else:
        actual_target = min(
            same_column,
            key=lambda unit: get_row(unit.position),
        )

    return [actual_target]


def select_target(
    battle: Battle,
    attacker: BattleUnit,
    attack_type: AttackType = "normal",
) -> BattleUnit | None:
    targets = get_available_targets(
        battle,
        attacker,
        attack_type,
    )

    return targets[0] if targets else None
