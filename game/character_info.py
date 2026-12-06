
import random

from game.targeting import get_column, get_row


SKIN_NAMES = {
    "Шелли": "Бандитка Шелли",
    "Пайпер": "Розовая Пайпер",
    "Эль Примо": "Вампир Эль Примо",
    "Поко": "Фантом Поко",
    "Динамайк": "Взрывной волшебник Диномайк",
    "Мортис": "Театральный Мортис",
    "Ева": "Яблочная Ева",
    "Фрэнк": "Пляжный Фрэнк",
    "Тик": "Яичный Тик",
}


def _result(actor, target_id, damage, affected):
    return ActionResult(
        unit_id=actor.unit_id,
        kind="attack",
        target_id=target_id,
        damage=damage,
        affected_target_ids=tuple(dict.fromkeys(affected)),
    )


def execute_skin_attack(battle, actor, selected_target):
    skin = actor.skin_name

    if skin not in SKIN_NAMES.values():
        return None

    if selected_target is None or not selected_target.is_alive:
        raise ValueError("Выбранная цель недоступна для атаки.")

    enemies = battle.get_alive_units(
        "enemy" if actor.side == "player" else "player"
    )

    total_damage = 0
    affected = []

    def hit(target, damage):
        nonlocal total_damage

        if target is None or not target.is_alive:
            return 0

        dealt = battle.apply_attack_damage(
            actor.unit_id,
            target.unit_id,
            damage,
        )

        if dealt:
            total_damage += dealt
            affected.append(target.unit_id)

        return dealt

    # БАНДИТКА ШЕЛЛИ
    if skin == "Бандитка Шелли":
        hit(selected_target, 26)

        if selected_target.is_alive:
            battle._apply_effect(
                selected_target.unit_id,
                Effect(
                    name="weakness",
                    duration=2,
                    power=20,
                    source_id=actor.unit_id,
                ),
            )

    # РОЗОВАЯ ПАЙПЕР
    elif skin == "Розовая Пайпер":
        dealt = hit(selected_target, 30)
        healing = dealt * 20 // 100

        if healing > 0:
            battle.heal(actor.unit_id, healing)

    # ВАМПИР ЭЛЬ ПРИМО
    elif skin == "Вампир Эль Примо":
        dealt = hit(selected_target, 30)
        healing = dealt * 35 // 100

        if healing > 0:
            battle.heal(actor.unit_id, healing)

    # ФАНТОМ ПОКО
    elif skin == "Фантом Поко":
        selected_column = get_column(selected_target.position)

        for target in list(enemies):
            if (
                target.is_alive
                and get_column(target.position) == selected_column
            ):
                hit(target, 18)

        if selected_target.is_alive:
            battle._apply_effect(
                selected_target.unit_id,
                Effect(
                    name="damage_taken_up",
                    duration=1,
                    power=10,
                    source_id=actor.unit_id,
                ),
            )

    # ВЗРЫВНОЙ ВОЛШЕБНИК ДИНОМАЙК
    elif skin == "Взрывной волшебник Диномайк":
        for target in list(enemies):
            if target.is_alive:
                hit(target, 15)

        healing = total_damage * 15 // 100

        if healing > 0:
            battle.heal(actor.unit_id, healing)

    # ТЕАТРАЛЬНЫЙ МОРТИС
    elif skin == "Театральный Мортис":
        other_enemies = [
            target
            for target in enemies
            if target.is_alive
            and target.unit_id != selected_target.unit_id
        ]

        if other_enemies and random.random() < 0.20:
            target = random.choice(other_enemies)
            hit(target, 45)
        else:
            hit(selected_target, 34)

    # ЯБЛОЧНАЯ ЕВА
    elif skin == "Яблочная Ева":
        for _ in range(3):
            damage = 24

            if random.random() < 0.20:
                damage += 15

            hit(selected_target, damage)

            if not selected_target.is_alive:
                break

    # ПЛЯЖНЫЙ ФРЭНК
    elif skin == "Пляжный Фрэнк":
        hit(selected_target, 30)

        if selected_target.is_alive:
            battle._apply_effect(
                selected_target.unit_id,
                Effect(
                    name="weakness",
                    duration=1,
                    power=40,
                    source_id=actor.unit_id,
                ),
            )

    # ЯИЧНЫЙ ТИК
    elif skin == "Яичный Тик":
        for _ in range(3):
            hit(selected_target, 22)

            if not selected_target.is_alive:
                break

        if selected_target.is_alive:
            battle._apply_effect(
                selected_target.unit_id,
                Effect(
                    name="silence",
                    duration=1,
                    power=0,
                    source_id=actor.unit_id,
                    is_debuff=True,
                ),
            )

    return _result(
        actor,
        selected_target.unit_id,
        total_damage,
        affected or [selected_target.unit_id],
    )
