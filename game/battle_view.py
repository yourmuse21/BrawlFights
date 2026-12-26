"""Текстовое представление поля боя 5×5 для Telegram-интерфейса."""
from __future__ import annotations
from game.battle import Battle
from interface.premium_emoji import emoji, fighter_emoji


def _unit_emoji(unit) -> str:
    # Портрет скина имеет приоритет над базовым портретом бойца.
    if unit.fighter_name == "Тик" and any(e.name == "skin_charge_dynamike" for e in unit.effects.values()):
        return fighter_emoji(unit.fighter_name, "👤", "Без головы")
    return fighter_emoji(unit.fighter_name, "👤", getattr(unit, "skin_name", None))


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
            skin = f" · {unit.skin_name}" if side == "player" and unit.skin_name != "default" else ""
            shield_parts = []
            for effect in unit.effects.values():
                if effect.name == "flat_shield" and effect.power > 0:
                    maximum = effect.max_power if effect.max_power is not None else effect.power
                    shield_parts.append(f"{emoji('shield', '🛡️')}({effect.power}/{maximum})")
                elif effect.name == "percent_shield":
                    shield_parts.append(f"{emoji('shield', '🛡️')} −{effect.power}%")
            state_parts = []
            defaults = {"vince_moths":0,"volt_level":1,"white_clouds":0,"chester_bells":1}
            for key, default in defaults.items():
                if unit.fighter_name == {"vince_moths":"Винс","volt_level":"Вольт","white_clouds":"Вайт","chester_bells":"Честер"}[key]:
                    state = unit.effects.get(key)
                    value = state.power if state else default
                    state_parts.append(f"{emoji('volt_level', '✦')} {value}" if key == "volt_level" else (f"({value}/3)" if key == "white_clouds" else f"({value})"))
            freeze = unit.effects.get("lou_freeze_points")
            if freeze and freeze.power: state_parts.append(f"{emoji('freeze', '❄️')} ({freeze.power}/8)")
            state_text = " " + " ".join(state_parts) if state_parts else ""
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
