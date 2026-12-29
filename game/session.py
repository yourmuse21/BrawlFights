from dataclasses import dataclass, field
from copy import deepcopy
from game.battle import Battle, BattleUnit, Effect
from game.turn_manager import TurnManager
from game.action_executor import ActionExecutor, ActionCommand
from game.abilities import register_core_abilities, advance_delayed_events
from game.defensive_abilities import register_defensive_abilities
from game.new_fighters import register_new_fighters
from game.ai import EnemyAI, AIOption
from game.targeting import get_available_targets

def _parse_equipment_effects(raw):
    import json
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            return []
    if isinstance(raw, dict):
        raw = [raw]
    return [item for item in (raw or []) if isinstance(item, dict) and item.get("id")]


@dataclass
class BattleSession:
    user_id: int
    level: int
    battle: Battle
    turns: TurnManager
    executor: ActionExecutor
    ai: EnemyAI
    last_action: dict | None = None
    placement_complete: bool = False
    selected_placement_unit: int | None = None
    # Итог сохраняется до успешного обновления Telegram-сообщения.
    # Это не позволяет потерять завершённый бой или повторно выдать награды.
    completion_result: str | None = None
    mode: str = "campaign"
    roborrubka_turns: int = 0
    roborrubka_spawns: int = 0
    roborrubka_defeats_awarded: int = 0
    roborrubka_bosses_spawned: int = 0
    action_history: list[dict] = field(default_factory=list)

    def __setattr__(self, name, value):
        # Любое обновление последнего действия автоматически попадает
        # в короткий журнал, включая действия ИИ и автоматические эффекты.
        if name == "last_action" and value is not None:
            history = self.__dict__.get("action_history")
            if isinstance(history, list):
                history.append(deepcopy(value))
                del history[:-5]
        object.__setattr__(self, name, value)

    def confirm_placement(self) -> bool:
        """Завершает расстановку и гарантирует чистое начало хода игрока."""
        if self.placement_complete:
            return False
        players = self.battle.get_alive_units("player")
        if not players:
            raise ValueError("В команде нет живых бойцов.")
        if any(unit.position not in self.battle.PLAYER_POSITIONS for unit in players):
            raise ValueError("Все бойцы должны находиться в рядах 4–5.")
        self.placement_complete = True
        self.selected_placement_unit = None
        # Во время расстановки никто не должен расходовать действие.
        # Сбрасываем возможные остатки состояния, чтобы после подтверждения
        # каждый живой боец гарантированно появился в списке выбора.
        self.turns.current_side = "player"
        self.turns.acted_unit_ids.clear()
        return True

class BattleSessions:
    def __init__(self):
        self.sessions: dict[int, BattleSession] = {}

    def create(self,user_id,level,fighters):
        from game.campaign import get_campaign_level
        cfg=get_campaign_level(level)
        if cfg is None: raise ValueError("Такого уровня нет.")
        if not fighters: raise ValueError("У тебя пока нет бойцов.")
        # Уровень 8 — отдельное испытание Поко без Шелли и других бойцов.
        restrictions = cfg.get("player_restrictions", {})
        allowed = restrictions.get("allowed_fighters")
        blocked = set(restrictions.get("blocked_fighters", []))
        if allowed and any(f["name"] not in allowed for f in fighters):
            raise ValueError("На этом уровне разрешён только Поко.")
        if any(f["name"] in blocked for f in fighters):
            raise ValueError("Этот боец временно недоступен на данном уровне.")
        if level == 8 and (len(fighters) != 1 or fighters[0]["name"] != "Поко"):
            raise ValueError("Для уровня 8 нужна отдельная команда: только Поко.")
        battle = Battle(tutorial=cfg["tutorial"])
        battle.campaign_level = level
        # В обычном бою заряд составляет 9%; 30% действует только
        # на специальном обучающем уровне 3.
        battle.super_charge_per_attack = int(cfg.get("super_charge_per_attack", 30 if level == 3 else 9))
        player_units = []
        # На уровне 15 к трём бойцам активной команды может добавляться
        # временная Пайпер. На остальных уровнях лимит остаётся прежним.
        battle_team_limit = 4 if level == 15 else 3
        for i, fighter in enumerate(fighters[:battle_team_limit]):
            unit = BattleUnit(
                i + 1, fighter["name"], "player", 21 + i,
                int(fighter["base_health"]),
                int(fighter["base_attack"]),
                damage_bonus=int(fighter.get("weapon_damage_bonus", 0)),
                gear_effects=_parse_equipment_effects(fighter.get("equipment_effects", [])),
                skin_name=str(fighter.get("active_skin_name") or "default"),
            )
            battle.add_unit(unit)
            player_units.append(unit)

        # Координаты кампании соответствуют верхним двум рядам поля.
        # Игрок располагается в нижних двух рядах; уровень 11 зеркалит
        # позиции игроков по вертикали.
        enemy_id = 101
        for group in cfg.get("enemies", []):
            positions = group.get("positions", [])
            if group.get("dynamic") == "vertical_mirror_of_player_team":
                positions = [
                    (6 - ((unit.position - 1) // 5 + 1),
                     ((unit.position - 1) % 5) + 1)
                    for unit in player_units
                ]
            for index, (local_row, column) in enumerate(positions):
                global_row = local_row
                position = (global_row - 1) * 5 + column
                footprint = (position,)
                if group.get("occupies_multiple_cells"):
                    footprint = tuple(
                        ((row - 1) * 5 + col)
                        for row, col in group.get("positions", [])
                    )
                    if index > 0:
                        continue
                    position = footprint[len(footprint) // 2]
                # Не допускаем наложения сущностей на поле.
                if any(battle.get_unit_at(cell) is not None for cell in footprint):
                    raise ValueError(
                        f"На уровне {level} две сущности назначены на одну клетку."
                    )
                # Все роботы обязаны иметь точные характеристики в ENEMY_STATS.
                # Starr Drop — отдельный объект; до уточнения его HP сохраняем
                # прежнее техническое значение только для этого объекта.
                if "health" not in group:
                    if group["kind"] == "Старр Дроп":
                        enemy_health = 150 + level * 24
                    else:
                        raise ValueError(f"Не заданы характеристики врага: {group['kind']}")
                else:
                    enemy_health = int(group["health"])
                battle.add_unit(BattleUnit(
                    enemy_id, group["kind"], "enemy", position,
                    enemy_health, int(group.get("attack", 0)),
                    occupied_positions=footprint,
                    attack_hits=int(group.get("attack_hits", 1)),
                ))
                if group["kind"] == "Старр Дроп":
                    battle.starr_drop_unit_id = enemy_id
                    battle.poko_rescue_on_drop = level == 5
                if group["kind"] == "Робот-босс":
                    battle.victory_on_boss_death = enemy_id
                if group["kind"] == "Робот из прошлого" and level == 8:
                    battle.special_turn_limits[enemy_id] = 7
                enemy_id += 1
        turns=TurnManager(battle)
        executor=ActionExecutor(battle,turns)
        register_core_abilities(executor, {
            "shelly_super": 70, "shelly_splash": 35,
            "el_primo_super": 55, "piper_super": 55,
            "poco_heal_amount": 95, "mortis_super": 50,
            "frank_super": 105, "frank_stun_duration": 2,
        })
        register_defensive_abilities(executor)
        register_new_fighters(executor)
        self.sessions[user_id]=BattleSession(user_id,level,battle,turns,executor,EnemyAI())
        return self.sessions[user_id]

    def create_sandbox_empty(self, user_id):
        """Создаёт пустое изолированное поле 5×5 для ручной расстановки."""
        battle = Battle(tutorial=False)
        battle.campaign_level = 3
        battle.super_charge_per_attack = 9
        battle.reset_team_super_charge(100)
        turns = TurnManager(battle)
        executor = ActionExecutor(battle, turns)
        register_core_abilities(executor, {
            "shelly_super": 70, "shelly_splash": 35,
            "el_primo_super": 55, "piper_super": 55,
            "poco_heal_amount": 95, "mortis_super": 50,
            "frank_super": 105, "frank_stun_duration": 2,
        })
        register_defensive_abilities(executor)
        register_new_fighters(executor)
        session = BattleSession(user_id, 3, battle, turns, executor, EnemyAI(),
                                placement_complete=True, mode="sandbox")
        self.sessions[user_id] = session
        return session

    def add_sandbox_unit(self, user_id, side, choice, position):
        """Добавляет выбранного бойца или противника в заданную клетку."""
        from game.campaign import ENEMY_STATS
        session = self.get(user_id)
        if session is None or session.mode != "sandbox":
            raise ValueError("Активная песочница не найдена.")
        battle = session.battle
        if side not in {"player", "enemy"}:
            raise ValueError("Неизвестная сторона.")
        position = int(position)
        if not 1 <= position <= 25:
            raise ValueError("Клетка должна находиться в пределах поля 1–25.")
        if battle.get_unit_at(position) is not None:
            raise ValueError("Эта клетка уже занята.")
        if side == "player":
            if not isinstance(choice, dict) or not choice.get("name"):
                raise ValueError("Не удалось определить бойца.")
            name = str(choice["name"])
            unit_id = max((u.unit_id for u in battle.units.values() if u.side == "player"), default=0) + 1
            unit = BattleUnit(unit_id, name, "player", position,
                              int(choice["base_health"]), int(choice["base_attack"]),
                              skin_name=str(choice.get("active_skin_name") or "default"))
        else:
            name = str(choice)
            stats = ENEMY_STATS.get(name)
            if stats is None:
                raise ValueError("Такого противника нет в каталоге.")
            unit_id = max((u.unit_id for u in battle.units.values() if u.side == "enemy"), default=100) + 1
            unit = BattleUnit(unit_id, name, "enemy", position,
                              int(stats["health"]), int(stats["attack"]),
                              attack_hits=int(stats.get("attack_hits", 1)))
        battle.add_unit(unit)
        battle.reset_team_super_charge(100)
        return unit

    def create_sandbox(self, user_id, fighter, enemy):
        """Создаёт изолированный тестовый бой: один выбранный боец против одного врага."""
        from game.campaign import ENEMY_STATS
        if not fighter or not enemy:
            raise ValueError("Нужно выбрать бойца и противника.")
        enemy_stats = ENEMY_STATS.get(enemy)
        if enemy_stats is None:
            raise ValueError("Такого противника нет в каталоге песочницы.")

        battle = Battle(tutorial=False)
        battle.campaign_level = 3
        battle.super_charge_per_attack = 9
        player_unit = BattleUnit(
            1, fighter["name"], "player", 21,
            int(fighter["base_health"]), int(fighter["base_attack"]),
            skin_name=str(fighter.get("active_skin_name") or "default"),
        )
        enemy_unit = BattleUnit(
            101, enemy, "enemy", 5,
            int(enemy_stats["health"]), int(enemy_stats["attack"]),
            attack_hits=int(enemy_stats.get("attack_hits", 1)),
        )
        battle.add_unit(player_unit)
        battle.add_unit(enemy_unit)
        battle.reset_team_super_charge(100)

        turns = TurnManager(battle)
        executor = ActionExecutor(battle, turns)
        register_core_abilities(executor, {
            "shelly_super": 70, "shelly_splash": 35,
            "el_primo_super": 55, "piper_super": 55,
            "poco_heal_amount": 95, "mortis_super": 50,
            "frank_super": 105, "frank_stun_duration": 2,
        })
        register_defensive_abilities(executor)
        register_new_fighters(executor)
        session = BattleSession(
            user_id, 3, battle, turns, executor, EnemyAI(),
            placement_complete=True, mode="sandbox",
        )
        self.sessions[user_id] = session
        return session

    def create_roborrubka(self, user_id, fighters):
        """Создаёт бесконечный бой на базе стандартной боевой системы."""
        import random
        from game.campaign import ENEMY_STATS
        s = self.create(user_id, 25, fighters)
        b = s.battle
        for unit_id in [u.unit_id for u in b.get_alive_units("enemy")]:
            b.units.pop(unit_id, None)
        b.endless_mode = True
        b.victory_on_boss_death = None
        s.mode = "roborrubka"
        s.placement_complete = True
        s.roborrubka_turns = 0
        s.roborrubka_spawns = 0
        s.roborrubka_defeats_awarded = 0
        s.roborrubka_bosses_spawned = 0
        pool = [name for name in ENEMY_STATS if name not in {"Робот-босс", "Кайдзю"}]
        for pos in (1, 3, 5):
            self._spawn_roborrubka_robot(s, random.choice(pool), pos, scaling=False)
        s.roborrubka_spawns = 3
        return s

    @staticmethod
    def _spawn_roborrubka_robot(s, name, position, scaling=True):
        import random
        from game.campaign import ENEMY_STATS
        from game.battle import BattleUnit
        stats = ENEMY_STATS[name]
        spawn_number = s.roborrubka_spawns + 1
        bonus_steps = max(0, (spawn_number - 1) // 3) if scaling else 0
        multiplier = 1 + bonus_steps * 0.15
        health = max(1, int(stats["health"] * multiplier))
        attack = max(0, int(stats["attack"] * multiplier))
        unit_id = max(s.battle.units.keys(), default=100) + 1
        # Сначала ищем свободную клетку в верхних двух рядах.
        candidates = [cell for cell in range(1, 11) if s.battle.get_unit_at(cell) is None]
        if not candidates:
            candidates = [cell for cell in range(11, 16) if s.battle.get_unit_at(cell) is None]
        if not candidates:
            return None
        pos = position if position in candidates else random.choice(candidates)
        s.battle.add_unit(BattleUnit(
            unit_id, name, "enemy", pos, health, attack,
            attack_hits=int(stats.get("attack_hits", 1)),
        ))
        if scaling:
            s.roborrubka_spawns += 1
        return unit_id

    def process_roborrubka_progress(self, s):
        """Выдаёт награды и запускает новую волну, когда поле полностью очищено."""
        if s.mode != "roborrubka" or s.battle.is_finished:
            return 0

        import random
        defeated_all = sum(
            1 for u in s.battle.units.values()
            if u.side == "enemy" and not u.is_alive and not u.is_summon
        )
        # Босс не входит в счётчик пяти обычных роботов для следующего босса.
        defeated_regular = sum(
            1 for u in s.battle.units.values()
            if u.side == "enemy" and not u.is_alive and not u.is_summon
            and u.fighter_name != "Робот-босс"
        )

        # Starr Drop выдаётся за каждые три побеждённых противника, включая босса.
        drops = max(0, defeated_all // 3 - s.roborrubka_defeats_awarded // 3)
        if drops:
            s.roborrubka_defeats_awarded += drops * 3

        # За каждые пять обычных роботов полагается один босс.
        # Если порог достигнут, босс присоединяется к текущей активной тройке
        # (или к новой тройке сразу после её появления), а не теряется до
        # следующего полного очищения поля.
        due_bosses = defeated_regular // 5
        if not s.battle.get_alive_units("enemy"):
            from game.campaign import ENEMY_STATS
            pool = [name for name in ENEMY_STATS if name not in {"Робот-босс", "Кайдзю"}]

            # Поле очищено: немедленно создаём новую тройку случайных роботов.
            for _ in range(3):
                self._spawn_roborrubka_robot(s, random.choice(pool), None, scaling=True)

        # Проверяем порог отдельно от очистки поля: если пять обычных роботов
        # побеждены уже во время текущей волны, босс всё равно присоединится.
        while s.roborrubka_bosses_spawned < due_bosses:
            from game.campaign import ENEMY_STATS
            from game.battle import BattleUnit
            candidates = [cell for cell in range(1, 16) if s.battle.get_unit_at(cell) is None]
            if not candidates:
                break
            stats = ENEMY_STATS["Робот-босс"]
            unit_id = max(s.battle.units.keys(), default=100) + 1
            s.battle.add_unit(BattleUnit(
                unit_id, "Робот-босс", "enemy", random.choice(candidates),
                int(stats["health"]), int(stats["attack"]),
            ))
            s.roborrubka_bosses_spawned += 1

        self.ensure_roborrubka_enemy(s)
        return drops

    def ensure_roborrubka_enemy(self, s):
        """Возвращает очередь игроку, если противников временно нет."""
        if s.mode != "roborrubka" or s.battle.is_finished:
            return None
        if not s.battle.get_alive_units("enemy") and s.turns.current_side == "enemy":
            s.turns.current_side = "player"
            s.turns.acted_unit_ids.clear()
        return None

    def get(self,user_id):
        return self.sessions.get(user_id)

    def export(self, user_id):
        s = self.get(user_id)
        if s is None:
            return None
        b, t = s.battle, s.turns
        return {
            "campaign_level": b.campaign_level,
            "endless_mode": b.endless_mode,
            "formation_version": 2,
            "victory_on_boss_death": b.victory_on_boss_death,
            "starr_drop_unit_id": b.starr_drop_unit_id,
            "poko_rescue_on_drop": b.poko_rescue_on_drop,
            "special_turn_limits": b.special_turn_limits,
            "unit_action_counts": b.unit_action_counts,
            "lucky_drop_earned": b.lucky_drop_earned,
            "last_action": s.last_action,
            "action_history": s.action_history,
            "placement_complete": s.placement_complete,
            "selected_placement_unit": s.selected_placement_unit,
            "completion_result": s.completion_result,
            "mode": s.mode,
            "roborrubka_turns": s.roborrubka_turns,
            "roborrubka_spawns": s.roborrubka_spawns,
            "roborrubka_defeats_awarded": s.roborrubka_defeats_awarded,
            "roborrubka_bosses_spawned": s.roborrubka_bosses_spawned,
            "delayed_events": b.delayed_events,
            "last_attacker_id": getattr(b, "last_attacker_id", None),
            "last_enemy_attacker_id": getattr(b, "last_enemy_attacker_id", None),
            "units": [{
                "unit_id": u.unit_id, "fighter_name": u.fighter_name,
                "side": u.side, "position": u.position,
                "max_health": u.max_health, "attack": u.attack,
                "damage_bonus": u.damage_bonus,
                "gear_effects": u.gear_effects,
                "attack_hits": u.attack_hits,
                "rage_active": u.rage_active,
                "past_robot_damage": u.past_robot_damage,
                "skin_name": u.skin_name,
                "is_summon": u.is_summon,
                "current_health": u.current_health,
                "super_charge": u.super_charge, "is_alive": u.is_alive,
                "occupied_positions": list(u.occupied_positions),
                "effects": {name: {"name": e.name, "duration": e.duration,
                    "power": e.power, "source_id": e.source_id,
                    "round_based": e.round_based, "skip_first_tick": e.skip_first_tick,
                    "max_power": e.max_power}
                    for name, e in u.effects.items()}
            } for u in b.units.values()],
            "tutorial": b.tutorial,
            "super_charge_per_attack": b.super_charge_per_attack,
            "team_super_charge": b.get_team_super_charge(),
            "is_finished": b.is_finished,
            "winner": b.winner, "current_side": t.current_side,
            "round_number": t.round_number,
            "acted_unit_ids": sorted(t.acted_unit_ids),
        }

    def restore(self, user_id, level, data):
        battle = Battle(tutorial=bool(data.get("tutorial", False)))
        battle.campaign_level = int(data.get("campaign_level", level))
        battle.endless_mode = bool(data.get("endless_mode", False))
        # Сохраняем специальную скорость заряда обучающего уровня 3.
        # Для старых снимков используем правило кампании как fallback.
        battle.super_charge_per_attack = int(
            data.get("super_charge_per_attack", 30 if battle.campaign_level == 3 else 9)
        )
        if not 0 <= battle.super_charge_per_attack <= 100:
            raise ValueError("В сохранении указана некорректная скорость заряда супера.")
        battle.victory_on_boss_death = data.get("victory_on_boss_death")
        battle.starr_drop_unit_id = data.get("starr_drop_unit_id")
        battle.poko_rescue_on_drop = bool(data.get("poko_rescue_on_drop", False))
        battle.lucky_drop_earned = bool(data.get("lucky_drop_earned", False))
        battle.delayed_events = list(data.get("delayed_events", []))
        battle.last_attacker_id = data.get("last_attacker_id")
        battle.last_enemy_attacker_id = data.get("last_enemy_attacker_id")
        battle.special_turn_limits = {int(k): int(v) for k, v in data.get("special_turn_limits", {}).items()}
        battle.unit_action_counts = {int(k): int(v) for k, v in data.get("unit_action_counts", {}).items()}
        old_formation = int(data.get("formation_version", 1)) < 2
        for item in data.get("units", []):
            # Старые снимки не содержали occupied_positions — для них
            # восстанавливаем обычную одноклеточную сущность.
            position = int(item["position"])
            footprint = tuple(map(int, item.get("occupied_positions", [position])))
            if old_formation:
                def flip_row(cell):
                    row = (cell - 1) // 5 + 1
                    col = (cell - 1) % 5 + 1
                    return (6 - row - 1) * 5 + col
                position = flip_row(position)
                footprint = tuple(flip_row(cell) for cell in footprint)
            if not footprint:
                raise ValueError("У сущности в сохранении отсутствуют занятые клетки.")
            if len(set(footprint)) != len(footprint):
                raise ValueError("В сохранении повторяются занятые клетки сущности.")
            if any(not 1 <= cell <= 25 for cell in footprint):
                raise ValueError("В сохранении найдена занятая клетка вне поля 1–25.")
            if position not in footprint:
                raise ValueError("Основная позиция сущности не входит в её область клеток.")

            current_health = int(item["current_health"])
            saved_alive = bool(item.get("is_alive", current_health > 0))
            if saved_alive != (current_health > 0):
                raise ValueError("В сохранении не совпадают состояние бойца и его здоровье.")

            unit = BattleUnit(
                unit_id=int(item["unit_id"]), fighter_name=item["fighter_name"],
                side=item["side"], position=position,
                max_health=int(item["max_health"]),
                attack=int(item["attack"]),
                current_health=current_health,
                super_charge=int(item.get("super_charge", 0)),
                occupied_positions=footprint,
                damage_bonus=int(item.get("damage_bonus", 0)),
                gear_effects=_parse_equipment_effects(item.get("gear_effects", [])),
                attack_hits=int(item.get("attack_hits", 1)),
                rage_active=bool(item.get("rage_active", False)),
                past_robot_damage=int(item.get("past_robot_damage", 10)),
                skin_name=str(item.get("skin_name") or "default"),
                is_summon=bool(item.get("is_summon", False)),
            )
            unit.effects = {name: Effect(**effect) for name, effect in item.get("effects", {}).items()}
            # Battle.add_unit проверяет пересечения полных footprint'ов
            # живых сущностей, а не только их центральных позиций.
            battle.add_unit(unit)
        legacy_team_charge = min(100, sum(
            int(item.get("super_charge", 0))
            for item in data.get("units", [])
            if item.get("side") == "player"
        ))
        battle.reset_team_super_charge(int(data.get("team_super_charge", legacy_team_charge)))
        battle.is_finished = bool(data.get("is_finished", False))
        battle.winner = data.get("winner")
        turns = TurnManager(battle)
        turns.current_side = data.get("current_side", "player")
        turns.round_number = int(data.get("round_number", 1))
        turns.acted_unit_ids = set(map(int, data.get("acted_unit_ids", [])))
        executor = ActionExecutor(battle, turns)
        register_core_abilities(executor, {
            "shelly_super": 70, "shelly_splash": 35,
            "el_primo_super": 55, "piper_super": 55,
            "poco_heal_amount": 95, "mortis_super": 50,
            "frank_super": 105, "frank_stun_duration": 2,
        })
        register_defensive_abilities(executor)
        register_new_fighters(executor)
        session = BattleSession(
            user_id, int(level), battle, turns, executor, EnemyAI(),
            last_action=data.get("last_action"),
            placement_complete=bool(data.get("placement_complete", True)),
            selected_placement_unit=data.get("selected_placement_unit"),
            completion_result=data.get("completion_result"),
            mode=data.get("mode", "campaign"),
            roborrubka_turns=int(data.get("roborrubka_turns", 0)),
            roborrubka_spawns=int(data.get("roborrubka_spawns", 0)),
            roborrubka_defeats_awarded=int(data.get("roborrubka_defeats_awarded", 0)),
            roborrubka_bosses_spawned=int(data.get("roborrubka_bosses_spawned", 0)),
            action_history=data.get("action_history") or ([data["last_action"]] if data.get("last_action") else []),
        )
        self.sessions[user_id] = session
        return session

    @staticmethod
    def _remember_action(session, result):
        session.last_action = {
            "unit_id": result.unit_id,
            "kind": result.kind,
            "target_id": result.target_id,
            "damage": result.damage,
            "affected_target_ids": list(result.affected_target_ids),
            "skipped": result.skipped,
            "shield_applied": result.shield_applied,
            "description": result.description,
            "charge_name": result.charge_name,
            "charge_total": result.charge_total,
        }

    def end_player_turn(self, user_id):
        """Завершает ход игрока и запускает обычную фазу противников."""
        s = self.get(user_id)
        if s is None:
            raise ValueError("Активный бой не найден.")
        s.turns.end_current_phase()
        # Таймеры противников продвигаются только при переходе к их фазе.
        resolved_charges = advance_delayed_events(s.battle, side="enemy")
        for resolved in resolved_charges:
            source_id = resolved.get("unit_id")
            if source_id is not None:
                # Зарядка завершилась в начале собственного хода врага:
                # этот ход уже потрачен на подготовленную способность.
                s.turns.acted_unit_ids.add(int(source_id))
        if resolved_charges:
            s.last_action = resolved_charges[-1]
        s.battle.tick_round_effects("enemy")
        self._run_enemy_phase(s)
        return s

    def act(self,user_id,unit_id,target_id,secondary_target_id=None,followup_super_target_id=None):
        s=self.get(user_id)
        if s is None: raise ValueError("Активный бой не найден.")
        followup_ability_id = "nadjiya_super" if followup_super_target_id is not None else None
        result=s.executor.execute(ActionCommand(
            unit_id=unit_id, kind="attack", target_id=target_id,
            secondary_target_id=secondary_target_id,
            followup_ability_id=followup_ability_id,
            followup_target_id=followup_super_target_id,
        ))
        self._remember_action(s, result)
        self._run_enemy_phase(s)
        return result,s

    @staticmethod
    def _boss_summon_positions(battle, boss):
        """Свободные клетки по соседству с роботом-боссом."""
        candidates = set()
        for cell in boss.occupied_positions:
            row, col = divmod(cell - 1, 5)
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1),
                           (-1, -1), (-1, 1), (1, -1), (1, 1)):
                nr, nc = row + dr, col + dc
                if 0 <= nr < 5 and 0 <= nc < 5:
                    pos = nr * 5 + nc + 1
                    if battle.get_unit_at(pos) is None:
                        candidates.add(pos)
        return sorted(candidates)

    def _enemy_special_options(self, battle, enemy):
        if enemy.fighter_name == "Робот-босс":
            options = [AIOption(kind="ability", ability_id="robot_boss_rockets")]
            if self._boss_summon_positions(battle, enemy):
                options.append(AIOption(kind="ability", ability_id="robot_boss_summon"))
            return options
        if enemy.fighter_name == "Робот-собачка":
            targets = [u.unit_id for u in battle.get_alive_units("player") if not u.is_summon]
            options = []
            if targets:
                options.append(AIOption(kind="ability", ability_id="dog_steel_dash", target_ids=targets))
            return options
        if enemy.fighter_name == "Робот из прошлого":
            allies = [u.unit_id for u in battle.get_alive_units("enemy")
                      if not u.is_summon and "interference" not in u.effects]
            options = [AIOption(kind="attack")]
            if allies:
                options.append(AIOption(kind="ability", ability_id="past_robot_interference", target_ids=allies))
            return options
        if enemy.fighter_name == "Робот-пирог":
            targets = [u.unit_id for u in get_available_targets(battle, enemy, attack_type="normal")]
            allies_to_heal = [
                u.unit_id for u in battle.get_alive_units("enemy")
                if u.unit_id != enemy.unit_id and u.current_health < u.max_health
            ]
            options = [AIOption(kind="attack")]
            if targets and enemy.current_health < enemy.max_health:
                options.append(AIOption(kind="ability", ability_id="pie_self_heal", target_ids=targets))
            if allies_to_heal:
                options.append(AIOption(kind="ability", ability_id="pie_ally_heal", target_ids=allies_to_heal))
            return options
        if enemy.fighter_name == "Кайдзю":
            # У Кайдзю нет базовой атаки (attack=0): его действия — только
            # прыжок A и укус Z. Не добавляем нулевую обычную атаку в выбор ИИ.
            targets = [u.unit_id for u in battle.get_alive_units("player") if not u.is_summon]
            options = [AIOption(kind="ability", ability_id="kaiju_jump")]
            if targets:
                options.append(AIOption(kind="ability", ability_id="kaiju_bite", target_ids=targets))
            return options
        if enemy.fighter_name == "Робот-стрелок 2":
            targets = [u.unit_id for u in battle.get_alive_units("player") if not u.is_summon]
            vulnerable_targets = [
                u.unit_id for u in battle.get_alive_units("player")
                if not u.is_summon and "damage_taken_up" not in u.effects
                and "negative_immunity" not in u.effects
            ]
            options = [AIOption(kind="attack")]
            if targets:
                options.append(AIOption(kind="ability", ability_id="robot_shooter2_charge", target_ids=targets))
            if vulnerable_targets:
                options.append(AIOption(kind="ability", ability_id="robot_shooter2_vulnerability", target_ids=vulnerable_targets))
            return options
        return None

    def _start_enemy_special(self, s, enemy, action):
        """Запускает выбранную ИИ способность; зарядка расходует собственные ходы врага."""
        b = s.battle
        ability_id = action.ability_id
        if ability_id == "past_robot_interference":
            from game.battle import Effect
            target = b.get_unit(action.target_id)
            if target is None or not target.is_alive or target.side != "enemy" or target.is_summon:
                return {"unit_id": enemy.unit_id, "kind": "wait", "target_id": None,
                        "damage": 0, "affected_target_ids": [], "skipped": True, "shield_applied": False}
            target.effects["interference"] = Effect(
                name="interference", duration=2, power=30, source_id=enemy.unit_id,
                skip_first_tick=True,
            )
            return {"unit_id": enemy.unit_id, "kind": "ability", "target_id": target.unit_id,
                    "damage": 0, "affected_target_ids": [target.unit_id],
                    "skipped": False, "shield_applied": False}
        if ability_id == "pie_self_heal":
            target = b.get_unit(action.target_id)
            if target is None or not target.is_alive or target.side != "player":
                return {"unit_id": enemy.unit_id, "kind": "wait", "target_id": None,
                        "damage": 0, "healed": 0, "affected_target_ids": [], "skipped": True, "shield_applied": False}
            available = get_available_targets(b, enemy, attack_type="normal")
            if target not in available:
                return {"unit_id": enemy.unit_id, "kind": "wait", "target_id": None,
                        "damage": 0, "healed": 0, "affected_target_ids": [], "skipped": True, "shield_applied": False}
            dealt = b.apply_attack_damage(enemy.unit_id, target.unit_id, enemy.attack)
            healed = b.heal(enemy.unit_id, dealt * 20 // 100)
            return {"unit_id": enemy.unit_id, "kind": "attack", "target_id": target.unit_id,
                    "damage": dealt, "healed": healed,
                    "affected_target_ids": [target.unit_id] if dealt > 0 else [],
                    "skipped": False, "shield_applied": False}
        if ability_id == "pie_ally_heal":
            target = b.get_unit(action.target_id)
            if target is None or not target.is_alive or target.side != "enemy" or target.unit_id == enemy.unit_id:
                return {"unit_id": enemy.unit_id, "kind": "wait", "target_id": None,
                        "damage": 0, "healed": 0, "affected_target_ids": [], "skipped": True, "shield_applied": False}
            healed = b.heal(target.unit_id, 35)
            return {"unit_id": enemy.unit_id, "kind": "heal", "target_id": target.unit_id,
                    "damage": 0, "healed": healed,
                    "affected_target_ids": [target.unit_id] if healed > 0 else [],
                    "skipped": False, "shield_applied": False}
        if ability_id == "dog_steel_dash":
            target = b.get_unit(action.target_id)
            if target is None or not target.is_alive or target.side != "player":
                return {"unit_id": enemy.unit_id, "kind": "wait", "target_id": None,
                        "damage": 0, "affected_target_ids": [], "skipped": True, "shield_applied": False}
            movement = b.move_one_step_toward(enemy.unit_id, target.unit_id)
            damage = b.apply_attack_damage(enemy.unit_id, target.unit_id, enemy.attack)
            return {"unit_id": enemy.unit_id, "kind": "attack", "target_id": target.unit_id,
                    "damage": damage, "affected_target_ids": [target.unit_id] if damage > 0 else [],
                    "skipped": False, "shield_applied": False,
                    "movement": {"from": movement[0], "to": movement[1]} if movement else None}
        if ability_id == "robot_boss_rockets":
            b.delayed_events.append({
                "kind": "robot_boss_rockets_charge", "source_id": enemy.unit_id,
                "side": "enemy", "remaining_rounds": 1, "total_rounds": 2,
                "skip_first_tick": True,
            })
            return {"unit_id": enemy.unit_id, "kind": "charge", "target_id": None,
                    "charge_name": "ракетного залпа", "charge_total": 2,
                    "damage": 0, "affected_target_ids": [], "skipped": False, "shield_applied": False}
        if ability_id == "robot_boss_summon":
            free = self._boss_summon_positions(b, enemy)
            if not free:
                return {"unit_id": enemy.unit_id, "kind": "wait", "target_id": None,
                        "damage": 0, "affected_target_ids": [], "skipped": True, "shield_applied": False}
            import random
            summon_id = max(b.units, default=100) + 1
            summon = BattleUnit(summon_id, "Робот-стрелок", "enemy",
                                random.choice(free), 60, 15)
            b.add_unit(summon)
            # Призванный стрелок начинает действовать со следующей фазы врагов.
            s.turns.acted_unit_ids.add(summon_id)
            return {"unit_id": enemy.unit_id, "kind": "ability", "target_id": summon_id,
                    "damage": 0, "affected_target_ids": [summon_id], "skipped": False, "shield_applied": False}
        if ability_id == "kaiju_jump":
            b.delayed_events.append({
                "kind": "kaiju_jump_charge", "source_id": enemy.unit_id,
                "side": "enemy", "remaining_rounds": 2, "total_rounds": 3,
                "skip_first_tick": True,
            })
            return {"unit_id": enemy.unit_id, "kind": "charge", "target_id": None,
                    "charge_name": "прыжка", "charge_total": 3,
                    "damage": 0, "affected_target_ids": [], "skipped": False, "shield_applied": False}
        if ability_id == "kaiju_bite":
            b.delayed_events.append({
                "kind": "kaiju_bite_charge", "source_id": enemy.unit_id,
                "target_id": action.target_id, "side": "enemy",
                "remaining_rounds": 1, "total_rounds": 2, "skip_first_tick": True,
            })
            return {"unit_id": enemy.unit_id, "kind": "charge", "target_id": action.target_id,
                    "charge_name": "укуса", "charge_total": 2,
                    "damage": 0, "affected_target_ids": [], "skipped": False, "shield_applied": False}
        if ability_id == "robot_shooter2_charge":
            b.delayed_events.append({
                "kind": "robot_shooter2_charge", "source_id": enemy.unit_id,
                "target_id": action.target_id, "side": "enemy",
                "remaining_rounds": 1, "total_rounds": 2, "skip_first_tick": True,
            })
            return {"unit_id": enemy.unit_id, "kind": "charge", "target_id": action.target_id,
                    "charge_name": "прицельной атаки", "charge_total": 2,
                    "damage": 0, "affected_target_ids": [], "skipped": False, "shield_applied": False}
        if ability_id == "robot_shooter2_vulnerability":
            from game.battle import Effect
            target = b.get_unit(action.target_id) if action.target_id is not None else None
            if target is None or not target.is_alive or target.side != "player" or target.is_summon:
                return {"unit_id": enemy.unit_id, "kind": "wait", "target_id": None,
                        "damage": 0, "affected_target_ids": [], "skipped": True, "shield_applied": False}
            b._apply_effect(target.unit_id, Effect(
                name="damage_taken_up", duration=2, power=25,
                source_id=enemy.unit_id, round_based=True, skip_first_tick=True,
            ))
            return {"unit_id": enemy.unit_id, "kind": "ability", "target_id": target.unit_id,
                    "damage": 0, "affected_target_ids": [target.unit_id],
                    "skipped": False, "shield_applied": False}
        raise ValueError(f"Неизвестная способность противника: {ability_id}")

    def _run_enemy_phase(self, s):
        b, t = s.battle, s.turns
        enemy_phase_started = t.current_side == "enemy"
        if enemy_phase_started and s.mode == "roborrubka":
            s.roborrubka_turns += 1
            if s.roborrubka_turns % 4 == 0:
                import random
                from game.campaign import ENEMY_STATS
                pool = [name for name in ENEMY_STATS if name not in {"Робот-босс", "Кайдзю"}]
                spawned = self._spawn_roborrubka_robot(s, random.choice(pool), None, scaling=True)
                if spawned is None:
                    s.roborrubka_turns -= 1
        s.ai.begin_turn()

        # Каждый проход либо выполняет действие, либо закрывает ход одного
        # противника без доступного действия. Поэтому цикл конечен и не требует
        # искусственного лимита в 10 врагов.
        while not b.is_finished and t.current_side == "enemy":
            pending = t.get_pending_units()

            if not pending:
                break

            enemy = pending[0]

            # Отложенный удар Секретного Агента Вольта срабатывает в начале
            # следующего хода цели, в том числе перед зарядкой/особой способностью.
            pending_skin_damage = 0
            pending_skin_strike = enemy.effects.pop("volt_delayed_strike", None)
            if pending_skin_strike is not None:
                source = b.get_unit(pending_skin_strike.source_id)
                if source is not None and source.is_alive:
                    pending_skin_damage = b.apply_attack_damage(
                        source.unit_id, enemy.unit_id, pending_skin_strike.power
                    )
                else:
                    pending_skin_damage = b.apply_damage(
                        enemy.unit_id, pending_skin_strike.power
                    )
                if not enemy.is_alive:
                    s.last_action = {
                        "unit_id": pending_skin_strike.source_id or enemy.unit_id,
                        "kind": "attack", "target_id": enemy.unit_id,
                        "damage": pending_skin_damage,
                        "affected_target_ids": [enemy.unit_id] if pending_skin_damage else [],
                        "skipped": False, "shield_applied": False,
                        "description": "Отложенный удар Секретного Агента Вольта",
                    }
                    continue

            # Заряжаемая способность босса/Кайдзю автоматически занимает
            # следующий собственный ход. Оглушение ставит зарядку на паузу.
            active_charge = next((event for event in b.delayed_events
                if event.get("source_id") == enemy.unit_id and event.get("kind") in {
                    "robot_boss_rockets_charge", "kaiju_jump_charge", "kaiju_bite_charge",
                    "robot_shooter2_charge",
                }), None)
            if active_charge is not None:
                stunned = b.consume_stun(enemy.unit_id)
                if stunned:
                    active_charge["pause_next_tick"] = True
                t.complete_action(enemy.unit_id)
                if enemy.is_alive:
                    b.tick_effects(enemy.unit_id)
                s.last_action = {
                    "unit_id": enemy.unit_id, "kind": "charge",
                    "target_id": active_charge.get("target_id"), "charge_continuation": True,
                    "charge_name": {
                        "robot_boss_rockets_charge": "ракетного залпа",
                        "kaiju_jump_charge": "прыжка",
                        "kaiju_bite_charge": "укуса",
                        "robot_shooter2_charge": "прицельной атаки",
                    }.get(active_charge.get("kind"), "атаки"),
                    "charge_total": active_charge.get("total_rounds", 2),
                    "damage": pending_skin_damage, "affected_target_ids": [enemy.unit_id] if pending_skin_damage else [], "skipped": stunned,
                    "shield_applied": False,
                }
                continue

            # До начала новой способности оглушённый противник тоже
            # обязан пропустить действие (как при обычной атаке).
            if b.consume_stun(enemy.unit_id):
                t.complete_action(enemy.unit_id)
                if enemy.is_alive:
                    b.tick_effects(enemy.unit_id)
                s.last_action = {
                    "unit_id": enemy.unit_id, "kind": "wait",
                    "target_id": None, "damage": pending_skin_damage, "affected_target_ids": [enemy.unit_id] if pending_skin_damage else [],
                    "skipped": True, "shield_applied": False,
                }
                continue

            # Защитные действия роботов добавляются в общий список вариантов,
            # поэтому ИИ каждый ход случайно выбирает между атакой и защитой.
            special_options = self._enemy_special_options(b, enemy)
            options = list(special_options) if special_options is not None else [AIOption(kind="attack")]

            if enemy.fighter_name == "Робот в мусорке":
                help_key = f"weakness:{enemy.unit_id}"
                shield_key = f"shield:{enemy.unit_id}"
                candidates = [] if "nasty_help_cooldown" in enemy.effects else [
                    ally for ally in b.get_alive_units("enemy")
                    if ally.unit_id != enemy.unit_id
                    and (help_key not in ally.effects or shield_key not in ally.effects)
                ]
                if candidates:
                    options.append(AIOption(kind="defend"))

            elif enemy.fighter_name == "Робот-собачка":
                if any(f"shield:{enemy.unit_id}" not in ally.effects
                       for ally in b.get_alive_units("enemy")):
                    options.append(AIOption(kind="defend"))

            elif enemy.fighter_name == "Робот-боксёр 2":
                options.append(AIOption(kind="defend", shield_percent=100, shield_duration=2))

            action = s.ai.choose_action(b, enemy, options)

            if action is None:
                b.tick_effects(enemy.unit_id)
                t.complete_action(enemy.unit_id)
                s.last_action = {
                    "unit_id": enemy.unit_id, "kind": "wait",
                    "target_id": None, "damage": pending_skin_damage,
                    "affected_target_ids": [enemy.unit_id] if pending_skin_damage else [], "skipped": True,
                    "shield_applied": False,
                }
                continue

            if action.kind == "defend" and enemy.fighter_name in {"Робот в мусорке", "Робот-собачка"}:
                protected_ids = []
                if enemy.fighter_name == "Робот в мусорке":
                    candidates = [
                        ally for ally in b.get_alive_units("enemy")
                        if ally.unit_id != enemy.unit_id
                        and (f"weakness:{enemy.unit_id}" not in ally.effects
                             or f"shield:{enemy.unit_id}" not in ally.effects)
                    ]
                    if candidates:
                        import random
                        ally = random.choice(candidates)
                        ally.effects[f"weakness:{enemy.unit_id}"] = Effect(
                            name="weakness", duration=2, power=25, source_id=enemy.unit_id,
                        )
                        enemy.effects["nasty_help_cooldown"] = Effect(
                            name="nasty_help_cooldown", duration=2, source_id=enemy.unit_id,
                        )
                        b.apply_percent_shield(
                            target_id=ally.unit_id, source_id=enemy.unit_id,
                            duration=2, reduction_percent=25,
                        )
                        protected_ids = [ally.unit_id]
                else:
                    for ally in b.get_alive_units("enemy"):
                        b.apply_percent_shield(
                            target_id=ally.unit_id, source_id=enemy.unit_id,
                            duration=2, reduction_percent=10,
                        )
                        protected_ids.append(ally.unit_id)
                t.complete_action(enemy.unit_id)
                if not b.is_finished:
                    b.tick_effects(enemy.unit_id)
                s.last_action = {
                    "unit_id": enemy.unit_id, "kind": "defend",
                    "target_id": protected_ids[0] if len(protected_ids) == 1 else None,
                    "damage": pending_skin_damage, "affected_target_ids": protected_ids + ([enemy.unit_id] if pending_skin_damage else []),
                    "skipped": False, "shield_applied": bool(protected_ids),
                }
                continue

            if action.kind == "ability" and action.ability_id in {
                "robot_boss_rockets", "robot_boss_summon", "kaiju_jump", "kaiju_bite",
                "robot_shooter2_charge", "robot_shooter2_vulnerability", "dog_steel_dash",
                "pie_self_heal", "pie_ally_heal", "past_robot_interference",
            }:
                s.last_action = self._start_enemy_special(s, enemy, action)
                if pending_skin_damage:
                    s.last_action["damage"] = s.last_action.get("damage", 0) + pending_skin_damage
                    s.last_action["affected_target_ids"] = list(dict.fromkeys(
                        s.last_action.get("affected_target_ids", []) + [enemy.unit_id]
                    ))
                t.complete_action(enemy.unit_id)
                if enemy.is_alive and not b.is_finished:
                    b.tick_effects(enemy.unit_id)
                continue

            result = s.executor.execute_ai_action(action)
            if pending_skin_damage:
                result.damage += pending_skin_damage
                result.affected_target_ids = tuple(dict.fromkeys(
                    result.affected_target_ids + (enemy.unit_id,)
                ))
            self._remember_action(s, result)

        # Если все противники были заняты завершившимися зарядками,
        # закрываем фазу даже без обычного действия ИИ.
        if enemy_phase_started and not b.is_finished and t.current_side == "enemy":
            t.advance_if_phase_complete()

        if enemy_phase_started and not b.is_finished:
            # Отложенные способности противников продвигаются на границе
            # их собственной фазы. Раньше здесь обновлялись только таймеры
            # игроков, из-за чего ракеты босса, атаки Кайдзю и стрелка 2
            # могли оставаться заряженными бесконечно.
            resolved_enemy_charges = advance_delayed_events(b, side="enemy")
            if resolved_enemy_charges:
                s.last_action = resolved_enemy_charges[-1]

            # При возвращении хода игроку продвигаем его раундовые эффекты
            # и отложенные атаки отдельно от таймеров противников.
            automatic_action = b.tick_round_effects("player")
            # Снимаем визуальное самооглушение только после того, как
            # Наджия уже пропустила следующий собственный ход.
            for player in b.get_alive_units("player"):
                if player.effects.pop("nadjiya_self_stun_clear", None) is not None:
                    stun = player.effects.get("stun")
                    if stun is not None and stun.source_id == player.unit_id:
                        player.effects.pop("stun", None)
            resolved_charges = advance_delayed_events(b, side="player")
            if resolved_charges:
                s.last_action = resolved_charges[-1]
                # Заряженная базовая атака уже сработала на отметке 2/2:
                # действие бойца считается потраченным в новом раунде.
                for resolved in resolved_charges:
                    source_id = resolved.get("unit_id")
                    source = b.get_unit(int(source_id)) if source_id is not None else None
                    if source is not None and source.side == "player" and t.current_side == "player":
                        t.acted_unit_ids.add(source.unit_id)
            # Турель — автоматическое действие на границе хода; явно показываем
            # её выстрел в строке «Последнее действие» боевого сообщения.
            if automatic_action is not None:
                s.last_action = automatic_action

            # Заряжаемая базовая атака занимает действие не только в момент
            # запуска, но и в следующий ход подготовки. Автоматически
            # отмечаем такого бойца как сходившего, чтобы игрок не мог
            # выбрать его для новой атаки и не застревал на кнопке ожидания.
            # Таймер при этом продвигается только в конце следующей фазы врагов.
            charging_ids = {
                int(event.get("source_id"))
                for event in b.delayed_events
                if event.get("kind", "").endswith("_basic_charge")
                and event.get("source_id") is not None
            }
            auto_completed_charge = False
            for player in list(b.get_alive_units("player")):
                if (
                    player.unit_id in charging_ids
                    and t.current_side == "player"
                    and not t.has_unit_acted(player.unit_id)
                ):
                    # Второе действие подготовки автоматически расходуется.
                    # Сразу после этого шага зарядка доходит до 2/2 и атака
                    # разрешается ДО следующей фазы врагов.
                    # Оглушение тратит действие, но не задерживает уже
                    # заряженную атаку: она срабатывает по своему таймеру.
                    b.consume_stun(player.unit_id)
                    t.complete_action(player.unit_id)
                    auto_completed_charge = True
                    if player.is_alive:
                        b.tick_effects(player.unit_id)

            if auto_completed_charge and not b.is_finished:
                resolved_charges = advance_delayed_events(b, basic_only=True)
                if resolved_charges:
                    s.last_action = resolved_charges[-1]

            # Самооглушение «Хладнокровной Наджии» расходуется автоматически
            # при открытии её следующего хода. Не заставляем игрока нажимать
            # на бойца, чтобы только тогда увидеть сообщение о пропуске.
            self_stunned_players = []
            if t.current_side == "player":
                for player in b.get_alive_units("player"):
                    if (
                        "nadjiya_self_stun" in player.effects
                        and not t.has_unit_acted(player.unit_id)
                    ):
                        player.effects.pop("nadjiya_self_stun", None)
                        # Не снимаем видимое оглушение сейчас: оно остаётся
                        # на весь пропускаемый ход и исчезнет после следующей
                        # фазы противников по маркеру nadjiya_self_stun_clear.
                        player.effects["nadjiya_self_stun_clear"] = Effect(
                            "nadjiya_self_stun_clear", 1, 0, player.unit_id
                        )
                        t.acted_unit_ids.add(player.unit_id)
                        b.unit_action_counts[player.unit_id] = (
                            b.unit_action_counts.get(player.unit_id, 0) + 1
                        )
                        self_stunned_players.append(player)

            for player in self_stunned_players:
                s.last_action = {
                    "unit_id": player.unit_id, "kind": "skip",
                    "target_id": None, "damage": 0,
                    "affected_target_ids": [], "skipped": True,
                    "shield_applied": False,
                    "description": "Самооглушение морозной змеи: ход пропущен",
                }

            if self_stunned_players and not b.is_finished:
                t.advance_if_phase_complete()
                if t.current_side == "enemy":
                    self._run_enemy_phase(s)
                    return

            # Если все живые бойцы игрока в этот раунд заняты зарядкой,
            # очередь сразу переходит к следующей фазе врагов. Выполняем её,
            # чтобы бой продолжался без дополнительного нажатия.
            if auto_completed_charge and not b.is_finished and t.current_side == "enemy":
                self._run_enemy_phase(s)

        if s.mode == "roborrubka" and not b.is_finished and t.current_side == "enemy" and not b.get_alive_units("enemy"):
            t.current_side = "player"
            t.acted_unit_ids.clear()

    def use_defensive(self, user_id, unit_id, target_id=None):
        """Применяет уникальную защитную способность как одно обычное действие."""
        s = self.get(user_id)
        if s is None:
            raise ValueError("Активный бой не найден.")
        if s.level < 2:
            raise ValueError("Защитные способности откроются со 2-го уровня кампании.")
        unit = s.battle.get_unit(int(unit_id))
        if unit is None or unit.side != "player" or not unit.is_alive:
            raise ValueError("Боец не найден.")
        result = s.executor.execute(ActionCommand(
            unit_id=unit.unit_id, kind="defensive", target_id=target_id,
        ))
        self._remember_action(s, result)
        self._run_enemy_phase(s)
        return result, s

    def use_super(self, user_id, unit_id, target_id=None):
        """Выполняет супер и затем фазу ИИ, если очередь сменилась."""
        s = self.get(user_id)
        if s is None:
            raise ValueError("Активный бой не найден.")
        if s.level < 3:
            raise ValueError("Суперспособности откроются с 3-го уровня кампании.")
        unit = s.battle.get_unit(int(unit_id))
        if unit is None or unit.side != "player" or not unit.is_alive:
            raise ValueError("Боец не найден.")
        ability_id = {
            "Шелли": "shelly_super", "Эль Примо": "el_primo_super",
            "Пайпер": "piper_super", "Поко": "poco_super",
            "Динамайк": "dynamike_super", "Мортис": "mortis_super",
            "Ева": "eve_super", "Фрэнк": "frank_super", "Тик": "tick_super", "Байрон":"byron_super", "Лу":"lou_super", "Наджия":"nadjiya_super", "Винс":"vince_super", "Спайк":"spike_super", "Вольт":"volt_super", "Честер":"chester_super", "Вайт":"white_super", "Айси":"icy_super", "Скай":"sky_super",
        }.get(unit.fighter_name)
        if ability_id is None or ability_id not in s.executor.ability_handlers:
            raise ValueError("Супер этого бойца не подключён.")
        result = s.executor.execute(ActionCommand(
            unit_id=unit.unit_id, kind="ability", ability_id=ability_id, target_id=target_id
        ))
        self._remember_action(s, result)
        self._run_enemy_phase(s)
        return result, s

    def remove(self,user_id):
        self.sessions.pop(user_id,None)

sessions=BattleSessions()
