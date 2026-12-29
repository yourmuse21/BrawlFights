from __future__ import annotations

import random
from game.action_executor import ActionResult, UnitMovement
from game.battle import Battle, BattleUnit, Effect
from game.targeting import get_column, get_row, resolve_attack_targets


def _movement(battle: Battle, unit_id: int, position: int):
    unit = battle.get_unit(unit_id)
    if unit is None or not unit.is_alive:
        return None
    old_position = unit.position
    if old_position == position or not battle.move_unit(unit_id, position):
        return None
    return UnitMovement(unit_id=unit_id, from_position=old_position, to_position=position)


def _result(unit_id, target_id=None, damage=0, affected=(), movements=()):
    result = ActionResult(
        unit_id=unit_id, kind="ability", target_id=target_id, damage=damage,
        affected_target_ids=tuple(dict.fromkeys(affected)), movements=tuple(movements),
    )
    return result


def _enemies(battle, actor):
    return battle.get_alive_units("enemy" if actor.side == "player" else "player")


def _nearest_free(battle, target):
    row, col = get_row(target.position), get_column(target.position)
    candidates = []
    for pos in range(1, 26):
        if battle.get_unit_at(pos) is not None:
            continue
        distance = abs(get_row(pos) - row) + abs(get_column(pos) - col)
        candidates.append((distance, pos))
    return min(candidates)[1] if candidates else None


def create_shelly_super(primary_damage: int = 70, splash_damage: int = 35):
    if primary_damage < 0 or splash_damage < 0:
        raise ValueError("Урон не может быть отрицательным.")
    def handler(battle, unit_id, target_id):
        actor = battle.get_unit(unit_id)
        enemies = _enemies(battle, actor)
        target = next((u for u in enemies if u.unit_id == target_id), None) if target_id is not None else None
        if target is None:
            if not enemies: raise ValueError("Нет живых противников.")
            target = max(enemies, key=lambda u: (u.current_health, -u.position))
        total = battle.apply_attack_damage(unit_id, target.unit_id, primary_damage)
        affected = [target.unit_id]
        # Все противники за выбранной целью на той же вертикальной линии.
        direction = 1 if actor.side == "player" else -1
        row = get_row(target.position) + direction
        while 0 <= row < 5:
            pos = row * 5 + get_column(target.position) + 1
            behind = battle.get_unit_at(pos)
            if behind and behind.side != actor.side and behind.is_alive:
                total += battle.apply_attack_damage(unit_id, behind.unit_id, splash_damage)
                affected.append(behind.unit_id)
            row += direction
        return _result(unit_id, target.unit_id, total, affected)
    return handler


def create_el_primo_super(damage: int = 55):
    if damage < 0: raise ValueError("Урон не может быть отрицательным.")
    def handler(battle, unit_id, target_id):
        actor = battle.get_unit(unit_id)
        enemies = _enemies(battle, actor)
        target = next((u for u in enemies if u.unit_id == target_id), None) if target_id is not None else (random.choice(enemies) if enemies else None)
        if target is None: raise ValueError("Нет живых противников.")
        destination = _nearest_free(battle, target)
        movement = _movement(battle, unit_id, destination) if destination else None
        actual = battle.apply_attack_damage(unit_id, target.unit_id, damage)
        return _result(unit_id, target.unit_id, actual, [target.unit_id], [movement] if movement else [])
    return handler


def create_piper_super(damage: int = 55):
    if damage < 0: raise ValueError("Урон не может быть отрицательным.")
    def handler(battle, unit_id, target_id):
        actor = battle.get_unit(unit_id)
        old_position = actor.position
        enemies = _enemies(battle, actor)
        if not enemies: raise ValueError("Нет живых противников.")
        # Урон определяется по ближайшему врагу у исходной позиции, до перемещения.
        target = min(enemies, key=lambda u: (abs(get_row(u.position)-get_row(old_position)) + abs(get_column(u.position)-get_column(old_position)), u.position))
        candidates = [p for p in range(1, 26) if battle.get_unit_at(p) is None or p == old_position]
        if target_id is not None:
            destination = int(target_id)
            if destination not in candidates: raise ValueError("Выбранная клетка занята или недоступна.")
        else:
            living = [u for u in enemies if u.is_alive]
            move_candidates = [p for p in candidates if p != old_position] or candidates
            destination = max(move_candidates, key=lambda p: (min((abs(get_row(e.position)-get_row(p))+abs(get_column(e.position)-get_column(p)) for e in living), default=99), -p))
        # Сначала фиксируем выбранную цель по исходной позиции, затем перемещаемся,
        # и только после этого применяем уже определённый урон.
        move = _movement(battle, unit_id, destination)
        actual = battle.apply_attack_damage(unit_id, target.unit_id, damage)
        return _result(unit_id, target.unit_id, actual, [target.unit_id], [move] if move else [])
    return handler


def create_poco_super(heal_amount: int = 95):
    negative = {"poison", "stun", "burn", "slow", "weakness", "silence", "blind", "freeze", "bleed", "damage_taken_up"}
    def handler(battle, unit_id, target_id):
        actor = battle.get_unit(unit_id)
        healed = 0; affected = []
        for ally in battle.get_alive_units(actor.side):
            healed += battle.heal(ally.unit_id, heal_amount)
            for key in list(ally.effects):
                if key in negative or ally.effects[key].name in negative:
                    del ally.effects[key]
            affected.append(ally.unit_id)
        return _result(unit_id, None, -healed, affected)
    return handler


def create_mortis_super(damage: int = 40):
    def handler(battle, unit_id, target_id):
        actor = battle.get_unit(unit_id); enemies = _enemies(battle, actor)
        target = next((u for u in enemies if u.unit_id == target_id), None) if target_id is not None else (random.choice(enemies) if enemies else None)
        if target is None: raise ValueError("Нет живых противников.")
        col = get_column(target.position)
        line = [u for u in enemies if get_column(u.position) == col]
        total = 0; affected=[]
        for enemy in line:
            total += battle.apply_attack_damage(unit_id, enemy.unit_id, damage)
            affected.append(enemy.unit_id)
        healed = battle.heal(unit_id, total * 40 // 100)
        return _result(unit_id, target.unit_id, total, affected)
    return handler


def create_dynamike_super():
    def handler(battle, unit_id, target_id):
        battle.delayed_events.append({"kind":"dynamike_bomb", "source_id":unit_id, "side":battle.get_unit(unit_id).side, "remaining_rounds":2, "total_rounds":3, "skip_first_tick":True})
        return _result(unit_id, None, 0, [unit_id])
    return handler


def create_eve_super():
    def handler(battle, unit_id, target_id):
        actor = battle.get_unit(unit_id)
        pos = _nearest_free(battle, actor)
        if pos is None: raise ValueError("Нет свободной клетки для яйца.")
        egg_id = max(battle.units, default=0) + 1
        egg = BattleUnit(egg_id, "Яйцо Евы", actor.side, pos, 65, 0, is_summon=True)
        battle.add_unit(egg)
        battle.delayed_events.append({"kind":"eve_egg", "source_id":unit_id, "summon_id":egg_id, "side":actor.side, "remaining_rounds":2, "total_rounds":3, "skip_first_tick":True})
        return _result(unit_id, egg_id, 0, [egg_id])
    return handler



def create_frank_super(damage: int = 85, stun_duration: int = 2):
    def handler(battle, unit_id, target_id):
        actor = battle.get_unit(unit_id)
        enemies = _enemies(battle, actor)

        if not enemies:
            raise ValueError("Нет живых противников.")

        # Случайно выбираем одну из колонок, в которых есть враги.
        occupied_columns = sorted({
            get_column(unit.position)
            for unit in enemies
        })
        selected_column = random.choice(occupied_columns)

        # Находим переднего врага в выбранной колонке.
        column_enemies = [
            unit for unit in enemies
            if get_column(unit.position) == selected_column
        ]

        if actor.side == "player":
            target = max(column_enemies, key=lambda u: get_row(u.position))
        else:
            target = min(column_enemies, key=lambda u: get_row(u.position))

        battle.delayed_events.append({
            "kind": "frank_charge",
            "source_id": unit_id,
            "target_id": target.unit_id,
            "side": actor.side,
            "remaining_rounds": 2,
            "total_rounds": 3,
            "skip_first_tick": True,
            "damage": damage,
            "stun_duration": stun_duration
        })

        return _result(unit_id, target.unit_id, 0, [target.unit_id])

    return handler


def create_tick_super():
    def handler(battle, unit_id, target_id):
        actor = battle.get_unit(unit_id)
        pos = _nearest_free(battle, actor)

        if pos is None:
            raise ValueError("Нет свободной клетки для головы Тика.")

        head_id = max(battle.units, default=0) + 1
        head = BattleUnit(
            head_id, "Голова Тика", actor.side, pos, 65, 0,
            is_summon=True
        )
        battle.add_unit(head)

        battle.delayed_events.append({
            "kind": "tick_head",
            "source_id": unit_id,
            "summon_id": head_id,
            "side": actor.side,
            "remaining_rounds": 1,
            "total_rounds": 2,
            "skip_first_tick": True,
            "damage": 65
        })

        return _result(unit_id, head_id, 0, [head_id])

    return handler

def advance_delayed_events(battle, basic_only=False, side=None):
    """Продвигает только таймеры указанной стороны; basic_only — только базовые зарядки."""
    remaining = []
    resolved = []

    for event in battle.delayed_events:
        is_basic = event.get("kind", "").endswith("_basic_charge") or event.get("kind") in {"frank_holiday_basic_charge", "snowman_tick_basic_charge"}

        event_source = battle.get_unit(event.get("source_id"))
        event_side = event.get("side") or (
            event_source.side if event_source is not None else "player"
        )
        if side is not None and event_side != side:
            remaining.append(event)
            continue

        if basic_only and not is_basic:
            remaining.append(event)
            continue

        kind = event["kind"]

        # Оглушение ставит уже идущую зарядку на паузу ровно на один
        # собственный ход владельца. Не уменьшаем таймер в этот проход.
        if event.get("pause_next_tick"):
            event["pause_next_tick"] = False
            remaining.append(event)
            continue

        # Зарядка начинается в момент действия бойца. Первый проход
        # обработчика может приходиться на ту же фазу, поэтому не
        # уменьшаем таймер и не разрешаем выстрелить в этот первый тик.
        if event.get("skip_first_tick"):
            event["skip_first_tick"] = False
            remaining.append(event)
            continue

        event["remaining_rounds"] -= 1

        if event["remaining_rounds"] > 0:
            remaining.append(event)
            continue

        source = battle.get_unit(event.get("source_id"))
        event_side = event.get("side") or (
            source.side if source is not None else "player"
        )
        enemy_side = "enemy" if event_side == "player" else "player"

        # Заряжаемые атаки прерываются, если их владелец побеждён.
        if (
            kind.endswith("_basic_charge")
            or kind in {
                "robot_boss_rockets_charge",
                "kaiju_jump_charge",
                "kaiju_bite_charge",
                "robot_shooter2_charge", "lou_ice_block_charge",
                "frank_holiday_basic_charge", "snowman_tick_basic_charge",
            }
        ) and (source is None or not source.is_alive):
            continue

        affected = []
        total = 0
        target = battle.get_unit(event.get("target_id"))

        if kind == "frank_holiday_basic_charge":
            if target is not None and target.is_alive and target.side == enemy_side:
                dealt = battle.apply_attack_damage(source.unit_id, target.unit_id, 60)
                total += dealt
                if dealt > 0:
                    affected.append(target.unit_id)
                allies = battle.get_alive_units(event_side)
                if dealt > 0 and allies:
                    ally = random.choice(allies)
                    healed = battle.heal(ally.unit_id, dealt // 2)
                    event["description"] = f"Ёлкопад: {target.fighter_name} получил {dealt} урона; {ally.fighter_name} восстановил {healed} HP"

        elif kind == "snowman_tick_basic_charge":
            for _ in range(3):
                enemies = list(battle.get_alive_units(enemy_side))
                if not enemies:
                    break
                snow_target = random.choice(enemies)
                dealt = battle.apply_attack_damage(source.unit_id, snow_target.unit_id, 8)
                total += dealt
                if dealt > 0 and snow_target.unit_id not in affected:
                    affected.append(snow_target.unit_id)
                if snow_target.is_alive and random.random() < 0.5:
                    from game.new_fighters import _freeze
                    _freeze(battle, source, snow_target, 1)
            event["description"] = "Снежкопад: три снежка обрушились на врагов"

        elif kind == "lou_cactus":
            for enemy in list(battle.get_alive_units(enemy_side)):
                dealt = (
                    battle.apply_attack_damage(source.unit_id, enemy.unit_id, 4)
                    if source is not None and source.is_alive
                    else battle.apply_damage(enemy.unit_id, 4)
                )
                total += dealt
                if dealt > 0:
                    affected.append(enemy.unit_id)
            resolved.append({
                "unit_id": event["source_id"], "kind": "attack",
                "target_id": event.get("target_id"), "damage": total,
                "affected_target_ids": affected,
                "description": f"Кактус взорвался: всем врагам нанесено до 4 урона",
            })

        if kind == "lou_ice_block_charge":
            ally = battle.get_unit(event.get("target_id"))
            if ally is not None and ally.is_alive and ally.side == event_side:
                battle.apply_stun(ally.unit_id, 1, source_id=source.unit_id)
                ally.effects["lou_ice_block_shield"] = Effect("percent_shield", 1, 100, source.unit_id, True, skip_first_tick=True)
                resolved.append({"unit_id": event["source_id"], "kind": "defensive", "target_id": ally.unit_id, "damage": 0, "affected_target_ids": [ally.unit_id], "charge_name": "Ледышки"})

        elif kind == "dynamike_basic_charge":
            enemies = list(battle.get_alive_units(enemy_side))
            if target is not None and target.is_alive and target in enemies:
                total += battle.apply_attack_damage(source.unit_id, target.unit_id, 48)
                affected.append(target.unit_id)
            for enemy in enemies:
                if target is not None and enemy.unit_id == target.unit_id:
                    continue
                dealt = battle.apply_attack_damage(source.unit_id, enemy.unit_id, 20)
                total += dealt
                if dealt > 0:
                    affected.append(enemy.unit_id)

        elif kind == "frank_basic_charge":
            if target is not None and target.is_alive and target.side == enemy_side:
                dealt = battle.apply_attack_damage(source.unit_id, target.unit_id, 50)
                total += dealt
                if dealt > 0:
                    affected.append(target.unit_id)
                if target.is_alive and random.random() < 0.25:
                    battle.apply_stun(target.unit_id, 1)

        elif kind == "tick_basic_charge":
            if target is not None and target.is_alive and target.side == enemy_side:
                for _ in range(3):
                    if not target.is_alive:
                        break
                    dealt = battle.apply_attack_damage(source.unit_id, target.unit_id, 14)
                    total += dealt
                    if dealt > 0 and target.unit_id not in affected:
                        affected.append(target.unit_id)

        elif kind == "dynamike_bomb":
            for enemy in list(battle.get_alive_units(enemy_side)):
                if source and source.is_alive:
                    battle.apply_attack_damage(source.unit_id, enemy.unit_id, 90)
                else:
                    battle.apply_damage(enemy.unit_id, 90)

        elif kind == "eve_egg":
            egg = battle.get_unit(event["summon_id"])
            if egg and egg.is_alive:
                for enemy in list(battle.get_alive_units(enemy_side)):
                    if source and source.is_alive:
                        battle.apply_attack_damage(source.unit_id, enemy.unit_id, 55)
                    else:
                        battle.apply_damage(enemy.unit_id, 55)
                    if enemy.is_alive:
                        battle.apply_poison(enemy.unit_id, 3, 12)
                egg.current_health = 0
                egg.is_alive = False

        elif kind == "frank_charge":
            target = battle.get_unit(event["target_id"])
            if target and target.is_alive:
                if source and source.is_alive:
                    battle.apply_attack_damage(source.unit_id, target.unit_id, event["damage"])
                else:
                    battle.apply_damage(target.unit_id, event["damage"])

                if target.is_alive:
                    battle.apply_stun(target.unit_id, event["stun_duration"])

                col = get_column(target.position)
                row = get_row(target.position) + (-1 if event_side == "player" else 1)

                while 0 <= row < 5:
                    behind = battle.get_unit_at(row * 5 + col + 1)
                    if behind and behind.side == enemy_side:
                        if source and source.is_alive:
                            battle.apply_attack_damage(source.unit_id, behind.unit_id, event["damage"])
                        else:
                            battle.apply_damage(behind.unit_id, event["damage"])
                        if behind.is_alive:
                            battle.apply_stun(behind.unit_id, event["stun_duration"])
                    row += -1 if event_side == "player" else 1

        elif kind == "tick_head":
            head = battle.get_unit(event["summon_id"])
            if head and head.is_alive:
                enemies = battle.get_alive_units(enemy_side)
                if enemies:
                    target = min(
                        enemies,
                        key=lambda u: (
                            abs(get_row(u.position) - get_row(head.position))
                            + abs(get_column(u.position) - get_column(head.position)),
                            u.position,
                        ),
                    )
                    battle.apply_attack_damage(head.unit_id, target.unit_id, event["damage"])
                head.current_health = 0
                head.is_alive = False

        elif kind == "robot_shooter2_charge":
            if target is not None and target.is_alive and target.side == enemy_side and source is not None and source.is_alive:
                line_targets = resolve_attack_targets(battle, source, target, "normal")
                actual_target = line_targets[0] if line_targets else None
                if actual_target is not None:
                    source_row, source_col = get_row(source.position), get_column(source.position)
                    target_row, target_col = get_row(actual_target.position), get_column(actual_target.position)
                    distance = abs(source_row - target_row) + abs(source_col - target_col)
                    damage = source.attack * (100 + 50 * distance) // 100
                    dealt = battle.apply_attack_damage(source.unit_id, actual_target.unit_id, damage)
                    total += dealt
                    if dealt > 0:
                        affected.append(actual_target.unit_id)

        elif kind == "robot_boss_rockets_charge":
            for fighter in list(battle.get_alive_units("player")):
                if fighter.is_summon:
                    continue
                dealt = battle.apply_attack_damage(source.unit_id, fighter.unit_id, 28)
                total += dealt
                if dealt > 0:
                    affected.append(fighter.unit_id)

        elif kind == "kaiju_jump_charge":
            for fighter in list(battle.get_alive_units("player")):
                if fighter.is_summon:
                    continue
                dealt = battle.apply_attack_damage(source.unit_id, fighter.unit_id, 45)
                total += dealt
                if dealt > 0:
                    affected.append(fighter.unit_id)
                if fighter.is_alive and random.random() < 0.65:
                    battle.apply_stun(fighter.unit_id, 1)

        elif kind == "kaiju_bite_charge":
            if target is not None and target.is_alive and target.side == "player" and not target.is_summon:
                dealt = battle.apply_attack_damage(source.unit_id, target.unit_id, 65)
                total += dealt
                if dealt > 0:
                    affected.append(target.unit_id)
                    battle.heal(source.unit_id, dealt * 15 // 100)

        if is_basic:
            if total > 0 and source and source.is_alive:
                battle.charge_super(source.unit_id)
            resolved.append({
                "unit_id": event["source_id"],
                "kind": "attack",
                "target_id": event.get("target_id"),
                "damage": total,
                "affected_target_ids": affected,
                "charge_name": {"frank_holiday_basic_charge": "Ёлкопад", "snowman_tick_basic_charge": "Снежкопад"}.get(kind, "атаки"),
                "description": event.get("description"),
            })

        elif kind in {
            "robot_boss_rockets_charge",
            "kaiju_jump_charge",
            "kaiju_bite_charge",
        }:
            resolved.append({
                "unit_id": event["source_id"],
                "kind": "ability",
                "target_id": event.get("target_id"),
                "damage": total,
                "affected_target_ids": affected,
            })

    battle.delayed_events = remaining
    battle.check_victory()
    return resolved


def register_core_abilities(executor, damage_values=None):
    values=damage_values or {}
    executor.register_ability("shelly_super", create_shelly_super(int(values.get("shelly_super",70)),int(values.get("shelly_splash",35))))
    executor.register_ability("piper_super", create_piper_super(int(values.get("piper_super",55))))
    executor.register_ability("el_primo_super", create_el_primo_super(int(values.get("el_primo_super",55))))
    executor.register_ability("poco_super", create_poco_super(int(values.get("poco_heal_amount",95))))
    executor.register_ability("dynamike_super", create_dynamike_super())
    executor.register_ability("mortis_super", create_mortis_super(int(values.get("mortis_super",40))))
    executor.register_ability("eve_super", create_eve_super())
    executor.register_ability("frank_super", create_frank_super(int(values.get("frank_super",85)),int(values.get("frank_stun_duration",2))))
    executor.register_ability("tick_super", create_tick_super())
