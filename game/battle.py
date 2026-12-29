
from dataclasses import dataclass, field
from typing import Literal


Side = Literal["player", "enemy"]


@dataclass
class Effect:
    name: str
    duration: int
    power: int = 0
    source_id: int | None = None
    round_based: bool = False
    skip_first_tick: bool = False
    max_power: int | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("У эффекта должно быть название.")
        if self.duration <= 0:
            raise ValueError("Длительность эффекта должна быть больше нуля.")
        if self.power < 0:
            raise ValueError("Сила эффекта не может быть отрицательной.")


@dataclass
class BattleUnit:
    unit_id: int
    fighter_name: str
    side: Side
    position: int
    max_health: int
    attack: int
    current_health: int | None = None
    super_charge: int = 0
    effects: dict[str, Effect] = field(default_factory=dict)
    is_alive: bool = True
    occupied_positions: tuple[int, ...] = ()
    damage_bonus: int = 0
    attack_hits: int = 1
    rage_active: bool = False
    gear_effects: list[dict] = field(default_factory=list)
    # Для «Робота из прошлого»: базовый запас 10 + полученный им урон.
    past_robot_damage: int = 10
    skin_name: str = "default"
    is_summon: bool = False

    def __post_init__(self):
        if self.current_health is None:
            self.current_health = self.max_health

        if self.max_health <= 0:
            raise ValueError("Максимальное здоровье должно быть больше нуля.")

        if self.attack < 0:
            raise ValueError("Атака не может быть отрицательной.")

        if self.damage_bonus < 0:
            raise ValueError("Бонус урона не может быть отрицательным.")
        if self.attack_hits < 1:
            raise ValueError("Количество попаданий за действие должно быть не меньше одного.")
        if not isinstance(self.rage_active, bool):
            raise ValueError("Состояние ярости должно быть логическим.")
        if self.past_robot_damage < 10:
            raise ValueError("Запас урона Робота из прошлого не может быть меньше 10.")

        if not 0 <= self.current_health <= self.max_health:
            raise ValueError("Некорректное текущее здоровье.")

        if not 0 <= self.super_charge <= 100:
            raise ValueError("Заряд супера должен быть от 0 до 100.")

        if not 1 <= self.position <= 25:
            raise ValueError("Позиция должна быть от 1 до 25.")

        if self.side not in ("player", "enemy"):
            raise ValueError("Неизвестная сторона боя.")

        if not self.occupied_positions:
            self.occupied_positions = (self.position,)
        else:
            self.occupied_positions = tuple(dict.fromkeys(map(int, self.occupied_positions)))
            if self.position not in self.occupied_positions or any(not 1 <= p <= 25 for p in self.occupied_positions):
                raise ValueError("Некорректная область занимаемых клеток.")

        self.is_alive = self.current_health > 0
        if self.side in ("player", "enemy"):
            # Бубенцы Честера и облака Вайта — механики только базовых
            # бойцов. Скины не должны получать эти служебные эффекты:
            # они также отображаются в статусах/возле имени бойца.
            if self.skin_name != "default":
                self.effects.pop("chester_bells", None)
                self.effects.pop("white_clouds", None)

            if self.fighter_name == "Вольт": self.effects.setdefault("volt_level", Effect("volt_level",999,1,self.unit_id))
            elif self.fighter_name == "Честер" and self.skin_name == "default": self.effects.setdefault("chester_bells", Effect("chester_bells",999,1,self.unit_id))
            elif self.fighter_name == "Винс": self.effects.setdefault("vince_moths", Effect("vince_moths",999,1,self.unit_id))
            elif self.fighter_name == "Вайт" and self.skin_name == "default": self.effects.setdefault("white_clouds", Effect("white_clouds",999,0,self.unit_id))


class Battle:
    PLAYER_POSITIONS = set(range(16, 26))
    ENEMY_POSITIONS = set(range(1, 11))

    def __init__(self, tutorial: bool = False):
        self.units: dict[int, BattleUnit] = {}
        self.tutorial = tutorial
        self.super_charge_per_attack = 9
        # Единая шкала суперспособности всей команды игрока.
        self.team_super_charge = 0
        self.team_super_charges = {"player": 0, "enemy": 0}
        self.is_finished = False
        self.winner: Side | None = None
        self.campaign_level: int | None = None
        self.victory_on_boss_death: int | None = None
        self.starr_drop_unit_id: int | None = None
        self.poko_rescue_on_drop: bool = False
        self.special_turn_limits: dict[int, int] = {}
        self.unit_action_counts: dict[int, int] = {}
        self.lucky_drop_earned: bool = False
        self.delayed_events: list[dict] = []
        self.last_attacker_id: int | None = None
        # Последний противник, который реально атаковал бойца нашей стороны.
        # Используется турелью Айси в начале следующей фазы игрока.
        self.last_enemy_attacker_id: int | None = None
        # Endless mode suppresses the normal victory condition when a wave is cleared.
        self.endless_mode: bool = False
        self.is_pvp: bool = False

    def add_unit(self, unit: BattleUnit) -> None:
        if self.is_finished:
            raise RuntimeError("Бой уже завершён.")

        if unit.unit_id in self.units:
            raise ValueError("Боец с таким ID уже добавлен.")

        # Поддерживаем старый API, где тесты/сценарии могут напрямую
        # менять position одиночной сущности после создания объекта.
        if len(unit.occupied_positions) == 1 and unit.occupied_positions[0] != unit.position:
            unit.occupied_positions = (unit.position,)
        # Старые тесты и обработчики иногда напрямую присваивают position;
        # синхронизируем одно-клеточные сущности перед проверкой занятости.
        for existing in self.units.values():
            if len(existing.occupied_positions) == 1 and existing.occupied_positions[0] != existing.position:
                existing.occupied_positions = (existing.position,)
        occupied = set(unit.occupied_positions)
        if any(
            existing.is_alive and occupied.intersection(existing.occupied_positions)
            for existing in self.units.values()
        ):
            raise ValueError("Одна из клеток уже занята.")

        if not 1 <= unit.position <= 25:
            raise ValueError("Позиция должна находиться в пределах поля 1–25.")

        self.units[unit.unit_id] = unit

    def move_unit(self, unit_id: int, new_position: int) -> bool:
        if self.is_finished:
            raise RuntimeError("Нельзя перемещаться после завершения боя.")

        if not 1 <= new_position <= 25:
            raise ValueError("Позиция должна быть от 1 до 25.")

        unit = self.get_unit(unit_id)

        if unit is None or not unit.is_alive:
            return False

        if unit.position == new_position:
            return True

        # Сохраняем форму многоклеточной сущности при перемещении.
        row_delta = (new_position - 1) // 5 - (unit.position - 1) // 5
        col_delta = (new_position - 1) % 5 - (unit.position - 1) % 5
        new_footprint = tuple(
            ((cell - 1) // 5 + row_delta) * 5
            + ((cell - 1) % 5 + col_delta) + 1
            for cell in unit.occupied_positions
        )
        if any(not 1 <= cell <= 25 for cell in new_footprint):
            return False
        if any(self.get_unit_at(cell) not in (None, unit) for cell in new_footprint):
            return False
        unit.position = new_position
        unit.occupied_positions = new_footprint
        return True

    def move_one_step_toward(self, unit_id: int, target_id: int) -> tuple[int, int] | None:
        """Перемещает бойца на одну свободную ортогональную клетку к цели."""
        unit = self.get_unit(unit_id)
        target = self.get_unit(target_id)
        if unit is None or target is None or not unit.is_alive or not target.is_alive:
            return None
        old = unit.position
        ur, uc = divmod(old - 1, 5)
        tr, tc = divmod(target.position - 1, 5)
        candidates = []
        # Приоритет — движение по направлению к противнику (вперёд),
        # затем смещение по колонке, если оно приближает к выбранной цели.
        directions = []
        if tr != ur:
            directions.append((1 if tr > ur else -1, 0))
        if tc != uc:
            directions.append((0, 1 if tc > uc else -1))
        for dr, dc in directions:
            nr, nc = ur + dr, uc + dc
            if not (0 <= nr < 5 and 0 <= nc < 5):
                continue
            new_pos = nr * 5 + nc + 1
            if abs(tr - nr) + abs(tc - nc) >= abs(tr - ur) + abs(tc - uc):
                continue
            if self.move_unit(unit_id, new_pos):
                return old, new_pos
        return None

    def get_unit(self, unit_id: int) -> BattleUnit | None:
        return self.units.get(unit_id)

    def get_alive_units(
        self,
        side: Side | None = None,
    ) -> list[BattleUnit]:
        result = [
            unit for unit in self.units.values()
            if unit.is_alive
        ]

        if side is not None:
            result = [
                unit for unit in result
                if unit.side == side
            ]

        return sorted(result, key=lambda unit: unit.position)

    def get_unit_at(self, position: int) -> BattleUnit | None:
        for unit in self.units.values():
            if position in unit.occupied_positions and unit.is_alive:
                return unit

        return None

    def _block_nadjiya_outgoing_damage(
        self, target_id: int, damage: int, fallback_source_id: int | None = None,
    ) -> bool:
        """Блокирует урон от действия союзника под «Хладнокровием»."""
        if damage <= 0:
            return False

        active_id = getattr(self, "_active_action_source_id", None)
        candidates = []
        if active_id is not None:
            candidates.append(self.get_unit(active_id))
        if fallback_source_id is not None and fallback_source_id != active_id:
            candidates.append(self.get_unit(fallback_source_id))

        source = next((
            unit for unit in candidates
            if unit is not None
            and unit.is_alive
            and unit.unit_id != target_id
            and unit.effects.get("nadjiya_cold_blood") is not None
        ), None)
        if source is None:
            return False

        protection = source.effects["nadjiya_cold_blood"]
        nadjiya = self.get_unit(protection.source_id) if protection.source_id is not None else None
        if nadjiya is not None and nadjiya.is_alive:
            pending = nadjiya.effects.get("nadjiya_snake_damage_pending")
            blocked = (pending.power if pending is not None else 0) + damage
            nadjiya.effects["nadjiya_snake_damage_pending"] = Effect(
                "nadjiya_snake_damage_pending", 999, blocked, nadjiya.unit_id
            )
        return True

    def apply_damage(
        self,
        target_id: int,
        damage: int,
    ) -> int:
        if damage < 0:
            raise ValueError("Урон не может быть отрицательным.")

        target = self.get_unit(target_id)
        if target is None or not target.is_alive:
            return 0

        # Общий перехват для способностей, которые вызывают apply_damage
        # напрямую, не проходя через расчёт обычной атаки.
        if self._block_nadjiya_outgoing_damage(target_id, damage):
            return 0

        actual_damage = damage

        # Уязвимость от способностей увеличивает следующий входящий урон.
        vulnerability = target.effects.get("damage_taken_up")
        if vulnerability is not None:
            actual_damage = actual_damage * (100 + vulnerability.power) // 100

        # Постоянная защита экипировки «Бронированный»: -5% всего входящего урона.
        if any(e.get("id") == "armored" for e in target.gear_effects):
            actual_damage = actual_damage * 95 // 100

        shields = [
            effect
            for effect in target.effects.values()
            if effect.name == "percent_shield"
        ]

        for shield in shields:
            actual_damage = (
                actual_damage * (100 - shield.power)
            ) // 100

        # Поглощающий щит принимает урон после процентного снижения.
        # Его power — оставшаяся прочность; max_power нужен для отображения.
        for key, shield in list(target.effects.items()):
            if shield.name not in {"flat_shield", "icy_shield"} or actual_damage <= 0:
                continue
            absorbed = min(actual_damage, shield.power)
            shield.power -= absorbed
            actual_damage -= absorbed
            if shield.power <= 0:
                target.effects.pop(key, None)

        # Эль Примо принимает указанную долю урона вместо защищаемого союзника.
        intercept = target.effects.get("damage_intercept")
        if intercept is not None and intercept.source_id is not None and actual_damage > 0:
            protector = self.get_unit(intercept.source_id)
            if protector is not None and protector.is_alive and protector.unit_id != target.unit_id:
                redirected = actual_damage * intercept.power // 100
                if redirected:
                    self.apply_damage(protector.unit_id, redirected)
                    actual_damage -= redirected

        actual_damage = min(actual_damage, target.current_health)
        # Робот из прошлого копит только фактически прошедший урон: после
        # брони, щитов, перенаправления и ограничения текущим HP.
        if (
            target.fighter_name == "Робот из прошлого"
            and target.side == "enemy"
            and actual_damage > 0
        ):
            target.past_robot_damage += actual_damage
        target.current_health -= actual_damage

        # Пассивные способности Эль Примо и Фрэнка: +5% заряда
        # за каждый отдельный фактически полученный урон.
        if actual_damage > 0 and (target.side == "player" or self.is_pvp) and target.fighter_name in {"Эль Примо", "Фрэнк"}:
            self.charge_super(target.unit_id, 5)

        # Пассивка Кайдзю: при первом достижении половины здоровья
        # навсегда получает +10% к прямому урону до конца боя.
        if (
            target.fighter_name == "Кайдзю"
            and target.side == "enemy"
            and not target.rage_active
            and target.current_health > 0
            and target.current_health * 2 <= target.max_health
        ):
            target.rage_active = True

        if target.current_health <= 0:
            target.current_health = 0
            target.is_alive = False
            target.effects.clear()

        died = not target.is_alive
        if died:
            self._on_unit_defeated(target)
        self.check_victory()
        return actual_damage

    def apply_attack_damage(
        self, attacker_id: int, target_id: int, base_damage: int, *,
        check_dodge: bool = True, _allow_rudo_counterattack: bool = True,
    ) -> int:
        """Наносит прямой урон с учётом ярости, эффектов и экипировки."""
        if base_damage < 0:
            raise ValueError("Урон не может быть отрицательным.")
        attacker = self.get_unit(attacker_id)
        target = self.get_unit(target_id)
        if attacker is None or not attacker.is_alive or target is None or not target.is_alive:
            return 0

        import random
        damage = base_damage * 110 // 100 if attacker.rage_active else base_damage
        damage += attacker.damage_bonus

        # Пассивка Шелли: прямые попадания по врагам на той же
        # горизонтали или вертикали наносят на 50% больше урона.
        if attacker.fighter_name == "Шелли":
            same_row = (attacker.position - 1) // 5 == (target.position - 1) // 5
            same_column = (attacker.position - 1) % 5 == (target.position - 1) % 5
            if same_row or same_column:
                damage = damage * 150 // 100

        flat_boost = attacker.effects.get("chester_flat_damage")
        if flat_boost is not None: damage += flat_boost.power
        mark = target.effects.get("vince_mark")
        if attacker.fighter_name == "Винс" and mark is not None:
            damage = damage * (100 + mark.power) // 100

        # Временные усиления и ослабления обычных атак.
        weaknesses = [
            effect for effect in attacker.effects.values()
            if effect.name == "weakness"
        ]
        for weakness in weaknesses:
            damage = damage * max(0, 100 - weakness.power) // 100
        boost = attacker.effects.get("damage_boost")
        frank_garland_boost = attacker.effects.get("frank_holiday_damage_boost")
        boost_power = (boost.power if boost is not None else 0) + (
            frank_garland_boost.power if frank_garland_boost is not None else 0
        )
        if boost_power:
            damage = damage * (100 + boost_power) // 100
        next_attack_boost = attacker.effects.pop("next_attack_damage_boost", None)
        if next_attack_boost is not None:
            damage = damage * (100 + next_attack_boost.power) // 100

        # Эффект «Усилитель»: +15% урона при здоровье ниже половины.
        if any(e.get("id") == "amplifier" for e in attacker.gear_effects) and attacker.current_health * 2 < attacker.max_health:
            damage = damage * 115 // 100
        # Критический удар: 10% шанс усилить попадание на 30%.
        if any(e.get("id") == "critical_hit" and random.random() < 0.10 for e in attacker.gear_effects):
            damage = damage * 130 // 100

        # Вероятностное уклонение от защитных способностей и экипировки.
        dodge = target.effects.get("dodge_chance")
        if check_dodge and dodge is not None and random.random() < dodge.power / 100:
            return 0
        if any(e.get("id") == "dodge" and random.random() < 0.05 for e in target.gear_effects):
            return 0

        # Телохранитель Вольта: 40% шанс перенаправить в него
        # прямую атаку по защищённому союзнику.
        bodyguard = target.effects.get("volt_bodyguard")
        if (
            attacker.side != target.side
            and bodyguard is not None
            and random.random() < bodyguard.power / 100
        ):
            protector = self.get_unit(bodyguard.source_id)
            if protector is not None and protector.is_alive and protector.side == target.side:
                self.last_attacker_id = attacker_id
                if self.is_pvp or (attacker.side == "enemy" and protector.side == "player"):
                    self.last_enemy_attacker_id = attacker_id
                return self.apply_damage(protector.unit_id, damage)

        # Блокируем до реакций цели: защищённое действие не должно
        # вызывать контратаки, отражение или другие эффекты попадания.
        if self._block_nadjiya_outgoing_damage(
            target.unit_id, damage, fallback_source_id=attacker_id,
        ):
            return 0

        self.last_attacker_id = attacker_id
        if self.is_pvp or (attacker.side == "enemy" and target.side == "player"):
            self.last_enemy_attacker_id = attacker_id
        previous_source = getattr(self, "_active_action_source_id", None)
        if previous_source is None:
            self._active_action_source_id = attacker_id
        try:
            actual = self.apply_damage(target_id, damage)
        finally:
            self._active_action_source_id = previous_source
        if actual > 0 and attacker.is_alive:
            clouds = target.effects.get("white_clouds")
            if clouds is not None and clouds.power > 0:
                clouds.power -= 1
                # Уникальная атака Вайта отражает базовые 28 + бонус его оружия.
                # Остальные эффекты отражения продолжают наносить фиксированный урон.
                self.apply_damage(attacker_id, 28 + target.damage_bonus)
                if clouds.power <= 0: target.effects.pop("white_clouds", None)
            if target.fighter_name == "Вайт" and target.current_health * 2 < target.max_health and "white_passive_used" not in target.effects:
                import random
                allies = [u for u in self.get_alive_units(target.side) if u.unit_id != target.unit_id]
                if allies:
                    ally = random.choice(allies)
                    ally.effects["white_dodge"] = Effect("dodge_chance", 1, 35, target.unit_id, True)
                    target.effects["white_passive_used"] = Effect("white_passive_used", 1, 0, target.unit_id, True)
            if not self.lucky_drop_earned and any(e.get("id") == "lucky_drop" and random.random() < 0.01 for e in attacker.gear_effects):
                self.lucky_drop_earned = True
            vamp = attacker.effects.get("damage_vampirism")
            if vamp is not None:
                self.heal(attacker.unit_id, actual * vamp.power // 100)
            if any(e.get("id") == "lifesteal" for e in attacker.gear_effects):
                self.heal(attacker.unit_id, actual * 8 // 100)
            # «Оглушающий удар»: 5% шанс пропустить следующий ход.
            if target.is_alive and any(e.get("id") == "stun_chance" and random.random() < 0.05 for e in attacker.gear_effects):
                self.apply_stun(target.unit_id, 1)
            # «Очищение»: 13% шанс снять положительные эффекты цели.
            if target.is_alive and any(e.get("id") == "cleanse" and random.random() < 0.13 for e in attacker.gear_effects):
                positive = {"percent_shield", "flat_shield", "damage_intercept", "damage_vampirism", "damage_reflect", "negative_immunity"}
                for key in list(target.effects):
                    if key in positive:
                        target.effects.pop(key, None)
        if target.is_alive:
            # «Контратака»: 15% шанс вернуть 10% урона атакующего.
            if any(e.get("id") == "counterattack" and random.random() < 0.15 for e in target.gear_effects):
                self.apply_damage(attacker.unit_id, damage * 10 // 100)
            # Реакции защиты срабатывают на само попадание, даже если щит
            # округлил фактический урон до нуля.
            guard = target.effects.get("venom_guard")
            if guard is not None:
                self.apply_poison(attacker.unit_id, 3, guard.power)
            # Эль Рудо Примо контратакует один раз за действие атакующего,
            # даже если действие состоит из нескольких отдельных попаданий.
            rudo = target.effects.get("rudo_counterattack") if _allow_rudo_counterattack else None
            if rudo is not None and rudo.source_id is not None:
                protector = self.get_unit(rudo.source_id)
                marker_key = f"rudo_countered_by_{rudo.source_id}"
                if (
                    protector is not None and protector.is_alive
                    and protector.side != attacker.side
                    and marker_key not in attacker.effects
                ):
                    attacker.effects[marker_key] = Effect(
                        "rudo_countered", 1, 0, protector.unit_id, True
                    )
                    self.apply_attack_damage(
                        protector.unit_id, attacker.unit_id,
                        protector.attack * rudo.power // 100,
                        check_dodge=False,
                        _allow_rudo_counterattack=False,
                    )
            reflect = target.effects.get("damage_reflect")
            if reflect is not None:
                self.apply_damage(attacker.unit_id, reflect.power)
        # «Цепная атака»: 15% шанс нанести случайному другому врагу 10% урона.
        if actual > 0 and any(e.get("id") == "chain_attack" and random.random() < 0.15 for e in attacker.gear_effects):
            other_enemies = [u for u in self.get_alive_units(target.side) if u.unit_id != target.unit_id]
            if other_enemies:
                self.apply_damage(random.choice(other_enemies).unit_id, damage * 10 // 100)
        return actual

    def heal(self, target_id: int, amount: int) -> int:
        if amount < 0:
            raise ValueError("Лечение не может быть отрицательным.")

        target = self.get_unit(target_id)

        if target is None or not target.is_alive:
            return 0

        old_health = target.current_health
        target.current_health = min(
            target.max_health,
            target.current_health + amount,
        )

        return target.current_health - old_health

    def charge_super(self, unit_id: int, amount: int | None = None) -> int:
        unit = self.get_unit(unit_id)
        if unit is None or not unit.is_alive or "stun" in unit.effects:
            return 0
        charge = self.super_charge_per_attack if amount is None else amount
        if any(e.get("id") == "supercharged" for e in unit.gear_effects):
            charge += 3
        if charge < 0:
            raise ValueError("Заряд не может быть отрицательным.")
        if self.is_pvp:
            old = self.get_team_super_charge(unit.side)
            new = min(100, old + charge)
            self.team_super_charges[unit.side] = new
            for ally in self.units.values():
                if ally.side == unit.side:
                    ally.super_charge = new
            return new - old
        if unit.side == "player":
            old = self.get_team_super_charge("player")
            self.team_super_charge = min(100, old + charge)
            for ally in self.units.values():
                if ally.side == "player":
                    ally.super_charge = self.team_super_charge
            return self.team_super_charge - old
        old = unit.super_charge
        unit.super_charge = min(100, old + charge)
        return unit.super_charge - old

    def get_team_super_charge(self, side: str = "player") -> int:
        if side not in ("player", "enemy"):
            raise ValueError("Неизвестная сторона команды.")
        if self.is_pvp:
            value = max(self.team_super_charges.get(side, 0),
                        max((u.super_charge for u in self.units.values() if u.side == side), default=0))
            value = min(100, value)
            self.team_super_charges[side] = value
            for ally in self.units.values():
                if ally.side == side:
                    ally.super_charge = value
            return value
        if side == "enemy":
            return max((u.super_charge for u in self.units.values() if u.side == side), default=0)
        legacy = max((u.super_charge for u in self.units.values() if u.side == "player"), default=0)
        self.team_super_charge = min(100, max(self.team_super_charge, legacy))
        for ally in self.units.values():
            if ally.side == "player":
                ally.super_charge = self.team_super_charge
        return self.team_super_charge

    def reset_team_super_charge(self, amount: int = 0, side: str = "player") -> None:
        value = max(0, min(100, int(amount)))
        if self.is_pvp:
            self.team_super_charges[side] = value
        elif side == "player":
            self.team_super_charge = value
        for ally in self.units.values():
            if ally.side == side:
                ally.super_charge = value

    def apply_stun(
        self, target_id: int, duration: int = 1, source_id: int | None = None
    ) -> bool:
        return self._apply_effect(
            target_id,
            Effect(name="stun", duration=duration, source_id=source_id),
        )

    def apply_poison(
        self,
        target_id: int,
        duration: int,
        damage: int,
    ) -> bool:
        if damage < 0:
            raise ValueError("Урон яда не может быть отрицательным.")

        return self._apply_effect(
            target_id,
            Effect(
                name="poison",
                duration=duration,
                power=damage,
            ),
        )

    def _apply_effect(
        self,
        target_id: int,
        effect: Effect,
    ) -> bool:
        if effect.duration <= 0:
            raise ValueError("Длительность эффекта должна быть больше нуля.")

        target = self.get_unit(target_id)

        if target is None or not target.is_alive:
            return False

        # Иммунитет Фрэнка блокирует новые отрицательные эффекты.
        if effect.name in {"poison", "stun", "burn", "slow", "weakness", "silence", "blind", "freeze", "bleed", "damage_taken_up"} and "negative_immunity" in target.effects:
            return False
        # Поглощающие щиты складываются: сохраняем остаток прочности
        # и увеличиваем максимальную прочность на величину нового щита.
        if effect.name == "flat_shield":
            existing = target.effects.get("flat_shield")
            if existing is not None:
                existing.power += effect.power
                existing.max_power = (existing.max_power if existing.max_power is not None else existing.power - effect.power) + (
                    effect.max_power if effect.max_power is not None else effect.power
                )
                existing.duration = max(existing.duration, effect.duration)
                return True
        # Для остальных эффектов повторное наложение заменяет предыдущий.
        target.effects[effect.name] = effect
        return True

    def consume_stun(self, unit_id: int) -> bool:
        """
        Проверяет, оглушён ли боец в начале его хода.
        Возвращает True, если боец пропускает ход.
        """
        unit = self.get_unit(unit_id)

        if unit is None or not unit.is_alive:
            return False

        stun = unit.effects.get("stun")

        if stun is None:
            return False

        stun.duration -= 1

        if stun.duration <= 0:
            del unit.effects["stun"]

        return True

    def tick_effects(self, unit_id: int) -> list[int]:
        """
        Обрабатывает отравление и уменьшает длительность
        эффектов после обработки хода бойца.

        Возвращает список фактически нанесённого урона.
        """
        unit = self.get_unit(unit_id)

        if unit is None or not unit.is_alive:
            return []

        poison = unit.effects.get("poison")
        damage_results = []

        if poison is not None:
            poison_damage = poison.power * 80 // 100 if unit.fighter_name == "Наджия" else poison.power
            damage = self.apply_damage(unit_id, poison_damage)
            damage_results.append(damage)

            if not unit.is_alive:
                return damage_results

        from game.new_fighters import tick_new_effects
        extra_damage = tick_new_effects(self, unit)
        if extra_damage: damage_results.append(extra_damage)
        if not unit.is_alive: return damage_results

        for effect_name in list(unit.effects):
            effect = unit.effects[effect_name]

            # Раундовые баффы тикают после фазы противников, а не после
            # индивидуального действия союзника, чтобы не терять длительность
            # из-за порядка выбора бойцов.
            if effect.round_based:
                continue

            if effect.name in {"byron_poison","beach_byron_poison","nadjiya_poison","chester_poison","snake_poison","byron_heal","vince_heal","white_regen"}:
                continue

            # Оглушение и служебная метка самооглушения Наджии
            # сохраняются до начала её следующего собственного хода.
            if effect_name in {"stun", "nadjiya_self_stun"}:
                continue

            if effect.skip_first_tick:
                effect.skip_first_tick = False
                continue

            effect.duration -= 1

            if effect.duration <= 0:
                del unit.effects[effect_name]

        return damage_results

    def tick_round_effects(self, side: Side = "player") -> dict | None:
        """Уменьшает длительность раундовых эффектов после фазы противников."""
        delayed_activations = []
        for unit in self.get_alive_units(side):
            for key in list(unit.effects):
                effect = unit.effects[key]
                if not effect.round_based:
                    continue
                if effect.skip_first_tick:
                    effect.skip_first_tick = False
                    continue
                effect.duration -= 1
                if effect.duration <= 0:
                    del unit.effects[key]
                    # Оглушение от «Ледышки» существует ровно пока действует
                    # связанный с ним щит. Не трогаем оглушение от иных источников.
                    if key == "lou_ice_block_shield":
                        stun = unit.effects.get("stun")
                        if stun is not None and stun.source_id == effect.source_id:
                            unit.effects.pop("stun", None)
                    if effect.name == "skin_charge_dynamike":
                        delayed_activations.append((unit.unit_id, effect.power))
        # Поглощающие щиты союзников теряют 25% максимальной прочности
        # один раз в начале каждой новой фазы игрока, а не после личного действия.
        if side == "player" or self.is_pvp:
            for unit in self.get_alive_units(side):
                for key, effect in list(unit.effects.items()):
                    if effect.name not in {"flat_shield", "icy_shield"}:
                        continue
                    maximum = effect.max_power if effect.max_power is not None else effect.power
                    decay = max(1, (maximum * 25 + 99) // 100)
                    effect.power = max(0, effect.power - decay)
                    if effect.power <= 0:
                        unit.effects.pop(key, None)

        from game.new_fighters import tick_new_round_effects
        automatic_action = tick_new_round_effects(self, side)
        # Активируем отложенные эффекты после уменьшения всех длительностей,
        # чтобы щит и усиление не теряли ход из-за порядка клеток на поле.
        for source_id, target_id in delayed_activations:
            source = self.get_unit(source_id)
            target = self.get_unit(target_id)
            if source is not None and source.is_alive and target is not None and target.is_alive:
                target.effects["percent_shield"] = Effect(
                    "percent_shield", 1, 35, source.unit_id, True
                )
                target.effects["damage_boost"] = Effect(
                    "damage_boost", 1, 15, source.unit_id, True
                )
        return automatic_action

    def _on_unit_defeated(self, unit: BattleUnit) -> None:
        # Пассивка «Грязный взрыв» робота в мусорке: при его смерти
        # наносит 25 урона каждому выжившему бойцу игрока. Используем
        # общий обработчик урона, чтобы учитывались щиты, перехват и смерть.
        if unit.side == "enemy" and unit.fighter_name == "Робот в мусорке":
            for ally in list(self.get_alive_units("player")):
                self.apply_damage(ally.unit_id, 25)

        # Пассивка Мортиса: за смерть противника восстанавливает 15% HP.
        if self.is_pvp:
            mortis_side = "enemy" if unit.side == "player" else "player"
            for mortis in self.get_alive_units(mortis_side):
                if mortis.fighter_name == "Мортис":
                    self.heal(mortis.unit_id, mortis.max_health * 15 // 100)
        elif unit.side == "enemy":
            for mortis in self.get_alive_units("player"):
                if mortis.fighter_name == "Мортис":
                    self.heal(mortis.unit_id, mortis.max_health * 15 // 100)
        # В обучении 5 уничтожение Starr Drop завершает оставшуюся волну:
        # Поко появляется как сюжетное событие, команда полностью лечится.
        if self.poko_rescue_on_drop and unit.unit_id == self.starr_drop_unit_id:
            for ally in self.get_alive_units("player"):
                ally.current_health = ally.max_health
            for enemy in self.get_alive_units("enemy"):
                if enemy.unit_id != unit.unit_id:
                    enemy.current_health = 0
                    enemy.is_alive = False
                    enemy.effects.clear()
        # На уровне 10 победа наступает сразу после гибели босса,
        # даже если призванные роботы ещё живы.
        if self.victory_on_boss_death == unit.unit_id:
            self.is_finished = True
            self.winner = "player"

    def check_victory(self) -> Side | None:
        if self.is_finished:
            return self.winner

        players_alive = [u for u in self.get_alive_units("player") if not u.is_summon]
        enemies_alive = [u for u in self.get_alive_units("enemy") if not u.is_summon]

        if not players_alive:
            self.is_finished = True
            self.winner = "enemy"

        elif not enemies_alive and not self.endless_mode:
            self.is_finished = True
            self.winner = "player"

        return self.winner

    def get_board(self) -> list[list[BattleUnit | None]]:
        board = [
            [None for _ in range(5)]
            for _ in range(5)
        ]

        for unit in self.units.values():
            if unit.is_alive:
                for position in unit.occupied_positions:
                    row = (position - 1) // 5
                    column = (position - 1) % 5
                    board[row][column] = unit

        return board
    def apply_percent_shield(
        self,
        target_id: int,
        source_id: int,
        duration: int,
        reduction_percent: int,
    ) -> bool:
        if duration <= 0:
            raise ValueError("Длительность щита должна быть больше нуля.")

        if not 0 < reduction_percent <= 100:
            raise ValueError("Процент щита должен быть от 1 до 100.")

        target = self.get_unit(target_id)

        if target is None or not target.is_alive:
            return False

        effect_key = f"shield:{source_id}"
        existing = target.effects.get(effect_key)

        if existing is not None:
            if existing.power != reduction_percent:
                raise ValueError(
                    "Один источник не может накладывать щиты "
                    "с разным процентом снижения урона."
                )

            existing.duration = duration
            return True

        target.effects[effect_key] = Effect(
            name="percent_shield",
            duration=duration,
            power=reduction_percent,
            source_id=source_id,
        )

        return True	
