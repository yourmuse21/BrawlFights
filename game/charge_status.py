"""Единое отображение многораундовых атак и способностей в бою."""

_DELAYED_EVENT_LABELS = {
    "dynamike_basic_charge": "ЗАРЯДКА АТАКИ",
    "frank_basic_charge": "ЗАРЯДКА АТАКИ",
    "tick_basic_charge": "ЗАРЯДКА АТАКИ",
    "frank_holiday_basic_charge": "ЗАРЯДКА ЁЛКОПАДА",
    "snowman_tick_basic_charge": "ЗАРЯДКА СНЕЖКОПАДА",
    "robot_boss_rockets_charge": "ЗАРЯДКА РАКЕТНОГО ЗАЛПА",
    "kaiju_jump_charge": "ЗАРЯДКА ПРЫЖКА",
    "kaiju_bite_charge": "ЗАРЯДКА УКУСА",
    "robot_shooter2_charge": "ЗАРЯДКА ПРИЦЕЛЬНОЙ АТАКИ",
    "lou_ice_block_charge": "ЗАРЯДКА ЛЕДЫШКИ",
    "frank_charge": "ЗАРЯДКА СУПЕРА",
    "dynamike_bomb": "БОМБА ВЗОРВЁТСЯ",
    "eve_egg": "ЯЙЦО ЕВЫ СРАБОТАЕТ",
    "tick_head": "ГОЛОВА ТИКА АТАКУЕТ",
}


def get_charge_statuses(battle, unit) -> list[str]:
    """Возвращает понятные таймеры зарядки/отложенного действия бойца."""
    statuses: list[str] = []
    for event in battle.delayed_events:
        if event.get("source_id") != unit.unit_id:
            continue
        kind = event.get("kind", "")
        label = _DELAYED_EVENT_LABELS.get(kind)
        if label:
            remaining = max(0, int(event.get("remaining_rounds", 0)))
            if kind.endswith("_basic_charge") or kind in {
                "robot_boss_rockets_charge", "kaiju_jump_charge", "kaiju_bite_charge",
                "robot_shooter2_charge", "frank_charge", "lou_ice_block_charge",
                "frank_holiday_basic_charge", "snowman_tick_basic_charge",
            }:
                total = max(1, int(event.get("total_rounds", 2)))
                # Первый ход уже потрачен на запуск зарядки.
                progress = min(total, max(1, total - remaining))
                statuses.append(f"{label} · {progress}/{total}")
            else:
                total = int(event.get("total_rounds", 0) or 0)
                if total:
                    progress = min(total, max(1, total - remaining))
                    statuses.append(f"{label} · {progress}/{total}")
                else:
                    statuses.append(f"{label} через {remaining} раунд.")

    # Защитная способность Z скина «Взрывной волшебник Диномайк».
    charge = unit.effects.get("skin_charge_dynamike")
    if charge is not None:
        # Пока эффект существует, зарядка ещё не завершена: при duration=1
        # следующий тик завершит её и сразу применит защиту. Не показываем 2/2
        # заранее, чтобы интерфейс не обещал готовую способность до активации.
        progress = 1
        target = battle.get_unit(int(charge.power)) if charge.power else None
        target_text = f" → {target.fighter_name}" if target is not None else ""
        statuses.append(f"ЗАРЯДКА Z · {progress}/2{target_text}")
    return statuses
