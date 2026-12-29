from interface.premium_emoji import emoji

def _duration(effect):
    return _duration_value(effect.duration)

def _duration_value(value):
    n = int(value)
    unit = "ход" if n % 10 == 1 and n % 100 != 11 else ("хода" if n % 10 in (2,3,4) and n % 100 not in (12,13,14) else "ходов")
    return f"{n} {unit}"

def format_effect_status(effect, duration_override: int | None = None) -> str | None:
    name, power = effect.name, effect.power
    icons = {
        "damage_boost": ("damage_boost", "⚔️"), "weakness": ("damage_reduction", "🔻"),
        "dodge_chance": ("dodge", "💨"), "interference": ("dodge", "⚡"),
        "damage_taken_up": ("vulnerability", "🎯"), "percent_shield": ("shield", "🛡"),
        "flat_shield": ("shield", "🛡"), "icy_shield": ("shield", "🛡"),
        "poison": ("poison", "☠️"), "byron_poison": ("poison", "☠️"), "beach_byron_poison": ("poison", "☠️"), "byron_heal": ("heal", "💚"), "white_regen": ("heal", "💚"), "nadjiya_poison": ("poison", "☠️"), "chester_poison": ("poison", "☠️"), "freeze_points": ("freeze", "❄️"), "vince_mark": ("vince_mark", "🎯"), "chester_flat_damage": ("damage_boost", "💥"), "stun": ("stun", "💫"),
        "nadjiya_cold_blood": ("damage_reduction", "🔻"),
        "nadjiya_snake_damage_boost": ("damage_boost", "⚔️"),
        "nadjiya_next_damage": ("damage_boost", "❄️"),
        "damage_intercept": ("damage_intercept", "🛡"), "damage_vampirism": ("vampirism", "❤️"),
        "venom_guard": ("venom_shield", "🛡"), "damage_reflect": ("reflect", "↩️"), "volt_delayed_strike": ("volt_level", "⚡"), "volt_bodyguard": ("damage_intercept", "🛡"),
        "rudo_counterattack": ("reflect", "👊"),
        "negative_immunity": ("negative_immunity", "✨"), "silence": ("silence", "🚫"),
    }
    if name not in icons: return None
    key, fallback = icons[name]
    details = {"damage_boost":f"+{power}%", "weakness":f"−{power}%", "dodge_chance":f"{power}%", "interference":f"{power}%", "damage_taken_up":f"+{power}%", "percent_shield":f"−{power}%", "poison":f"({power})", "byron_poison":f"урон ({power})", "beach_byron_poison":f"урон ({power})", "byron_heal":f"+{power} HP", "white_regen":f"+{power} HP", "nadjiya_poison":f"урон ({power})", "chester_poison":f"урон ({power})", "freeze_points":f"({power}/8)", "vince_mark":f"+{power}%", "chester_flat_damage":f"+{power} урона", "damage_intercept":f"{power}%", "damage_vampirism":f"{power}%", "damage_reflect":f"{power}", "rudo_counterattack":f"{power}%", "nadjiya_next_damage":f"+{power} урона", "volt_delayed_strike":f"отложенный урон {power}", "volt_bodyguard":f"{power}% шанс перехвата", "nadjiya_cold_blood":f"−{power}% наносимого урона", "nadjiya_snake_damage_boost":f"+{power} урона"}
    if name in {"flat_shield", "icy_shield"}:
        maximum = effect.max_power if effect.max_power is not None else power
        detail = f"({power}/{maximum})"
    else:
        detail = details.get(name, "")
    status = f"{emoji(key, fallback)}{(' ' + detail) if detail else ''}"
    # У поглощающих щитов нет таймера: их прочность уменьшается
    # отдельно в начале каждой фазы игрока.
    if name in {"freeze_points", "flat_shield", "icy_shield", "nadjiya_next_damage", "nadjiya_snake_damage_boost"}:
        return status
    if name == "stun" and duration_override is not None:
        return f"{status} · {_duration_value(max(1, duration_override))}"
    return f"{status} · {_duration(effect)}"
