"""Авторская конфигурация кампании Brawl Fights.

Координаты врагов задаются как (ряд, клетка), оба значения начинаются с 1.
Там, где точное числовое значение/правило не было найдено в истории,
оно оставлено None или помечено в notes — не подставлять догадки.
"""
from __future__ import annotations


# Точные характеристики роботов из пользовательской спецификации.
# attack_hits = количество отдельных попаданий в рамках одного действия.
ENEMY_STATS = {
    "Робот-боксёр": {"health": 110, "attack": 9, "attack_hits": 2},
    "Робот-боксёр 2": {
        "health": 160, "attack": 12, "attack_hits": 2,
        "abilities": {"Z": "Блок: полностью блокирует входящий урон на 1 ход"},
    },
    "Робот-стрелок": {"health": 80, "attack": 15},
    "Робот-собачка": {
        "health": 100, "attack": 16,
        "abilities": {
            "A": "Стальной рывок: шаг к цели и урон",
            "Z": "Хороший мальчик: союзникам щит 10% на 2 хода",
        },
    },
    "Робот из прошлого": {
        "health": 140, "attack": 10,
        "abilities": {
            "A": "Удар из прошлого: наносит 10 урона + весь урон, накопленный с предыдущей атаки; после нанесения урона запас сбрасывается до 10",
            "Z": "Помехи: 30% шанс промаха врагов",
        },
    },
    "Робот в мусорке": {
        "health": 190, "attack": 18,
        "abilities": {
            "A": "Мусороброс: наносит 18 урона и отравляет цель на 2 хода по 8 урона за ход",
            "Z": "Мерзкая помощь: снижает атаку союзника на 25% и даёт щит 25% на 2 хода",
            "P": "Грязный взрыв: наносит 25 урона всем при смерти",
        },
    },
    "Робот-стрелок 2": {
        "health": 110, "attack": 18,
        "abilities": {
            "A": "Выследить и атаковать: зарядка 2 хода; затем +50% урона за каждую клетку расстояния до выбранной цели",
            "Z": "Вычислить уязвимость: выбирает одного бойца игрока (не робота-противника), который получает +25% входящего урона в течение 2 раундов",
        },
    },
    "Робот-пирог": {
        "health": 105, "attack": 12,
        "abilities": {
            "A": "Лечит себя на 20% нанесённого урона",
            "Z": "Лечит союзника на 35 HP",
        },
    },
    "Робот-босс": {
        "health": 450, "attack": 0,
        "abilities": {
            "A": "Заряжается 2 хода, затем выпускает ракеты по всем бойцам игрока: 28 урона каждому",
            "Z": "Призывает робота-стрелка с 60 HP на случайную свободную клетку рядом с боссом",
            "P": "После смерти босса бой завершается, даже если другие враги живы",
        },
    },
    "Кайдзю": {
        "health": 950, "attack": 0,
        "abilities": {
            "A": "Прыжок: зарядка 3 хода; наносит 45 урона всем бойцам; у каждого бойца отдельно 65% шанс получить оглушение на 1 ход",
            "Z": "Укус: зарядка 2 хода; наносит выбранной цели 65 урона и лечится на 15% нанесённого урона",
            "P": "При достижении 50% здоровья входит в ярость и получает +10% урона",
        },
    },
}


def _enemy(kind: str, *positions: tuple[int, int], **extra):
    stats = dict(ENEMY_STATS.get(kind, {}))
    abilities = dict(stats.pop("abilities", {}))
    abilities.update(extra.pop("abilities", {}))
    result = {"kind": kind, "positions": list(positions), **stats, **extra}
    if abilities:
        result["abilities"] = abilities
    return result


# Награды и составы перенесены из найденных сообщений пользователя.
# Поля, которые не были подтверждены, намеренно отсутствуют.
CAMPAIGN_LEVELS = {
    1: {
        "level": 1, "name": "Впервые в бой", "location": "Обучение Старр",
        "tutorial": True,
        "enemies": [_enemy("Робот-боксёр", (2, 3)), _enemy("Робот-стрелок", (1, 4))],
        "reward": {"coins": 50},
    },
    2: {
        "level": 2, "name": "Защищайся!", "location": "Обучение Старр",
        "tutorial": True,
        "enemies": [_enemy("Робот-боксёр 2", (2, 3))],
        "reward": {"item": "Красные шорты"},
    },
    3: {
        "level": 3, "name": "Время суперобстрела!", "location": "Обучение Старр",
        "tutorial": True,
        "enemies": [_enemy("Робот-стрелок", (1, 2), (1, 4), (2, 2), (2, 4))],
        "super_charge_per_attack": 30,
        "reward": {"item": "Патроны в пыли"},
    },
    4: {
        "level": 4, "name": "Тренировочный час", "location": "Обучение Старр",
        "tutorial": True,
        "enemies": [_enemy("Робот-боксёр 2", (2, 3)), _enemy("Робот-боксёр", (1, 2), (1, 4))],
        "reward": {"coins": 50},
    },
    5: {
        "level": 5, "name": "Знакомая музыка", "location": "Обучение Старр",
        "tutorial": True,
        "enemies": [_enemy("Робот-боксёр 2", (1, 2), (1, 3), (1, 4)), _enemy("Старр Дроп", (2, 3), required=True)],
        "special": ["Старр Дроп обязателен к уничтожению", "После уничтожения Старр Дропа Поко побеждает оставшихся врагов и полностью лечит команду"],
        "reward": {"fighter": "Поко"},
    },
    6: {
        "level": 6, "name": "Сила — в команде", "location": "Центр парка", "tutorial": False,
        "enemies": [_enemy("Робот-боксёр 2", (2, 3)), _enemy("Робот-собачка", (2, 2), (2, 4), first_hp="ниже среднего")],
        "reward": {"item": "Новые струны"},
    },
    7: {
        "level": 7, "name": "Стычка у фонтана", "location": "Центр парка", "tutorial": False,
        "enemies": [_enemy("Робот-собачка", (1, 2)), _enemy("Робот-боксёр", (1, 3)), _enemy("Робот-стрелок", (1, 4))],
        "reward": {"starr_drops": 1},
    },
    8: {
        "level": 8, "name": "Сольный номер", "location": "Центр парка", "tutorial": False,
        "player_restrictions": {"blocked_fighters": ["Шелли"], "allowed_fighters": ["Поко"]},
        "enemies": [_enemy("Робот из прошлого", (2, 3), abilities={"P": "Через 7 ходов исчезает, бой заканчивается"})],
        "special": ["Шелли возвращается на уровне 9"],
        "reward": {"starr_drops": 1},
    },
    9: {
        "level": 9, "name": "Битва рука об руку", "location": "Центр парка", "tutorial": False,
        "enemies": [_enemy("Робот-собачка", (2, 2), (2, 4)), _enemy("Робот-стрелок", (1, 2), (1, 4)), _enemy("Робот-боксёр 2", (1, 3))],
        "reward": {"starr_drops": 1},
    },
    10: {
        "level": 10, "name": "Робо-босс", "location": "Центр парка", "tutorial": False,
        "enemies": [_enemy("Робот-босс", (1, 3))],
        "special": ["Ракеты поражают только бойцов команды игрока; призванные существа и другие объекты не получают урон"],
        "reward": {"starr_drops": 1, "item": "Робо-голова"},
    },
    11: {
        "level": 11, "name": "Временная аномалия", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот из прошлого", dynamic="vertical_mirror_of_player_team")],
        "special": ["После расстановки Шелли/Поко для каждого бойца появляется зеркальный по вертикали робот", "Пример: Шелли (1,1) → робот (5,1); Поко (2,4) → робот (4,4)"],
        "reward": {"item": "Камера", "item_type": "weapon"},
    },
    12: {
        "level": 12, "name": "Боксёрский ринг", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот-боксёр", (1, 1), (1, 5)), _enemy("Робот-боксёр 2", (1, 2), (1, 4))],
        "reward": {"starr_drops": 1},
    },
    13: {
        "level": 13, "name": "Вонючие роботы", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот в мусорке", (2, 2)), _enemy("Робот в мусорке", (2, 4))],
        "reward": None,
    },
    14: {
        "level": 14, "name": "Бродячие собаки", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот в мусорке", (2, 2), (2, 4)), _enemy("Робот-собачка", (2, 1), (2, 5))],
        "reward": None,
    },
    15: {
        "level": 15, "name": "Битва у пекарни", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот-босс", (1, 3)), _enemy("Робот в мусорке", (1, 1), (1, 5))],
        "special": ["Пайпер присоединяется к игроку"],
        "reward": {"fighter": "Пайпер"},
    },
    16: {
        "level": 16, "name": "Снайперская дуэль", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот-стрелок", *((1, c) for c in range(1, 6)))],
        "reward": {"item": "Щит от бака", "item_type": "defense"},
    },
    17: {
        "level": 17, "name": "Восстание машин", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот-стрелок", (1, 1), (1, 3), (1, 5)), _enemy("Робот-стрелок 2", (2, 2), (2, 4), abilities={"A": "Выследить и атаковать: зарядка 2 хода; затем наносит выбранной цели урон с бонусом +50% за каждую клетку расстояния", "Z": "Вычислить уязвимость: выбирает одного бойца игрока (не робота-противника), который получает +25% входящего урона в течение 2 раундов"})],
        "reward": {"starr_drops": 1},
    },
    18: {
        "level": 18, "name": "Элитный отряд", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот-боксёр 2", (1, 1), (1, 3), (1, 5)), _enemy("Робот-стрелок 2", (1, 2), (1, 4))],
        "reward": {"starr_drops": 1},
    },
    19: {
        "level": 19, "name": "Куча хлама", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот в мусорке", (1, 2), (2, 2), (1, 3), (2, 3), (1, 4), (2, 4))],
        "reward": {"starr_drops": 1},
    },
    20: {
        "level": 20, "name": "Временная аномалия 2", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот из прошлого", *((1, c) for c in range(1, 6)))],
        "reward": {"starr_drops": 1},
    },
    21: {
        "level": 21, "name": "Распродажа выпечки", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот-пирог", (1, 2), (1, 4)), _enemy("Робот-боксёр 2", (2, 3)), _enemy("Робот-собачка", (2, 5))],
        "special": ["Робот-пирог: A лечит себя на 20% нанесённого урона", "Z лечит союзника на 35 HP"],
        "reward": {"starr_drops": 1},
    },
    22: {
        "level": 22, "name": "Фестиваль пирогов", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот-пирог", *((1, c) for c in range(1, 6))), _enemy("Робот-собачка", (2, 1), (2, 2), (2, 3))],
        "reward": {"starr_drops": 1},
    },
    23: {
        "level": 23, "name": "Гнилой пирог", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот в мусорке", *((2, c) for c in range(1, 6))), _enemy("Робот-пирог", (1, 2), (1, 4))],
        "reward": {"item": "Рука кайдзю"},
    },
    24: {
        "level": 24, "name": "Босс любит ням-ням", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Робот-босс", (1, 3)), _enemy("Робот-пирог", (1, 2), (1, 4))],
        "reward": {"item": "Пластина кайдзю"},
    },
    25: {
        "level": 25, "name": "Кайдзю наступает!", "location": "Старый город", "tutorial": False,
        "enemies": [_enemy("Кайдзю", (1, 2), (1, 3), (1, 4), (2, 2), (2, 3), (2, 4), occupies_multiple_cells=True)],
        "special": ["Кайдзю занимает клетки 2–4 в обоих верхних рядах", "A — прыжок: зарядка 3 хода, 45 урона всем бойцам и отдельный шанс 65% оглушить каждого на 1 ход", "Z — укус: зарядка 2 хода, 65 урона выбранному бойцу и лечение Кайдзю на 15% фактически нанесённого урона", "P — ярость: при снижении здоровья до 50% получает постоянный бонус +10% к прямому урону"],
        "reward": {"starr_drops": 3},
    },
}


# Общие формулы HP/атаки врагов удалены: каждый робот получает характеристики
# своего типа из ENEMY_STATS. Для наград оставлено прежнее значение по умолчанию.
for _number, _data in CAMPAIGN_LEVELS.items():
    _data.setdefault("reward_coins", 25)


def get_campaign_level(level: int) -> dict | None:
    return CAMPAIGN_LEVELS.get(level)


def get_campaign_levels() -> list[dict]:
    return [CAMPAIGN_LEVELS[level] for level in sorted(CAMPAIGN_LEVELS)]


def is_tutorial_level(level: int) -> bool:
    data = get_campaign_level(level)
    return bool(data and data["tutorial"])


def validate_campaign() -> None:
    if list(sorted(CAMPAIGN_LEVELS)) != list(range(1, 26)):
        raise ValueError("Кампания должна содержать все уровни с 1 по 25.")
    for number, data in CAMPAIGN_LEVELS.items():
        if data["level"] != number or data["tutorial"] != (number <= 5):
            raise ValueError(f"Некорректная конфигурация уровня {number}.")
        groups = data.get("enemies", [])
        if not groups:
            raise ValueError(f"На уровне {number} не задано ни одной группы противников.")
        occupied = set()
        for group in groups:
            if not group.get("kind"):
                raise ValueError(f"На уровне {number} у противника не задан тип.")
            positions = group.get("positions", [])
            dynamic = group.get("dynamic")
            if not positions and not dynamic:
                raise ValueError(f"На уровне {number} у противника не заданы позиции.")
            if positions and dynamic:
                raise ValueError(f"На уровне {number} нельзя одновременно задавать статические и динамические позиции.")
            for row, col in positions:
                # Позиции в кампании локальные: два верхних ряда вражеской
                # половины. При переводе в глобальные координаты прибавляется 3.
                if not (1 <= row <= 2 and 1 <= col <= 5):
                    raise ValueError(f"Некорректная позиция врага на уровне {number}: ({row}, {col}).")
                cell = (row, col)
                if cell in occupied:
                    raise ValueError(f"На уровне {number} несколько противников занимают клетку {cell}.")
                occupied.add(cell)
            if group.get("occupies_multiple_cells") and len(positions) < 2:
                raise ValueError(f"Многоклеточный противник на уровне {number} должен занимать несколько клеток.")
        reward = data.get("reward")
        if reward is not None:
            if reward.get("starr_drops", 0) < 0 or reward.get("coins", 0) < 0:
                raise ValueError(f"На уровне {number} указана отрицательная награда.")
            if reward.get("item_type") not in (None, "weapon", "defense"):
                raise ValueError(f"На уровне {number} указан неизвестный тип предмета.")


validate_campaign()
