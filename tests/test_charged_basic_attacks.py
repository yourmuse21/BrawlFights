import unittest
from unittest.mock import patch

from game.action_executor import ActionCommand, ActionExecutor
from game.abilities import advance_delayed_events
from game.battle import Battle, BattleUnit
from game.turn_manager import TurnManager


class ChargedBasicAttackTests(unittest.TestCase):
    def make_battle(self, fighter, hp, attack):
        battle = Battle()
        actor = BattleUnit(1, fighter, "player", 21, hp, attack)
        target = BattleUnit(101, "Цель", "enemy", 1, 500, 0)
        other = BattleUnit(102, "Второй враг", "enemy", 2, 500, 0)
        battle.add_unit(actor)
        battle.add_unit(target)
        battle.add_unit(other)
        turns = TurnManager(battle)
        executor = ActionExecutor(battle, turns)
        return battle, actor, target, other, turns, executor

    def start_charge(self, executor, turns, actor, target):
        result = executor.execute(ActionCommand(
            unit_id=actor.unit_id, kind="attack", target_id=target.unit_id,
        ))
        self.assertEqual(result.kind, "charge")
        self.assertEqual(result.damage, 0)
        self.assertEqual(actor.super_charge, 0)

    def test_dynamike_charges_two_rounds_then_hits_primary_and_splash_targets(self):
        battle, actor, target, other, turns, executor = self.make_battle("Динамайк", 225, 31)
        self.start_charge(executor, turns, actor, target)
        advance_delayed_events(battle)
        self.assertEqual(target.current_health, 500)
        self.assertEqual(other.current_health, 500)
        advance_delayed_events(battle)
        self.assertEqual(target.current_health, 452)
        self.assertEqual(other.current_health, 480)
        self.assertEqual(actor.super_charge, 9)

    @patch("game.abilities.random.random", return_value=0.1)
    def test_frank_charges_two_rounds_then_deals_65_and_can_stun(self, _random):
        battle, actor, target, other, turns, executor = self.make_battle("Фрэнк", 430, 30)
        self.start_charge(executor, turns, actor, target)
        advance_delayed_events(battle)
        self.assertEqual(target.current_health, 500)
        advance_delayed_events(battle)
        self.assertEqual(target.current_health, 435)
        self.assertIn("stun", target.effects)
        self.assertEqual(target.effects["stun"].duration, 1)
        self.assertEqual(other.current_health, 500)
        self.assertEqual(actor.super_charge, 9)

    def test_tick_charges_two_rounds_then_hits_three_times(self):
        battle, actor, target, other, turns, executor = self.make_battle("Тик", 150, 19)
        self.start_charge(executor, turns, actor, target)
        advance_delayed_events(battle)
        self.assertEqual(target.current_health, 500)
        advance_delayed_events(battle)
        self.assertEqual(target.current_health, 443)
        self.assertEqual(other.current_health, 500)
        self.assertEqual(actor.super_charge, 9)

    def test_tick_stops_remaining_hits_when_target_is_defeated(self):
        battle, actor, target, other, turns, executor = self.make_battle("Тик", 150, 19)
        target.current_health = 30
        self.start_charge(executor, turns, actor, target)
        advance_delayed_events(battle)
        advance_delayed_events(battle)
        self.assertFalse(target.is_alive)
        self.assertEqual(other.current_health, 500)

    def test_active_skin_replaces_base_charged_attack(self):
        battle, actor, target, other, turns, executor = self.make_battle("Тик", 150, 19)
        actor.skin_name = "Яичный Тик"
        result = executor.execute(ActionCommand(
            unit_id=actor.unit_id, kind="attack", target_id=target.unit_id,
        ))
        self.assertNotEqual(result.kind, "charge")
        self.assertEqual(battle.delayed_events, [])

    def test_charge_timer_pauses_for_a_stunned_turn(self):
        battle, actor, target, other, turns, executor = self.make_battle("Тик", 150, 19)
        self.start_charge(executor, turns, actor, target)
        event = battle.delayed_events[0]
        event["pause_next_tick"] = True
        advance_delayed_events(battle)
        self.assertEqual(event["remaining_rounds"], 2)
        self.assertEqual(target.current_health, 500)
        advance_delayed_events(battle)
        self.assertEqual(event["remaining_rounds"], 1)
        advance_delayed_events(battle)
        self.assertEqual(target.current_health, 443)


    def test_charging_fighter_automatically_spends_next_player_action(self):
        from game.session import BattleSessions
        from game.charge_status import get_charge_statuses

        manager = BattleSessions()
        session = manager.create(70003, 3, [
            {"name": "Тик", "base_health": 150, "base_attack": 19, "level": 1},
            {"name": "Шелли", "base_health": 285, "base_attack": 32, "level": 1},
            {"name": "Поко", "base_health": 250, "base_attack": 22, "level": 1},
        ])
        target = session.battle.get_alive_units("enemy")[0]
        target.max_health = 1000
        target.current_health = 1000

        # Первый ход Тика запускает зарядку и уже считается шагом 1/2.
        manager.act(70003, 1, target.unit_id)
        self.assertIn("1/2", " ".join(get_charge_statuses(session.battle, session.battle.get_unit(1))))

        # Остальные союзники завершают первую фазу игрока.
        for unit_id in (2, 3):
            unit = session.battle.get_unit(unit_id)
            targets = __import__("game.targeting", fromlist=["get_available_targets"]).get_available_targets(
                session.battle, unit
            )
            if targets:
                manager.act(70003, unit_id, targets[0].unit_id)

        # На следующем ходу Тика его действие автоматически расходуется,
        # зарядка достигает 2/2 и атака наносит урон ДО следующей фазы врагов.
        self.assertTrue(session.turns.has_unit_acted(1))
        self.assertNotIn(session.battle.get_unit(1), session.turns.get_pending_units())
        self.assertLessEqual(target.current_health, 943)
        self.assertFalse(any(
            event.get("kind") == "tick_basic_charge"
            for event in session.battle.delayed_events
        ))
        self.assertEqual(session.last_action["unit_id"], 1)
        self.assertEqual(session.last_action["kind"], "attack")

    def test_charge_event_is_preserved_in_session_snapshot(self):
        from game.session import BattleSessions
        manager = BattleSessions()
        session = manager.create(70001, 3, [
            {"name": "Тик", "base_health": 150, "base_attack": 19, "level": 1},
        ])
        target = session.battle.get_alive_units("enemy")[0]
        session.executor.execute(ActionCommand(
            unit_id=1, kind="attack", target_id=target.unit_id,
        ))
        snapshot = manager.export(70001)
        manager.remove(70001)
        restored = manager.restore(70002, 3, snapshot)
        self.assertEqual(len(restored.battle.delayed_events), 1)
        self.assertEqual(restored.battle.delayed_events[0]["kind"], "tick_basic_charge")
        self.assertEqual(restored.battle.delayed_events[0]["remaining_rounds"], 2)


if __name__ == "__main__":
    unittest.main()
