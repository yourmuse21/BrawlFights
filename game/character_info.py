"""Текстовые названия способностей бойцов и их обликов.

Боевые обработчики находятся в game.abilities и game.skin_abilities.
Этот модуль содержит только метаданные для интерфейса.
"""

SKIN_NAMES = {
    "Шелли": "Бандитка Шелли",
    "Пайпер": "Розовая Пайпер",
    "Эль Примо": "Вампир Эль Примо",
    "Поко": "Фантом Поко",
    "Динамайк": "Взрывной волшебник Динамайк",
    "Мортис": "Театральный Мортис",
    "Ева": "Яблочная Ева",
    "Фрэнк": "Пляжный Фрэнк",
    "Тик": "Яичный Тик",
}

# Названия для кнопок и карточек. Числовые параметры боевых способностей
# задаются исключительно в соответствующих игровых обработчиках.
PLAYER_ABILITIES = {
    "Шелли": {"attack_name": "Дробовик", "defense_name": "Отступление"},
    "Эль Примо": {"attack_name": "Кулаки", "defense_name": "Захват"},
    "Пайпер": {"attack_name": "Снайперский выстрел", "defense_name": "Лечение"},
    "Поко": {"attack_name": "Музыкальная атака", "defense_name": "Поддержка"},
    "Динамайк": {"attack_name": "Динамит", "defense_name": "Прыжок"},
    "Мортис": {"attack_name": "Лопата", "defense_name": "Рывок"},
    "Ева": {"attack_name": "Яйца", "defense_name": "Выводок"},
    "Фрэнк": {"attack_name": "Молот", "defense_name": "Ударная волна"},
    "Тик": {"attack_name": "Мины", "defense_name": "Мина-голова"},
}

SKIN_ABILITIES = {
    "Бандитка Шелли": {"attack_name": "Разбойный выстрел", "defense_name": "Дымовая завеса"},
    "Розовая Пайпер": {"attack_name": "Розовый выстрел", "defense_name": "Лечение"},
    "Вампир Эль Примо": {"attack_name": "Вампирский удар", "defense_name": "Вампирский захват"},
    "Фантом Поко": {"attack_name": "Призрачная мелодия", "defense_name": "Призрачное исцеление"},
    "Взрывной волшебник Динамайк": {"attack_name": "Магический взрыв", "defense_name": "Волшебный прыжок"},
    "Театральный Мортис": {"attack_name": "Сценический выпад", "defense_name": "Тёмный занавес"},
    "Яблочная Ева": {"attack_name": "Яблочный залп", "defense_name": "Выводок"},
    "Пляжный Фрэнк": {"attack_name": "Пляжный удар", "defense_name": "Прилив"},
    "Яичный Тик": {"attack_name": "Яичный залп", "defense_name": "Яичная мина"},
}

ENEMY_ABILITIES = {}

def ability_lines(fighter_name, base_attack, level=1, enemy=False, skin_name=None):
    """Возвращает компактное описание A/Z для карточки бойца."""
    if enemy:
        data = ENEMY_ABILITIES.get(fighter_name, {})
    else:
        data = SKIN_ABILITIES.get(skin_name, {}) if skin_name and skin_name != "default" else {}
        if not data:
            data = PLAYER_ABILITIES.get(fighter_name, {})
    attack_name = data.get("attack_name", "Атака")
    defense_name = data.get("defense_name", "Защитная способность")
    return [
        f"⚔️ A: {attack_name}",
        f"🛡 Z: {defense_name}",
    ]
