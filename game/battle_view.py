"""Текстовое представление поля боя 5×5 для Telegram-интерфейса."""
from __future__ import annotations
from game.battle import Battle
from interface.premium_emoji import emoji, fighter_emoji
from game.effect_display import format_effect_status


def _unit_emoji(unit) -> str:
    # Портрет скина имеет приоритет над базовым портретом бойца.
    if unit.fighter_name == "Тик" and any(e.name == "skin_charge_dynamike" for e in unit.effects.values()):
        return fighter_emoji(unit.fighter_name, "👤", "Без головы")
    return fighter_emoji(unit.fighter_name, "👤", getattr(unit, "skin_name", None))


def format_unit_state(unit) -> str:
    """Короткие постоянные счётчики бойца для строки рядом с его именем."""
    if unit.fighter_name == "Вайт":
        clouds = unit.effects.get("white_clouds")
        count = clouds.power if clouds is not None else 0
        return f" ☁️ ({count}/3) {emoji('reflect', '↩️')} (28)"
    if unit.fighter_name == "Винс":
        moths = unit.effects.get("vince_moths")
        count = moths.power if moths is not None else 0
        return f" 🦋 ({count})"
    if unit.fighter_name == "Вольт":
        level = unit.effects.get("volt_level")
        value = level.power if level is not None else 1
        return f" {emoji('volt_level', '⭐')} ({value})"
    if unit.fighter_name == "Честер":
        bells = unit.effects.get("chester_bells")
        value = bells.power if bells is not None else 1
        return f" 🔔 ({value})"
    return ""


def format_battle_board(battle: Battle) -> str:
    """Рисует поле значками персонажей; пустые клетки — специальным emoji, если задан."""
    units = battle.get_alive_units("player") + battle.get_alive_units("enemy")
    cells: dict[int, str] = {}
    legend: list[str] = []
    for side, prefix in (("player", "P"), ("enemy", "E")):
        side_units = sorted((u for u in units if u.side == side), key=lambda u: (u.position, u.unit_id))
        for index, unit in enumerate(side_units, start=1):
            portrait = "☃️" if unit.fighter_name == "Снежная турель" else _unit_emoji(unit)
            marker = f"{prefix}{index}"
            skin = (
                f" · {unit.skin_name}"
                if unit.skin_name != "default"
                and (side == "player" or getattr(battle, "is_pvp", False))
                else ""
            )
            shield_parts = []
            for effect in unit.effects.values():
                if effect.name == "flat_shield" and effect.power > 0:
                    maximum = effect.max_power if effect.max_power is not None else effect.power
                    shield_parts.append(f"{emoji('shield', '🛡️')}({effect.power}/{maximum})")
                elif effect.name == "percent_shield":
                    shield_parts.append(f"{emoji('shield', '🛡️')} −{effect.power}%")
            state_text = format_unit_state(unit)
            stun = unit.effects.get("stun")
            if stun is not None:
                stun_status = format_effect_status(stun)
                if stun_status:
                    state_text += f" {stun_status} · оглушена"
            cactus_events = [
                event for event in battle.delayed_events
                if event.get("kind") == "lou_cactus" and event.get("target_id") == unit.unit_id
            ]
            if cactus_events:
                state_text += " " + " ".join(
                    f"{emoji('lou_cactus', '🌵')} ({max(0, int(event.get('remaining_rounds', 0)))})"
                    for event in cactus_events
                )
            freeze = unit.effects.get("freeze_points") or unit.effects.get("lou_freeze_points")
            if freeze and freeze.power:
                state_text += f" {emoji('freeze', '❄️')} ({freeze.power}/8)"
            shield_text = f" · {' '.join(shield_parts)}" if shield_parts else ""
            legend.append(f"{marker} — {portrait} {unit.fighter_name}{state_text}{skin}{shield_text}")
            for cell in unit.occupied_positions:
                if cell in cells:
                    raise ValueError(f"Клетка {cell} занята несколькими сущностями.")
                cells[cell] = portrait
    empty = emoji("empty_cell", "⬜")
    # Telegram uses a proportional font for normal message text. EM SPACE gives
    # the numeric header the same visual column width as the custom-emoji cells.
    em_space = "\u2003"

    # Расстояние между цифрами под ширину пяти клеток.
    column_gap = "\u2003" * 4
    column_start = "\u2003" * 3

    lines = [
        "ПОЛЕ БОЯ 5×5",
        column_start + column_gap.join("12345"),
    ]
    for row in range(5):
        rendered = []
        for column in range(5):
            position = row * 5 + column + 1
            rendered.append(cells.get(position, empty))
        lines.append(f"{row + 1}{em_space}" + em_space.join(rendered))
    if legend:
        lines.append("Обозначения: " + "; ".join(legend))
    else:
        lines.append("На поле никого нет.")
    return "\n".join(lines)
