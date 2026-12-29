
from dataclasses import dataclass
import random
from typing import Callable, Literal

from game.ai import AIAction
from game.battle import Battle, Effect
from game.targeting import (
    AttackType,
    get_available_targets,
    resolve_attack_targets,
)
from game.turn_manager import TurnManager


ActionKind = Literal["attack", "defend", "ability", "defensive", "charge"]


@dataclass
class UnitMovement:
    unit_id: int
    from_position: int
    to_position: int


@dataclass
class ActionResult:
    unit_id: int
    kind: ActionKind
    target_id: int | None = None
    damage: int = 0
    shield_applied: bool = False
    skipped: bool = False
    battle_finished: bool = False
    winner: str | None = None
    affected_target_ids: tuple[int, ...] = ()
    movements: tuple[UnitMovement, ...] = ()
    extra_action: bool = False
    description: str | None = None
    charge_name: str | None = None
    charge_total: int | None = None


@dataclass
class ActionCommand:
    unit_id: int
    kind: ActionKind
    target_id: int | None = None
    attack_type: AttackType = "normal"
    shield_percent: int | None = None
    shield_duration: int | None = None
    ability_id: str | None = None
    secondary_target_id: int | None = None
    followup_ability_id: str | None = None
    followup_target_id: int | None = None


AbilityHandler = Callable[
    [Battle, int, int | None],
    ActionResult,
]


class ActionExecutor:
    def __init__(
        self,
        battle: Battle,
        turn_manager: TurnManager,
    ):
        self.battle = battle
        self.turn_manager = turn_manager
        self.ability_handlers: dict[str, AbilityHandler] = {}
        self.defensive_handlers: dict[str, AbilityHandler] = {}

    def register_ability(
        self,
        ability_id: str,
        handler: AbilityHandler,
    ) -> None:
        if not ability_id:
            raise ValueError("Необходимо указать ID способности.")

        if ability_id in self.ability_handlers:
            raise ValueError("Такая способность уже зарегистрирована.")

        self.ability_handlers[ability_id] = handler

    def register_defensive(self, fighter_name: str, handler: AbilityHandler) -> None:
        if not fighter_name or fighter_name in self.defensive_handlers:
            raise ValueError("Защитная способность уже зарегистрирована или не имеет имени.")
        self.defensive_handlers[fighter_name] = handler

    def execute_ai_action(self, action: AIAction) -> ActionResult:
        command = ActionCommand(
            unit_id=action.unit_id,
            kind=action.kind,
            target_id=action.target_id,
            attack_type=action.attack_type or "normal",
            ability_id=action.ability_id,
            shield_percent=action.shield_percent,
            shield_duration=action.shield_duration,
        )

        return self.execute(command)

    def execute(self, action: ActionCommand) -> ActionResult:
        if self.battle.is_finished:
            raise RuntimeError("Бой уже завершён.")

        unit = self.battle.get_unit(action.unit_id)

        if unit is None or not unit.is_alive:
            raise ValueError("Боец не найден или уже побеждён.")

        if unit.side != self.turn_manager.get_current_side():
            raise ValueError("Сейчас очередь другой стороны.")

        if self.turn_manager.has_unit_acted(unit.unit_id):
            raise ValueError("Этот боец уже совершил действие.")

        pending_skin_strike = unit.effects.pop("volt_delayed_strike", None)
        pending_skin_damage = 0
        if pending_skin_strike is not None:
            source = self.battle.get_unit(pending_skin_strike.source_id)
            if source is not None and source.is_alive:
                pending_skin_damage = self.battle.apply_attack_damage(
                    source.unit_id, unit.unit_id, pending_skin_strike.power
                )
            else:
                pending_skin_damage = self.battle.apply_damage(
                    unit.unit_id, pending_skin_strike.power
                )
            if not unit.is_alive:
                self.turn_manager.advance_if_phase_complete()
                stopped = self._result(
                    unit_id=unit.unit_id,
                    kind=action.kind,
                    damage=pending_skin_damage,
                    affected_target_ids=(unit.unit_id,) if pending_skin_damage else (),
                    skipped=True,
                )
                stopped.battle_finished = self.battle.is_finished
                stopped.winner = self.battle.winner
                return stopped

        # Фрэнк не может выполнять другие действия,
        # пока заряжается его суперспособность.
        frank_charge_active = any(
            event.get("kind") == "frank_charge"
            and event.get("source_id") == unit.unit_id
            for event in self.battle.delayed_events
        )

        if frank_charge_active:
            raise ValueError(
                "Фрэнк заряжает суперспособность. "
                "Дождись её автоматического выполнения."
            )

        if action.followup_ability_id:
            if unit.fighter_name != "Наджия" or action.kind != "attack":
                raise ValueError("Эта связка доступна только для атаки Наджии.")
            if action.followup_ability_id not in self.ability_handlers:
                raise ValueError("Супер Наджии не подключён.")
            if "silence" in unit.effects or self.battle.get_team_super_charge(unit.side) < 100:
                raise ValueError("Супер Наджии сейчас недоступен.")

        # Самооглушение морозной змеи — отдельный блокиратор следующего
        # действия Наджии. Проверяем его до любых атак/способностей, независимо
        # от того, как UI передал выбранное действие.
        nadjiya_self_stun = unit.effects.pop("nadjiya_self_stun", None)
        if nadjiya_self_stun is not None:
            unit.effects.pop("stun", None)
            for event in self.battle.delayed_events:
                if event.get("source_id") == unit.unit_id and event.get("kind", "").endswith("_basic_charge"):
                    event["pause_next_tick"] = True
            self.turn_manager.complete_action(unit.unit_id)
            self._finish_nadjiya_cold_blood_turn(unit)
            self.battle.tick_effects(unit.unit_id)
            return self._result(
                unit_id=unit.unit_id,
                kind=action.kind,
                damage=pending_skin_damage,
                affected_target_ids=(unit.unit_id,) if pending_skin_damage else (),
                skipped=True,
            )

        if self.turn_manager.try_skip_stunned_unit(unit.unit_id):
            # Многоходовая обычная атака не продвигается, если боец пропустил
            # собственный ход из-за оглушения.
            for event in self.battle.delayed_events:
                if event.get("source_id") == unit.unit_id and event.get("kind", "").endswith("_basic_charge"):
                    event["pause_next_tick"] = True
            self._finish_nadjiya_cold_blood_turn(unit)
            self.battle.tick_effects(unit.unit_id)
            return self._result(
                unit_id=unit.unit_id,
                kind=action.kind,
                damage=pending_skin_damage,
                affected_target_ids=(unit.unit_id,) if pending_skin_damage else (),
                skipped=True,
            )

        previous_action_source = getattr(self.battle, "_active_action_source_id", None)
        self.battle._active_action_source_id = unit.unit_id
        try:
            if action.kind == "attack":
                result = self._execute_attack(action)
                if action.followup_ability_id:
                    if unit.fighter_name != "Наджия":
                        raise ValueError("Эта связка доступна только для атаки Наджии.")
                    followup = self._execute_ability(ActionCommand(
                        unit_id=unit.unit_id, kind="ability",
                        ability_id=action.followup_ability_id,
                        target_id=action.followup_target_id,
                    ))
                    result.damage += followup.damage
                    result.affected_target_ids = tuple(dict.fromkeys(
                        result.affected_target_ids + followup.affected_target_ids
                    ))
                    result.battle_finished = self.battle.is_finished
                    result.winner = self.battle.winner

            elif action.kind == "defend":
                result = self._execute_defend(action)

            elif action.kind == "ability":
                result = self._execute_ability(action)

            elif action.kind == "defensive":
                result = self._execute_defensive(action)

            else:
                raise ValueError(f"Неизвестное действие: {action.kind}")
        finally:
            self.battle._active_action_source_id = previous_action_source

        # Защита Наджии расходуется после одного полного действия союзника,
        # чтобы все попадания многоударной атаки были заблокированы вместе.
        self._finish_nadjiya_cold_blood_turn(unit)

        # Сначала засчитываем действие, пока боец ещё жив. Затем тикают
        # периодические эффекты: яд может победить бойца в конце его хода,
        # но это не должно отменять уже совершённое действие или ломать фазу.
        if not self.battle.is_finished:
            self.turn_manager.complete_action(unit.unit_id, allow_extra_action=result.extra_action)
        if not self.battle.is_finished:
            self.battle.tick_effects(unit.unit_id)
            # Эффект в конце действия может добить последнего бойца,
            # ожидавшего своей очереди. Не оставляем фазу без доступных действий.
            self.turn_manager.advance_if_phase_complete()

        result.damage += pending_skin_damage
        if pending_skin_damage and unit.unit_id not in result.affected_target_ids:
            result.affected_target_ids = result.affected_target_ids + (unit.unit_id,)
        result.battle_finished = self.battle.is_finished
        result.winner = self.battle.winner

        return result

    def _finish_nadjiya_cold_blood_turn(self, unit) -> None:
        """Завершает единственный ход союзника под защитой Наджии."""
        protection = unit.effects.get("nadjiya_cold_blood")
        if protection is None or protection.source_id is None:
            return
        # Если Наджия выбрала саму себя, её собственное действие применения
        # защиты не должно тут же расходовать эффект.
        if protection.source_id == unit.unit_id and protection.skip_first_tick:
            return
        unit.effects.pop("nadjiya_cold_blood", None)
        nadjiya = self.battle.get_unit(protection.source_id)
        if nadjiya is None or not nadjiya.is_alive:
            return
        pending = nadjiya.effects.pop("nadjiya_snake_damage_pending", None)
        if pending is None or pending.power <= 0:
            return

        # Бонус хранится до следующей морозной змеи, а не до конца
        # ближайшего раунда: союзник мог уже сходить до применения защиты,
        # и тогда короткий таймер истекал бы раньше, чем Наджия успевала
        # использовать усиление.
        nadjiya.effects["nadjiya_snake_damage_boost"] = Effect(
            "nadjiya_snake_damage_boost", 999, pending.power // 2,
            nadjiya.unit_id, True,
        )

    def _execute_attack(
        self,
        action: ActionCommand,
    ) -> ActionResult:
        attacker = self.battle.get_unit(action.unit_id)

        # Особые базовые атаки выбирают цель иначе, чем обычные бойцы:
        # Тик и Динамайк могут выбрать любую цель напрямую, Поко поражает
        # всю вертикальную линию выбранной цели. Остальные остаются обычными.
        attack_type = action.attack_type
        if attack_type == "normal" and (attacker.side == "player" or self.battle.is_pvp) and attacker.fighter_name in {"Наджия"}:
            attack_type = "piercing"
        if attack_type == "normal" and (attacker.side == "player" or self.battle.is_pvp) and attacker.skin_name == "Бревновогодний Спайк":
            # Скин выбирает любую цель, а затем поражает всю её горизонталь.
            attack_type = "piercing"
        if attack_type == "normal" and (attacker.side == "player" or self.battle.is_pvp) and (
            attacker.fighter_name == "Вайт"
            or attacker.skin_name == "Кофейный Вайт"
        ):
            # Базовый Вайт и Кофейный Вайт бьют всех врагов без выбора цели.
            attack_type = "all"
        if attack_type == "normal" and (attacker.side == "player" or self.battle.is_pvp) and attacker.fighter_name in {"Байрон","Лу","Винс","Спайк","Честер","Айси","Скай"}:
            attack_type = "normal"
        if attack_type == "normal" and (attacker.side == "player" or self.battle.is_pvp) and attacker.fighter_name == "Вольт":
            level = attacker.effects.get("volt_level")
            attack_type = "direct" if level and level.power >= 3 else "normal"
        if attack_type == "normal" and (attacker.side == "player" or self.battle.is_pvp):
            if attacker.fighter_name in {"Тик", "Динамайк"}:
                attack_type = "direct"
            elif attacker.fighter_name == "Поко":
                attack_type = "column"

        available_targets = get_available_targets(
            self.battle,
            attacker,
            attack_type=attack_type,
        )

        if attack_type == "all":
            selected_target = None
        else:
            selected_target = next(
                (
                    unit for unit in available_targets
                    if unit.unit_id == action.target_id
                ),
                None,
            )

            if selected_target is None:
                raise ValueError(
                    "Выбранная цель недоступна для атаки."
                )

        targets = resolve_attack_targets(
            self.battle,
            attacker,
            selected_target,
            attack_type=attack_type,
        )

        if not targets:
            raise ValueError("Нет доступных целей для атаки.")

        # Активный скин заменяет A до обработки базовой механики новых бойцов.
        if (attacker.side == "player" or self.battle.is_pvp) and attacker.skin_name != "default":
            from game.skin_abilities import execute_skin_attack
            skin_result = execute_skin_attack(
                self.battle, attacker, selected_target, action.secondary_target_id
            )
            if skin_result is not None:
                if skin_result.kind != "charge":
                    self.battle.charge_super(attacker.unit_id)
                skin_result.battle_finished = self.battle.is_finished
                skin_result.winner = self.battle.winner
                return skin_result

        if (attacker.side == "player" or self.battle.is_pvp):
            from game.new_fighters import execute_attack
            custom_result = execute_attack(self.battle, attacker, selected_target, action.secondary_target_id)
            if custom_result is not None:
                self.battle.charge_super(attacker.unit_id)
                custom_result.battle_finished = self.battle.is_finished
                custom_result.winner = self.battle.winner
                return custom_result

        # Атака Пайпер масштабируется от расстояния до выбранной цели:
        # 10 урона на первой клетке и +8 за каждую следующую клетку.
        if (attacker.side == "player" or self.battle.is_pvp) and attacker.fighter_name == "Пайпер":
            distance = abs((attacker.position - 1) // 5 - (selected_target.position - 1) // 5) + abs((attacker.position - 1) % 5 - (selected_target.position - 1) % 5)
            damage = 10 + max(0, distance - 1) * 8
            dealt = self.battle.apply_attack_damage(attacker.unit_id, selected_target.unit_id, damage)
            self.battle.charge_super(attacker.unit_id)
            return self._result(unit_id=attacker.unit_id, kind="attack", target_id=selected_target.unit_id, damage=dealt, affected_target_ids=(selected_target.unit_id,) if dealt > 0 else ())

        # Три базовые атаки: ход запуска показывает 1/2, следующий тик
        # завершает зарядку (2/2) и сразу выполняет атаку. Активные скины выше заменяют эти базовые атаки своими A.
        charged_specs = {
            "Динамайк": ("dynamike_basic_charge", 48),
            "Фрэнк": ("frank_basic_charge", 50),
            "Тик": ("tick_basic_charge", 14),
        }
        if (attacker.side == "player" or self.battle.is_pvp) and attacker.fighter_name in charged_specs:
            event_kind, power = charged_specs[attacker.fighter_name]
            # Защита от повторного запуска зарядки тем же бойцом.
            if any(e.get("source_id") == attacker.unit_id and e.get("kind", "").endswith("_basic_charge") for e in self.battle.delayed_events):
                raise ValueError("Атака уже заряжается. Дождись её завершения.")
            self.battle.delayed_events.append({
                "kind": event_kind, "source_id": attacker.unit_id,
                "target_id": selected_target.unit_id,
                "side": attacker.side, "remaining_rounds": 1,
                "total_rounds": 2, "power": power,
            })
            return self._result(
                unit_id=attacker.unit_id, kind="charge",
                target_id=selected_target.unit_id,
            )

        total_damage = 0
        affected_target_ids = []
        movements = []
        is_past_robot = (
            attacker.side == "enemy"
            and attacker.fighter_name == "Робот из прошлого"
        )
        attack_damage = attacker.past_robot_damage if is_past_robot else attacker.attack

        for target in targets:
            # Помехи Робота из прошлого: один бросок на всю атаку по каждой
            # защищённой цели. При срабатывании отменяются все попадания этой атаки.
            interference = target.effects.get("interference") if (attacker.side == "player" or self.battle.is_pvp) else None
            if interference is not None and random.random() < interference.power / 100:
                continue
            # «Занавес» Мортиса: один шанс промаха на всю вражескую атаку,
            # а не отдельный бросок для каждого попадания многократной атаки.
            dodge = target.effects.get("dodge_chance") if (attacker.side == "enemy" or self.battle.is_pvp) else None
            if dodge is not None and random.random() < dodge.power / 100:
                continue
            if (attacker.side == "player" or self.battle.is_pvp) and attacker.fighter_name == "Ева":
                # Обычная атака Евы — три последовательных яйца с разным уроном.
                # Активный скин «Яблочная Ева» обрабатывается выше отдельно.
                hit_damages = (18, 12, 6)
            elif (attacker.side == "player" or self.battle.is_pvp) and attacker.fighter_name == "Шелли":
                same_row = (attacker.position - 1) // 5 == (target.position - 1) // 5
                same_column = (attacker.position - 1) % 5 == (target.position - 1) % 5
                shelly_damage = attack_damage * 150 // 100 if same_row or same_column else attack_damage
                hit_damages = (shelly_damage,) * attacker.attack_hits
            else:
                hit_damages = (attack_damage,) * attacker.attack_hits

            for hit_damage in hit_damages:
                damage = self.battle.apply_attack_damage(
                    attacker.unit_id, target.unit_id, hit_damage, check_dodge=False,
                )
                total_damage += damage
                if damage > 0 and target.unit_id not in affected_target_ids:
                    affected_target_ids.append(target.unit_id)
                if not target.is_alive:
                    break

        # Робот в мусорке отравляет цель успешной обычной атакой:
        # 2 хода по 8 урона. Повторное наложение обновляет яд, не складывает его.
        if attacker.side == "enemy" and attacker.fighter_name == "Робот в мусорке":
            for target in targets:
                if target.is_alive and target.unit_id in affected_target_ids:
                    self.battle.apply_poison(target.unit_id, duration=2, damage=8)

        # Запас возвращается к 10 только после атаки, которая действительно
        # нанесла урон. Если цель полностью защитилась/уклонилась, заряд остаётся.
        if is_past_robot and total_damage > 0:
            # Урон, полученный в ответ на эту атаку (например, отражением),
            # уже относится к следующему циклу накопления.
            received_during_attack = max(0, attacker.past_robot_damage - attack_damage)
            attacker.past_robot_damage = 10 + received_during_attack

        # Мортис после успешной обычной атаки делает шаг к фактически
        # поражённому противнику. Если клетка занята/за пределами поля — остаётся.
        if ((attacker.side == "player" or self.battle.is_pvp) and attacker.fighter_name == "Мортис"
                and affected_target_ids):
            movement = self.battle.move_one_step_toward(attacker.unit_id, affected_target_ids[0])
            if movement:
                movements.append(UnitMovement(attacker.unit_id, movement[0], movement[1]))

        self.battle.charge_super(attacker.unit_id)

        return self._result(
            unit_id=attacker.unit_id,
            kind="attack",
            target_id=selected_target.unit_id if selected_target else None,
            damage=total_damage,
            affected_target_ids=tuple(affected_target_ids),
            movements=tuple(movements),
        )

    def _execute_defend(
        self,
        action: ActionCommand,
    ) -> ActionResult:
        if action.shield_percent is None:
            raise ValueError("Не указан процент щита.")

        if action.shield_duration is None:
            raise ValueError("Не указана длительность щита.")

        actor = self.battle.get_unit(action.unit_id)
        # По согласованным правилам defend — обычное действие с защитой
        # самого применяющего бойца, а не передача щита союзнику.
        if action.target_id not in (None, action.unit_id):
            raise ValueError("Защитную способность можно применить только к себе.")
        target_id = action.unit_id

        applied = self.battle.apply_percent_shield(
            target_id=target_id,
            source_id=action.unit_id,
            duration=action.shield_duration,
            reduction_percent=action.shield_percent,
        )

        if not applied:
            raise ValueError("Не удалось наложить щит.")

        return self._result(
            unit_id=action.unit_id,
            kind="defend",
            target_id=target_id,
            shield_applied=True,
        )

    def _execute_defensive(self, action: ActionCommand) -> ActionResult:
        actor = self.battle.get_unit(action.unit_id)
        if actor is not None and actor.skin_name != "default":
            from game.skin_abilities import execute_skin_defense
            skin_result = execute_skin_defense(self.battle, action.unit_id, action.target_id)
            if skin_result is not None:
                # «Лассо» даёт дополнительное действие выбранному союзнику,
                # а не самому Лу. Сбрасываем отметку его прошлого действия.
                if skin_result.extra_action and skin_result.target_id is not None:
                    self.turn_manager.acted_unit_ids.discard(skin_result.target_id)
                    skin_result.extra_action = False
                return skin_result
        handler = self.defensive_handlers.get(actor.fighter_name)
        if handler is None:
            raise ValueError("Защитная способность этого бойца не подключена.")
        result = handler(self.battle, action.unit_id, action.target_id)
        if result.unit_id != action.unit_id:
            raise ValueError("Обработчик защитной способности вернул неверный ID бойца.")
        return result

    def _execute_ability(
        self,
        action: ActionCommand,
    ) -> ActionResult:
        if not action.ability_id:
            raise ValueError("Не указан ID способности.")

        handler = self.ability_handlers.get(action.ability_id)

        if handler is None:
            raise ValueError(
                f"Обработчик способности не зарегистрирован: "
                f"{action.ability_id}"
            )

        unit = self.battle.get_unit(action.unit_id)
        if "silence" in unit.effects:
            raise ValueError("Боец не может использовать суперспособность под запретом.")
        if self.battle.get_team_super_charge(unit.side) < 100:
            raise ValueError("Супер ещё не заряжен полностью.")

        result = handler(
            self.battle,
            action.unit_id,
            action.target_id,
        )

        if result.unit_id != action.unit_id:
            raise ValueError("Обработчик вернул неверный ID бойца.")

        import random
        # «Энергосберегающий»: 9% шанс сохранить 20% заряда после супера.
        saved = any(e.get("id") == "energy_saver" for e in unit.gear_effects) and random.random() < 0.09
        self.battle.reset_team_super_charge(20 if saved else 0, side=unit.side)
        return result

    def _result(
        self,
        unit_id: int,
        kind: ActionKind,
        target_id: int | None = None,
        damage: int = 0,
        shield_applied: bool = False,
        skipped: bool = False,
        affected_target_ids: tuple[int, ...] = (),
        movements: tuple[UnitMovement, ...] = (),
    ) -> ActionResult:
        return ActionResult(
            unit_id=unit_id,
            kind=kind,
            target_id=target_id,
            damage=damage,
            shield_applied=shield_applied,
            skipped=skipped,
            battle_finished=self.battle.is_finished,
            winner=self.battle.winner,
            affected_target_ids=affected_target_ids,
            movements=movements,
        )

