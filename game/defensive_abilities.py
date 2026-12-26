"""Уникальные защитные способности бойцов кампании."""
from game.action_executor import ActionResult
from game.battle import Effect

NEGATIVE_EFFECTS = {"poison", "stun", "burn", "slow", "weakness", "silence", "blind", "freeze", "bleed", "damage_taken_up"}


def _unit(battle, unit_id):
    unit = battle.get_unit(unit_id)
    if unit is None or not unit.is_alive:
        raise ValueError("Боец не найден или уже побеждён.")
    return unit


def _ally_target(battle, unit_id, target_id):
    actor = _unit(battle, unit_id)
    if target_id is None:
        raise ValueError("Выбери союзника для защитной способности.")
    target = _unit(battle, target_id)
    if target.side != actor.side:
        raise ValueError("Можно выбрать только живого союзника.")
    return actor, target


def _result(unit_id, target_ids=(), damage=0):
    return ActionResult(unit_id=unit_id, kind="defensive", target_id=(target_ids[0] if target_ids else None), damage=damage, affected_target_ids=tuple(target_ids))


def create_defensive_handler(fighter_name):
    def handler(battle, unit_id, target_id):
        actor = _unit(battle, unit_id)
        allies = battle.get_alive_units(actor.side)
        enemies = battle.get_alive_units("enemy" if actor.side == "player" else "player")
        skin = actor.skin_name

        # Авторские Z-способности скинов. Суперспособность бойца при этом не меняется.
        if skin == "Бандитка Шелли":
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["next_attack_damage_boost"] = Effect("next_attack_damage_boost", 99, 20, actor.unit_id, False)
            return _result(unit_id, [target.unit_id])

        if skin == "Розовая Пайпер":
            _, target = _ally_target(battle, unit_id, target_id)
            healed = battle.heal(target.unit_id, 20)
            removed = []
            for key in list(target.effects):
                if key in NEGATIVE_EFFECTS or target.effects[key].name in NEGATIVE_EFFECTS:
                    removed.append(key)
                    del target.effects[key]
            return _result(unit_id, [target.unit_id], -healed)

        if skin in {"Вампримо", "Вампир Эль Примо"}:
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["damage_reflect"] = Effect("damage_reflect", 2, 18, actor.unit_id, True)
            return _result(unit_id, [target.unit_id])

        if skin == "Фантом Поко":
            _, target = _ally_target(battle, unit_id, target_id)
            healed = battle.heal(target.unit_id, 25)
            target.effects["damage_reflect"] = Effect("damage_reflect", 2, 18, actor.unit_id, True)
            return _result(unit_id, [target.unit_id], -healed)

        if skin == "Взрывной волшебник Диномайк":
            _, target = _ally_target(battle, unit_id, target_id)
            actor.effects["skin_charge_dynamike"] = Effect(
                "skin_charge_dynamike", 2, target.unit_id, actor.unit_id, True
            )
            return _result(unit_id, [target.unit_id])

        if skin == "Театральный Мортис":
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["dodge_chance"] = Effect("dodge_chance", 2, 30, actor.unit_id, True)
            return _result(unit_id, [target.unit_id])

        if skin == "Яблочная Ева":
            affected = []
            total_healed = 0
            import random
            for ally in allies:
                amount = 10 if random.random() < 0.20 else 20
                healed = battle.heal(ally.unit_id, amount)
                total_healed += healed
                affected.append(ally.unit_id)
            return _result(unit_id, affected, -total_healed)

        if skin == "Пляжный Фрэнк":
            _, target = _ally_target(battle, unit_id, target_id)
            healed = battle.heal(target.unit_id, actor.current_health * 30 // 100)
            import random
            if random.random() < 0.30:
                battle.apply_stun(target.unit_id, 1)
            return _result(unit_id, [target.unit_id], -healed)

        if skin == "Яичный Тик":
            _, target = _ally_target(battle, unit_id, target_id)
            healed = battle.heal(target.unit_id, 42)
            target.effects["damage_boost"] = Effect("damage_boost", 3, 15, actor.unit_id, True)
            return _result(unit_id, [target.unit_id], -healed)

        if skin == "Звёздная Шелли":
            _, target = _ally_target(battle, unit_id, target_id)
            battle._apply_effect(target.unit_id, Effect(
                "flat_shield", 99, 13, actor.unit_id, True, max_power=13
            ))
            return _result(unit_id, [target.unit_id])

        if skin == "Эль Рудо Примо":
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["rudo_counterattack"] = Effect(
                "rudo_counterattack", 2, 50, actor.unit_id, True
            )
            return _result(unit_id, [target.unit_id])

        if skin == "Поко Старр":
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["percent_shield"] = Effect(
                "percent_shield", 1, 60, actor.unit_id, True
            )
            target.effects["weakness"] = Effect(
                "weakness", 1, 60, actor.unit_id, True
            )
            return _result(unit_id, [target.unit_id])

        if fighter_name == "Шелли":
            _, target = _ally_target(battle, unit_id, target_id)
            healed = battle.heal(target.unit_id, 25)
            return _result(unit_id, [target.unit_id], -healed)

        if fighter_name == "Поко":
            affected = []
            total_healed = 0
            for ally in allies:
                total_healed += battle.heal(ally.unit_id, 14)
                affected.append(ally.unit_id)
            return _result(unit_id, affected, -total_healed)

        if fighter_name == "Динамайк":
            _, target = _ally_target(battle, unit_id, target_id)
            damage_total = battle.apply_damage(target.unit_id, 30)
            affected = [target.unit_id]
            for enemy in list(enemies):
                damage_total += battle.apply_damage(enemy.unit_id, 25)
                affected.append(enemy.unit_id)
            return _result(unit_id, affected, damage_total)

        if fighter_name == "Эль Примо":
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["damage_intercept"] = Effect("damage_intercept", 2, 30, actor.unit_id, True)
            return _result(unit_id, [target.unit_id])

        if fighter_name == "Пайпер":
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["damage_vampirism"] = Effect("damage_vampirism", 2, 25, actor.unit_id, True)
            return _result(unit_id, [target.unit_id])

        if fighter_name == "Мортис":
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["damage_vampirism"] = Effect("damage_vampirism", 2, 35, actor.unit_id, True)
            return _result(unit_id, [target.unit_id])

        if fighter_name == "Ева":
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["venom_guard"] = Effect("venom_guard", 3, 12, actor.unit_id, True)
            return _result(unit_id, [target.unit_id])

        if fighter_name == "Фрэнк":
            _, target = _ally_target(battle, unit_id, target_id)
            for key in list(target.effects):
                if target.effects[key].name in NEGATIVE_EFFECTS or key in NEGATIVE_EFFECTS:
                    del target.effects[key]
            target.effects["negative_immunity"] = Effect("negative_immunity", 2, 0, actor.unit_id, True)
            return _result(unit_id, [target.unit_id])

        if fighter_name == "Тик":
            _, target = _ally_target(battle, unit_id, target_id)
            target.effects["percent_shield"] = Effect("percent_shield", 1, 75, actor.unit_id, True)
            target.effects["damage_reflect"] = Effect("damage_reflect", 1, 15, actor.unit_id, True)
            return _result(unit_id, [target.unit_id])

        raise ValueError("Защитная способность этого бойца не найдена.")
    return handler


def register_defensive_abilities(executor):
    for name in ("Шелли", "Пайпер", "Эль Примо", "Поко", "Динамайк", "Мортис", "Ева", "Фрэнк", "Тик"):
        executor.register_defensive(name, create_defensive_handler(name))
