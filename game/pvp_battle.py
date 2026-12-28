"""Shared PvP battle runtime, independent from Telegram handlers."""
from __future__ import annotations

from dataclasses import dataclass, field

from game.battle import Battle, BattleUnit
from game.turn_manager import TurnManager
from game.action_executor import ActionExecutor, ActionCommand
from game.abilities import register_core_abilities, advance_delayed_events
from game.defensive_abilities import register_defensive_abilities
from game.new_fighters import register_new_fighters
from game.ai import EnemyAI


def _equipment(raw):
    import json
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            return []
    if isinstance(raw, dict):
        raw = [raw]
    return [x for x in (raw or []) if isinstance(x, dict) and x.get("id")]


@dataclass
class PvpBattle:
    match_id: int
    player_ids: tuple[int, int]
    battle: Battle
    turns: TurnManager
    executor: ActionExecutor
    owner_by_unit: dict[int, int]
    placement_ready: set[int] = field(default_factory=set)
    selected_unit: dict[int, int | None] = field(default_factory=dict)
    finished: bool = False
    winner_id: int | None = None

    @classmethod
    def create(cls, match_id: int, player_ids: tuple[int, int],
               fighters_by_player: dict[int, list[dict]]) -> "PvpBattle":
        if len(set(player_ids)) != 2 or any(uid not in fighters_by_player for uid in player_ids):
            raise ValueError("Для PvP нужны две разные команды.")
        battle = Battle(tutorial=False)
        battle.is_pvp = True
        battle.super_charge_per_attack = 9
        owner_by_unit: dict[int, int] = {}
        for side, owner, base_id, positions in (
            ("player", player_ids[0], 1, (21, 22, 23)),
            ("enemy", player_ids[1], 101, (1, 2, 3)),
        ):
            team = fighters_by_player[owner]
            if not team or len(team) > 3:
                raise ValueError("В PvP-команде должно быть от 1 до 3 бойцов.")
            for i, fighter in enumerate(team):
                unit_id = base_id + i
                unit = BattleUnit(
                    unit_id, str(fighter["name"]), side, positions[i],
                    int(fighter["base_health"]), int(fighter["base_attack"]),
                    damage_bonus=int(fighter.get("weapon_damage_bonus", 0)),
                    gear_effects=_equipment(fighter.get("equipment_effects", [])),
                    skin_name=str(fighter.get("active_skin_name") or "default"),
                )
                battle.add_unit(unit)
                owner_by_unit[unit_id] = owner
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
        return cls(match_id, player_ids, battle, turns, executor, owner_by_unit)

    def side_for(self, user_id: int) -> str:
        if user_id == self.player_ids[0]:
            return "player"
        if user_id == self.player_ids[1]:
            return "enemy"
        raise ValueError("Игрок не входит в этот PvP-матч.")

    def owns(self, user_id: int, unit_id: int) -> bool:
        return self.owner_by_unit.get(int(unit_id)) == int(user_id)

    def visible_units(self, user_id: int) -> list[BattleUnit]:
        """Only own live units are returned; callers must not expose opponent positions."""
        side = self.side_for(user_id)
        return list(self.battle.get_alive_units(side))

    def place(self, user_id: int, unit_id: int, position: int) -> None:
        if self.finished or len(self.placement_ready) == 2:
            raise ValueError("Расстановка уже завершена.")
        if not self.owns(user_id, unit_id):
            raise ValueError("Можно перемещать только своих бойцов.")
        side = self.side_for(user_id)
        allowed = self.battle.PLAYER_POSITIONS if side == "player" else self.battle.ENEMY_POSITIONS
        if int(position) not in allowed:
            raise ValueError("Боец должен находиться на своей половине поля.")
        if not self.battle.move_unit(int(unit_id), int(position)):
            raise ValueError("Не удалось переместить бойца.")

    def confirm_placement(self, user_id: int) -> bool:
        self.side_for(user_id)
        if self.finished:
            raise ValueError("Матч уже завершён.")
        self.placement_ready.add(int(user_id))
        if len(self.placement_ready) == 2:
            self.turns.current_side = "player"
            self.turns.acted_unit_ids.clear()
            return True
        return False

    def start_battle(self, first_player_id: int) -> None:
        """Starts the shared turn engine after both private placements are confirmed."""
        if len(self.placement_ready) != 2:
            raise ValueError("Оба игрока должны подтвердить расстановку.")
        self.turns.current_side = self.side_for(first_player_id)
        self.turns.acted_unit_ids.clear()
        # A fresh match has no round-end effects to advance. The first
        # side starts with its full passive/effect durations intact.

    def _begin_side(self, side: str) -> None:
        resolved = advance_delayed_events(self.battle, side=side)
        for event in resolved:
            uid = event.get("unit_id")
            if uid is not None:
                self.turns.acted_unit_ids.add(int(uid))
        self.battle.tick_round_effects(side)
        self._check_winner()
        # Delayed effects can consume every living fighter's action for this
        # side. Never leave a match waiting on a side with no pending units.
        if not self.finished and self.turns.is_phase_complete():
            previous_side = self.turns.current_side
            self.turns.advance_if_phase_complete()
            if self.turns.current_side != previous_side:
                self._begin_side(self.turns.current_side)

    def _check_winner(self) -> None:
        # Summons are temporary battlefield objects, not a player's roster.
        # A side is defeated when none of its actual fighters remain alive.
        alive = {
            side: [unit for unit in self.battle.get_alive_units(side) if not unit.is_summon]
            for side in ("player", "enemy")
        }
        if not alive["player"] and not alive["enemy"]:
            self.finished = True
            self.winner_id = None
            self.battle.is_finished = True
            self.battle.winner = None
        elif not alive["player"] or not alive["enemy"]:
            self.finished = True
            winner_side = "player" if alive["player"] else "enemy"
            self.winner_id = self.player_ids[0] if winner_side == "player" else self.player_ids[1]
            self.battle.is_finished = True
            self.battle.winner = winner_side

    def _after_action(self, previous_side: str) -> None:
        self._check_winner()
        if self.finished:
            return
        # Extra actions deliberately leave acted_unit_ids empty. Only run
        # side-start effects when TurnManager actually changed the active side.
        if self.turns.current_side != previous_side:
            self._begin_side(self.turns.current_side)

    def attack_type_for(self, unit: BattleUnit) -> str:
        if unit.fighter_name == "Вайт":
            return "all"
        if unit.fighter_name in {"Динамайк", "Тик"}:
            return "direct"
        if unit.fighter_name == "Поко":
            return "column"
        if unit.fighter_name == "Наджия":
            return "piercing"
        if unit.fighter_name == "Вольт":
            level = unit.effects.get("volt_level")
            if level is not None and level.power >= 3:
                return "direct"
        return "normal"

    def act(self, user_id: int, unit_id: int, target_id: int | None,
            secondary_target_id: int | None = None, followup_super_target_id: int | None = None):
        previous_side = self.turns.current_side
        if not self._assert_turn(user_id, unit_id):
            self._after_action(previous_side)
            return None
        ability = "nadjiya_super" if followup_super_target_id is not None else None
        unit = self.battle.get_unit(int(unit_id))
        attack_type = self.attack_type_for(unit)
        result = self.executor.execute(ActionCommand(
            unit_id=int(unit_id), kind="attack", target_id=target_id, attack_type=attack_type,
            secondary_target_id=secondary_target_id,
            followup_ability_id=ability, followup_target_id=followup_super_target_id,
        ))
        self._after_action(previous_side)
        return result

    def end_turn(self, user_id: int) -> None:
        if self.finished:
            raise ValueError("Матч уже завершён.")
        side = self.side_for(user_id)
        if self.turns.current_side != side:
            raise ValueError("Сейчас ход соперника.")
        previous_side = self.turns.current_side
        self.turns.acted_unit_ids.update(
            unit.unit_id for unit in self.turns.get_pending_units()
        )
        self.turns.advance_if_phase_complete()
        self._after_action(previous_side)

    def use_defensive(self, user_id: int, unit_id: int, target_id: int | None = None):
        previous_side = self.turns.current_side
        if not self._assert_turn(user_id, unit_id):
            self._after_action(previous_side)
            return None
        result = self.executor.execute(ActionCommand(
            unit_id=int(unit_id), kind="defensive", target_id=target_id))
        self._after_action(previous_side)
        return result

    def use_super(self, user_id: int, unit_id: int, target_id: int | None = None):
        previous_side = self.turns.current_side
        if not self._assert_turn(user_id, unit_id):
            self._after_action(previous_side)
            return None
        unit = self.battle.get_unit(int(unit_id))
        ability_id = {
            "Шелли": "shelly_super", "Эль Примо": "el_primo_super",
            "Пайпер": "piper_super", "Поко": "poco_super",
            "Динамайк": "dynamike_super", "Мортис": "mortis_super",
            "Ева": "eve_super", "Фрэнк": "frank_super", "Тик": "tick_super",
            "Байрон": "byron_super", "Лу": "lou_super", "Наджия": "nadjiya_super",
            "Винс": "vince_super", "Спайк": "spike_super", "Вольт": "volt_super",
            "Честер": "chester_super", "Вайт": "white_super", "Айси": "icy_super",
            "Скай": "sky_super",
        }.get(unit.fighter_name)
        if ability_id is None:
            raise ValueError("Супер этого бойца не подключён.")
        result = self.executor.execute(ActionCommand(
            unit_id=int(unit_id), kind="ability", ability_id=ability_id, target_id=target_id))
        self._after_action(previous_side)
        return result

    def _assert_turn(self, user_id: int, unit_id: int) -> None:
        if self.finished:
            raise ValueError("Матч уже завершён.")
        side = self.side_for(user_id)
        if not self.owns(user_id, unit_id):
            raise ValueError("Нельзя управлять бойцом соперника.")
        if self.turns.current_side != side:
            raise ValueError("Сейчас ход соперника.")
        if self.turns.try_skip_stunned_unit(int(unit_id)):
            return False
        return True
