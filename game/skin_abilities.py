
"""Боевые атаки A для авторских скинов BrawlFights."""
from __future__ import annotations

import random

from game.action_executor import ActionResult
from game.battle import Effect
from game.targeting import get_column, get_row


WINTER_SKINS = {"Праздничный Фрэнк", "Сантамайк", "Снеговик Тик", "Пляжный Байрон", "Бандит Лу", "Хладнокровная Наджия"}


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
    "Фрэнк_праздничный": "Праздничный Фрэнк",
    "Динамайк_санта": "Сантамайк",
    "Тик_снеговик": "Снеговик Тик",
    "Байрон_пляжный": "Пляжный Байрон",
    "Лу_бандит": "Бандит Лу",
    "Наджия_хладнокровная": "Хладнокровная Наджия",
    "Спайк_бревновогодний": "Бревновогодний Спайк",
    "Вольт_секретный_агент": "Секретный Агент Вольт",
    "Честер_темный": "Темный Честер",
    "Вайт_кофейный": "Кофейный Вайт",
    "Айси_пингвиненок": "Пингвиненок Айси",
    "Скай_роликовая": "Роликовая Скай",
}


def _result(actor, target_ids, total_damage, kind="attack", extra_action=False, description=None, charge_name=None, charge_total=None):
    ids = tuple(dict.fromkeys(int(x) for x in target_ids))

    return ActionResult(
        unit_id=actor.unit_id,
        kind=kind,
        target_id=ids[0] if ids else None,
        damage=total_damage,
        affected_target_ids=ids,
        extra_action=extra_action,
        description=description,
        charge_name=charge_name,
        charge_total=charge_total,
    )


def has_skin_attack(skin_name: str) -> bool:
    """Есть ли у скина собственная атака A, заменяющая базовую."""
    return skin_name in SKIN_NAMES.values() or skin_name in WINTER_SKINS or skin_name == "Вампир Эль Примо"


def execute_skin_attack(battle, actor, selected_target, secondary_target_id=None):
    """Выполняет A активного скина. None означает обычную базовую атаку."""
    skin = actor.skin_name

    if not has_skin_attack(skin):
        return None

    # Кофейный Вайт атакует всех противников одновременно и не требует
    # выбранной цели. Для остальных скинов цель обязательна.
    if skin != "Кофейный Вайт" and (selected_target is None or not selected_target.is_alive):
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
        selected_column = (selected_target.position - 1) % 5
        line_targets = [
            target for target in enemies
            if target.is_alive and (target.position - 1) % 5 == selected_column
        ]
        for target in line_targets:
            hit(target, 20)
        allies = battle.get_alive_units(actor.side)
        if allies and line_targets:
            weakest = min(allies, key=lambda unit: (unit.current_health, unit.position))
            battle.heal(weakest.unit_id, 8 * len(line_targets))


    elif skin == "Праздничный Фрэнк":
        if any(e.get("source_id") == actor.unit_id and e.get("kind") == "frank_holiday_basic_charge" for e in battle.delayed_events):
            raise ValueError("Ёлкопад уже заряжается.")
        battle.delayed_events.append({
            "kind": "frank_holiday_basic_charge", "source_id": actor.unit_id,
            "target_id": selected_target.unit_id, "side": actor.side,
            "remaining_rounds": 1, "total_rounds": 2,
        })
        return _result(actor, [selected_target.unit_id], 0, kind="charge", charge_name="Ёлкопад", charge_total=2)

    elif skin == "Сантамайк":
        for target in list(enemies):
            dealt = hit(target, 11)
            if target.is_alive:
                battle._apply_effect(target.unit_id, Effect("weakness", 1, 25, actor.unit_id, True, True))
        return _result(actor, affected, total)

    elif skin == "Снеговик Тик":
        if any(e.get("source_id") == actor.unit_id and e.get("kind") == "snowman_tick_basic_charge" for e in battle.delayed_events):
            raise ValueError("Снежкопад уже заряжается.")
        battle.delayed_events.append({
            "kind": "snowman_tick_basic_charge", "source_id": actor.unit_id,
            "target_id": selected_target.unit_id, "side": actor.side,
            "remaining_rounds": 1, "total_rounds": 2,
        })
        return _result(actor, [selected_target.unit_id], 0, kind="charge", charge_name="Снежкопад", charge_total=2)

    elif skin == "Пляжный Байрон":
        # Сначала снимаем положительные эффекты, чтобы щиты и усиления
        # не продолжали действовать против яда Байрона.
        positive_effects = {
            "percent_shield", "flat_shield", "icy_shield",
            "damage_boost", "damage_intercept", "damage_vampirism",
            "damage_reflect", "negative_immunity", "dodge_chance",
            "white_clouds", "white_regen", "vince_heal",
            "frank_holiday_shield", "frank_holiday_damage_boost",
            "next_attack_damage_boost", "volt_bodyguard",
            "chester_flat_damage",
        }
        for key, effect in list(selected_target.effects.items()):
            if key in positive_effects or effect.name in positive_effects:
                selected_target.effects.pop(key, None)

        # Яд наносит по 6 урона в конце каждого из трёх ходов цели.
        # Первый эффект хранится под базовым ключом для совместимости
        # с отображением и очисткой; повторные наложения получают суффикс.
        poison_key = "beach_byron_poison"
        stack_index = 1
        while (
            poison_key in selected_target.effects
            if stack_index == 1
            else f"{poison_key}:{stack_index}" in selected_target.effects
        ):
            stack_index += 1
        effect_key = poison_key if stack_index == 1 else f"{poison_key}:{stack_index}"
        selected_target.effects[effect_key] = Effect(
            poison_key, 3, 6, actor.unit_id, False
        )
        affected.append(selected_target.unit_id)

    elif skin == "Бандит Лу":
        for _ in range(3):
            if not selected_target.is_alive:
                break
            hit(selected_target, 7)
        battle.delayed_events.append({
            "kind": "lou_cactus", "source_id": actor.unit_id,
            "target_id": selected_target.unit_id, "side": actor.side,
            "remaining_rounds": 3, "total_rounds": 3,
        })

    elif skin == "Хладнокровная Наджия":
        # Ваза пронзает линию: 8 прямого урона и снятие положительных эффектов.
        vase_col = (selected_target.position - 1) % 5
        vase_row = (selected_target.position - 1) // 5
        direction = -1 if actor.side == "player" else 1
        vase_targets = [selected_target]
        row = vase_row + direction
        while 0 <= row < 5:
            unit = battle.get_unit_at(row * 5 + vase_col + 1)
            if unit is not None and unit.is_alive and unit.side != actor.side:
                vase_targets.append(unit)
            row += direction

        positive_effects = {
            "percent_shield", "flat_shield", "icy_shield",
            "damage_intercept", "damage_vampirism", "damage_reflect",
            "negative_immunity", "damage_boost", "dodge_chance",
            "chester_flat_damage", "frank_holiday_damage_boost",
            "next_attack_damage_boost", "white_clouds", "white_regen",
            "vince_heal", "byron_heal", "sky_rink", "volt_level",
            "chester_bells", "vince_moths", "frank_holiday_garland_stacks",
        }
        for enemy in vase_targets:
            hit(enemy, 8)
            for key, effect in list(enemy.effects.items()):
                if key in positive_effects or effect.name in positive_effects:
                    enemy.effects.pop(key, None)

        # Морозная змея выбирается отдельно и не может повторно попасть
        # по врагу, уже поражённому вазой.
        snake = battle.get_unit(secondary_target_id) if secondary_target_id is not None else None
        vase_ids = {enemy.unit_id for enemy in vase_targets}
        if snake is not None and snake.is_alive and snake.side != actor.side and snake.unit_id not in vase_ids:
            boost = actor.effects.pop("nadjiya_snake_damage_boost", None)
            snake_damage = 22 + (boost.power if boost is not None else 0)
            hit(snake, snake_damage)
            battle.apply_stun(snake.unit_id, 1, source_id=actor.unit_id)
            # Самооглушение видно сразу после атаки и сохраняется
            # на протяжении следующего хода, который Наджия автоматически
            # пропускает. Снять эффект можно только после этого пропуска.
            actor.effects["stun"] = Effect("stun", 2, 0, actor.unit_id)
            actor.effects["nadjiya_self_stun"] = Effect(
                "nadjiya_self_stun", 1, 0, actor.unit_id
            )

    elif skin == "Бревновогодний Спайк":
        hit(selected_target, 25)
        selected_row = get_row(selected_target.position)
        for enemy in list(enemies):
            if enemy.is_alive and get_row(enemy.position) == selected_row:
                hit(enemy, 15)

    elif skin == "Секретный Агент Вольт":
        level_effect = actor.effects.get("volt_level")
        level = max(1, min(4, level_effect.power if level_effect else 1))
        delayed_damage = min(36, 30 + (level - 1) * 2)
        selected_target.effects["volt_delayed_strike"] = Effect(
            "volt_delayed_strike", 1, delayed_damage, actor.unit_id
        )
        affected.append(selected_target.unit_id)
        return _result(
            actor, affected, total,
            description=f"Секретная операция: {selected_target.fighter_name} получит {delayed_damage} урона в начале своего следующего хода",
        )

    elif skin == "Темный Честер":
        victim = random.choice(battle.get_alive_units(actor.side))
        self_damage = max(1, victim.max_health * 3 // 100)
        battle.apply_damage(victim.unit_id, self_damage)
        dealt = hit(selected_target, self_damage + 10)
        description = (
            f"Темные бубенцы: {victim.fighter_name} получил {self_damage} урона; "
            f"{selected_target.fighter_name} получил {dealt} урона"
        )
        return _result(actor, affected or [selected_target.unit_id], total, description=description)

    elif skin == "Кофейный Вайт":
        for enemy in list(enemies):
            hit(enemy, 8)
        extra = random.random() < 0.55
        return _result(
            actor, affected or [selected_target.unit_id], total,
            extra_action=extra,
            description="Горячий кофе: Вайт получает дополнительное действие" if extra else "Горячий кофе: атака завершена",
        )

    elif skin == "Пингвиненок Айси":
        hit(selected_target, 32)

    elif skin == "Роликовая Скай":
        hit(selected_target, 28)
        row, col = get_row(selected_target.position), get_column(selected_target.position)
        adjacent = [
            row2 * 5 + col2 + 1
            for row2, col2 in ((row - 1, col), (row + 1, col), (row, col - 1), (row, col + 1))
            if 0 <= row2 < 5 and 0 <= col2 < 5
            and battle.get_unit_at(row2 * 5 + col2 + 1) is None
        ]
        if adjacent:
            destination = min(adjacent, key=lambda pos: (
                abs(get_row(pos) - get_row(actor.position))
                + abs(get_column(pos) - get_column(actor.position)), pos
            ))
            old_position = actor.position
            if battle.move_unit(actor.unit_id, destination):
                path = []
                current_row, current_col = get_row(old_position), get_column(old_position)
                dest_row, dest_col = get_row(destination), get_column(destination)
                while current_row != dest_row:
                    current_row += 1 if dest_row > current_row else -1
                    path.append(current_row * 5 + current_col + 1)
                while current_col != dest_col:
                    current_col += 1 if dest_col > current_col else -1
                    path.append(current_row * 5 + current_col + 1)
                for pos in path[:-1]:
                    passer = battle.get_unit_at(pos)
                    if passer is not None and passer.side != actor.side and passer.is_alive:
                        hit(passer, 14)

    return _result(
        actor,
        affected or [selected_target.unit_id],
        total,
    )


def execute_skin_defense(battle, unit_id, target_id):
    """Защитные способности шести зимних скинов; None — обычная Z."""
    actor = battle.get_unit(unit_id)
    if actor is None or not actor.is_alive:
        raise ValueError("Боец не найден.")
    skin = actor.skin_name
    known = {"Праздничный Фрэнк", "Сантамайк", "Снеговик Тик", "Пляжный Байрон", "Бандит Лу", "Хладнокровная Наджия", "Бревновогодний Спайк", "Секретный Агент Вольт", "Темный Честер", "Кофейный Вайт", "Пингвиненок Айси", "Роликовая Скай"}
    if skin not in known:
        return None
    target = battle.get_unit(target_id) if target_id is not None else None
    if target is None or not target.is_alive or target.side != actor.side:
        raise ValueError("Выбери живого союзника.")

    if skin == "Праздничный Фрэнк":
        # Уровень гирлянды принадлежит самому Фрэнку, а не союзнику.
        # Каждый новый запуск усиливает следующий эффект, даже если цель другая.
        stacks = actor.effects.get("frank_holiday_garland_stacks")
        stack_count = min(5, (stacks.power if stacks is not None else 0) + 1)
        actor.effects["frank_holiday_garland_stacks"] = Effect(
            "frank_holiday_garland_stacks", 999, stack_count, actor.unit_id
        )
        shield_power = stack_count * 10
        boost_power = stack_count * 12
        # Каждый выбранный союзник получает свой эффект на 2 хода.
        # Повторный выбор того же союзника обновляет его до нового уровня,
        # но не увеличивает уровень гирлянды сам по себе.
        target.effects["frank_holiday_shield"] = Effect(
            "percent_shield", 2, shield_power, actor.unit_id, True
        )
        target.effects["frank_holiday_damage_boost"] = Effect(
            "damage_boost", 2, boost_power, actor.unit_id, True
        )
        return ActionResult(
            unit_id=unit_id, kind="defensive", target_id=target.unit_id,
            affected_target_ids=(target.unit_id,),
            description=f"Гирлянда: {target.fighter_name} получил щит −{shield_power}% и +{boost_power}% к урону",
        )

    if skin == "Сантамайк":
        if random.random() < 0.5:
            healed = battle.heal(target.unit_id, target.max_health * 15 // 100)
            battle._apply_effect(target.unit_id, Effect("flat_shield", 99, 15, actor.unit_id, True, max_power=15))
            return ActionResult(unit_id=unit_id, kind="defensive", target_id=target.unit_id, damage=-healed, affected_target_ids=(target.unit_id,), description=f"Подарок по списку: {target.fighter_name} получил подарок (+{healed} HP и щит 15 HP)")
        target.effects["damage_boost"] = Effect("damage_boost", 1, 20, actor.unit_id, True)
        battle._apply_effect(target.unit_id, Effect("damage_taken_up", 1, 20, actor.unit_id, True))
        return ActionResult(unit_id=unit_id, kind="defensive", target_id=target.unit_id, affected_target_ids=(target.unit_id,), description=f"Подарок по списку: {target.fighter_name} получил уголь (+20% урона и +20% входящего урона)")

    if skin == "Снеговик Тик":
        freeze = target.effects.pop("freeze_points", None)
        legacy = target.effects.pop("lou_freeze_points", None)
        points = (freeze.power if freeze else 0) + (legacy.power if legacy else 0)
        healed = battle.heal(target.unit_id, 14 + 7 * points)
        return ActionResult(unit_id=unit_id, kind="defensive", target_id=target.unit_id, damage=-healed, affected_target_ids=(target.unit_id,), description=f"Снег на твоем лице: {target.fighter_name} восстановил {healed} HP; снято очков заморозки: {points}")

    if skin == "Пляжный Байрон":
        negative = {
            "poison", "byron_poison", "beach_byron_poison", "nadjiya_poison",
            "chester_poison", "snake_poison", "stun", "burn", "slow",
            "weakness", "silence", "blind", "freeze", "bleed",
            "damage_taken_up", "freeze_points", "lou_freeze_points",
        }
        removed = 0
        for key in list(target.effects):
            if key in negative or target.effects[key].name in negative:
                target.effects.pop(key, None)
                removed += 1
        amount = target.max_health * 12 // 100 * removed
        healed = battle.heal(target.unit_id, amount)
        return ActionResult(unit_id=unit_id, kind="defensive", target_id=target.unit_id, damage=-healed, affected_target_ids=(target.unit_id,), description=f"Лимонад: снято эффектов {removed}, восстановлено {healed} HP")

    if skin == "Бандит Лу":
        if target.unit_id == actor.unit_id:
            raise ValueError("Лассо можно применить только к другому союзнику.")
        candidates = [
            pos for pos in range(1, 26)
            if battle.get_unit_at(pos) in (None, target)
        ]
        if not candidates:
            raise ValueError("Нет свободной клетки рядом с Лу.")
        destination = min(candidates, key=lambda pos: (
            abs((pos - 1) // 5 - (actor.position - 1) // 5)
            + abs((pos - 1) % 5 - (actor.position - 1) % 5), pos
        ))
        if destination != target.position and not battle.move_unit(target.unit_id, destination):
            raise ValueError("Не удалось притянуть союзника.")
        return ActionResult(unit_id=unit_id, kind="defensive", target_id=target.unit_id, affected_target_ids=(target.unit_id,), description=f"Лассо: {target.fighter_name} притянут к Лу и может действовать ещё раз", extra_action=True)

    if skin == "Хладнокровная Наджия":
        if target.unit_id == actor.unit_id:
            raise ValueError("Хладнокровие можно наложить только на другого союзника.")
        # Защита блокирует весь исходящий урон союзника в течение его
        # следующего действия. После этого половина расчётного урона
        # станет усилением только для следующей морозной змеи Наджии.
        target.effects["nadjiya_cold_blood"] = Effect(
            "nadjiya_cold_blood", 1, 100, actor.unit_id,
            False, True,
        )
        return ActionResult(
            unit_id=unit_id, kind="defensive", target_id=target.unit_id,
            affected_target_ids=(target.unit_id,),
            description=f"Хладнокровие: {target.fighter_name} не наносит урон в следующем действии; половина его расчётного урона усилит следующую змею Наджии",
        )

    if skin == "Бревновогодний Спайк":
        healed = battle.heal(target.unit_id, 20)
        line_row = get_row(target.position)
        affected = [target.unit_id]
        for ally in battle.get_alive_units(actor.side):
            if get_row(ally.position) == line_row:
                healed += battle.heal(ally.unit_id, 12)
                if ally.unit_id not in affected:
                    affected.append(ally.unit_id)
        return ActionResult(
            unit_id=unit_id, kind="defensive", target_id=target.unit_id,
            damage=-healed, affected_target_ids=tuple(affected),
            description=f"В лесу родилось бревно: команда восстановила {healed} HP",
        )

    if skin == "Секретный Агент Вольт":
        target.effects["volt_bodyguard"] = Effect(
            "volt_bodyguard", 1, 40, actor.unit_id, True
        )
        return ActionResult(
            unit_id=unit_id, kind="defensive", target_id=target.unit_id,
            affected_target_ids=(target.unit_id,),
            description=f"Телохранитель: Вольт с шансом 40% примет урон вместо {target.fighter_name}",
        )

    if skin == "Темный Честер":
        destination = target.position + 5 if target.side == "player" else target.position - 5
        if 1 <= destination <= 25 and battle.get_unit_at(destination) is None:
            battle.move_unit(target.unit_id, destination)
        healed = battle.heal(target.unit_id, target.max_health * 15 // 100)
        battle._apply_effect(
            target.unit_id, Effect("damage_taken_up", 1, 15, actor.unit_id, True)
        )
        return ActionResult(
            unit_id=unit_id, kind="defensive", target_id=target.unit_id,
            damage=-healed, affected_target_ids=(target.unit_id,),
            description=f"Коробка кошмаров: {target.fighter_name} восстановил {healed} HP и получил +15% входящего урона на 1 ход",
        )

    if skin == "Кофейный Вайт":
        target.effects["damage_boost"] = Effect("damage_boost", 1, 25, actor.unit_id)
        return ActionResult(
            unit_id=unit_id, kind="defensive", target_id=target.unit_id,
            affected_target_ids=(target.unit_id,), extra_action=True,
            description=f"Бодрящий аромат: {target.fighter_name} получил +25% урона и дополнительное действие",
        )

    if skin == "Пингвиненок Айси":
        target.effects["dodge_chance"] = Effect("dodge_chance", 1, 70, actor.unit_id, True)
        row, col = get_row(target.position), get_column(target.position)
        adjacent = [
            row2 * 5 + col2 + 1
            for row2, col2 in ((row - 1, col), (row + 1, col), (row, col - 1), (row, col + 1))
            if 0 <= row2 < 5 and 0 <= col2 < 5
            and battle.get_unit_at(row2 * 5 + col2 + 1) is None
        ]
        moved = False
        if adjacent:
            destination = min(adjacent, key=lambda pos: (
                abs(get_row(pos) - get_row(actor.position))
                + abs(get_column(pos) - get_column(actor.position)), pos
            ))
            moved = battle.move_unit(actor.unit_id, destination)
        return ActionResult(
            unit_id=unit_id, kind="defensive", target_id=target.unit_id,
            affected_target_ids=(target.unit_id,),
            description=f"Скольжение пингвиненка: {target.fighter_name} получил 70% уклонения на 1 ход; Айси {'переместился' if moved else 'не смог переместиться'}",
        )

    if skin == "Роликовая Скай":
        candidates = [pos for pos in range(16, 26) if battle.get_unit_at(pos) is None]
        if candidates:
            battle.move_unit(target.unit_id, random.choice(candidates))
        target.effects["damage_reflect"] = Effect(
            "damage_reflect", 2, 20, actor.unit_id, True
        )
        return ActionResult(
            unit_id=unit_id, kind="defensive", target_id=target.unit_id,
            affected_target_ids=(target.unit_id,),
            description=f"Шарики за ролики: {target.fighter_name} перемещён и отражает 20 урона в течение 2 ходов",
        )

    return None
