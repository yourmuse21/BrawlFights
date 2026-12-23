
"""Боевые атаки A для девяти авторских скинов BrawlFights."""
from __future__ import annotations

import random

from game.action_executor import ActionResult
from game.battle import Effect
from game.targeting import get_column


SKIN_NAMES = {
    "Шелли": "Бандитка Шелли",
    "Пайпер": "Розовая Пайпер",
    "Эль Примо": "Вампримо",
    "Поко": "Фантом Поко",
    "Динамайк": "Взрывной волшебник Диномайк",
    "Мортис": "Театральный Мортис",
    "Ева": "Яблочная Ева",
    "Фрэнк": "Пляжный Фрэнк",
    "Тик": "Яичный Тик",
    "Шелли_звёздная": "Звёздная Шелли",
    "Эль Примо_рудо": "Эль Рудо Примо",
    "Поко_старр": "Поко Старр",
}


def _result(actor, target_ids, total_damage):
    ids = tuple(dict.fromkeys(int(x) for x in target_ids))

    return ActionResult(
        unit_id=actor.unit_id,
        kind="attack",
        target_id=ids[0] if ids else None,
        damage=total_damage,
        affected_target_ids=ids,
    )


def execute_skin_attack(battle, actor, selected_target):
    """Выполняет A активного скина. None означает обычную базовую атаку."""
    skin = actor.skin_name

    if skin not in SKIN_NAMES.values() and skin != "Вампир Эль Примо":
        return None

    if selected_target is None or not selected_target.is_alive:
        raise ValueError("Выбери живого противника.")

    enemies = battle.get_alive_units(
        "enemy" if actor.side == "player" else "player"
    )

    total = 0
    affected = []

    def hit(target, damage):
        nonlocal total

        if target is None or not target.is_alive:
            return 0

        actual = battle.apply_attack_damage(
            actor.unit_id,
            target.unit_id,
            damage,
        )

        total += actual

        if actual > 0 and target.unit_id not in affected:
            affected.append(target.unit_id)

        return actual

    if skin == "Бандитка Шелли":
        hit(selected_target, 30)

        if selected_target.is_alive:
            battle._apply_effect(
                selected_target.unit_id,
                Effect("weakness", 2, 20, actor.unit_id, True),
            )

    elif skin == "Розовая Пайпер":
        actual = hit(selected_target, 30)
        battle.heal(actor.unit_id, actual * 20 // 100)

    elif skin in {"Вампримо", "Вампир Эль Примо"}:
        actual = hit(selected_target, 30)
        battle.heal(actor.unit_id, actual * 35 // 100)

    elif skin == "Фантом Поко":
        column = get_column(selected_target.position)

        for target in list(enemies):
            if get_column(target.position) == column and target.is_alive:
                hit(target, 18)
                if target.is_alive:
                    battle._apply_effect(
                        target.unit_id,
                        Effect(
                            name="damage_taken_up",
                            duration=1,
                            power=15,
                            source_id=actor.unit_id,
                        ),
                    )

    elif skin == "Взрывной волшебник Диномайк":
        for target in list(enemies):
            hit(target, 15)

        battle.heal(actor.unit_id, total * 15 // 100)

    elif skin == "Театральный Мортис":
        if random.random() < 0.20:
            alternatives = [
                unit for unit in enemies
                if unit.unit_id != selected_target.unit_id and unit.is_alive
            ]

            target = random.choice(alternatives) if alternatives else selected_target
            hit(target, 40 if target is not selected_target else 28)
        else:
            hit(selected_target, 28)

    elif skin == "Яблочная Ева":
        for _ in range(3):
            if not selected_target.is_alive:
                break

            damage = 10 + (7 if random.random() < 0.20 else 0)
            hit(selected_target, damage)

    elif skin == "Пляжный Фрэнк":
        hit(selected_target, 28)

        if selected_target.is_alive:
            battle._apply_effect(
                selected_target.unit_id,
                Effect("weakness", 1, 40, actor.unit_id, True),
            )

    elif skin == "Яичный Тик":
        for _ in range(3):
            if not selected_target.is_alive:
                break

            hit(selected_target, 8)

        if selected_target.is_alive:
            battle._apply_effect(
                selected_target.unit_id,
                Effect(
                    name="silence",
                    duration=1,
                    power=0,
                    source_id=actor.unit_id,
                ),
            )

    elif skin == "Звёздная Шелли":
        nearest = min(
            enemies,
            key=lambda unit: (
                abs((unit.position - 1) // 5 - (actor.position - 1) // 5)
                + abs((unit.position - 1) % 5 - (actor.position - 1) % 5),
                unit.position,
            ),
            default=selected_target,
        )
        hit(nearest, 32)
        if random.random() < 0.15:
            for target in list(enemies):
                if target.unit_id != nearest.unit_id and target.is_alive:
                    hit(target, 16)

    elif skin == "Эль Рудо Примо":
        hit(selected_target, 25)
        if selected_target.is_alive:
            battle._apply_effect(
                selected_target.unit_id,
                Effect("weakness", 2, 25, actor.unit_id, True),
            )

    elif skin == "Поко Старр":
        selected_row = (selected_target.position - 1) // 5
        selected_column = (selected_target.position - 1) % 5
        line_targets = [
            target for target in enemies
            if target.is_alive and (
                (target.position - 1) // 5 == selected_row
                or (target.position - 1) % 5 == selected_column
            )
        ]
        for target in line_targets:
            hit(target, 20)
        allies = battle.get_alive_units(actor.side)
        if allies and line_targets:
            weakest = min(allies, key=lambda unit: (unit.current_health, unit.position))
            battle.heal(weakest.unit_id, 8 * len(line_targets))

    return _result(
        actor,
        affected or [selected_target.unit_id],
        total,
    )
