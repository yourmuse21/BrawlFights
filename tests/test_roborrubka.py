import unittest
from game.session import BattleSessions


class RoborrubkaTests(unittest.TestCase):
    def setUp(self):
        self.sessions = BattleSessions()
        self.fighters = [
            {"name": "Шелли", "base_health": 285, "base_attack": 32},
            {"name": "Поко", "base_health": 250, "base_attack": 22},
            {"name": "Пайпер", "base_health": 195, "base_attack": 30},
        ]
        self.session = self.sessions.create_roborrubka(123, self.fighters)

    def test_starts_with_three_random_robot_enemies(self):
        enemies = self.session.battle.get_alive_units("enemy")
        self.assertEqual(len(enemies), 3)
        self.assertTrue(all(u.fighter_name not in {"Робот-босс", "Кайдзю"} for u in enemies))
        self.assertEqual(self.session.mode, "roborrubka")
        self.assertTrue(self.session.placement_complete)
        self.assertTrue(self.session.battle.endless_mode)

    def test_fourth_spawn_gets_fifteen_percent_scaling(self):
        self.sessions._spawn_roborrubka_robot(self.session, "Робот-боксёр", None, scaling=True)
        robot = max(self.session.battle.get_alive_units("enemy"), key=lambda u: u.unit_id)
        self.assertEqual(robot.max_health, int(110 * 1.15))
        self.assertEqual(robot.attack, int(9 * 1.15))

    def test_no_victory_when_last_robot_is_defeated(self):
        for robot in list(self.session.battle.get_alive_units("enemy")):
            self.session.battle.apply_damage(robot.unit_id, robot.max_health)
        self.assertFalse(self.session.battle.is_finished)
        self.assertIsNone(self.session.battle.winner)
        self.assertEqual(self.sessions.process_roborrubka_progress(self.session), 1)
        self.assertEqual(len(self.session.battle.get_alive_units("enemy")), 3)

    def test_progression_and_snapshot_fields(self):
        data = self.sessions.export(123)
        self.assertEqual(data["mode"], "roborrubka")
        self.assertEqual(data["roborrubka_spawns"], 3)
        self.assertTrue(data["endless_mode"])

    def test_new_robot_spawns_on_fourth_completed_team_turn(self):
        for robot in list(self.session.battle.get_alive_units("enemy")):
            self.session.battle.apply_damage(robot.unit_id, robot.max_health)
        for _ in range(3):
            self.session.turns.current_side = "enemy"
            self.sessions._run_enemy_phase(self.session)
            self.assertFalse(self.session.battle.get_alive_units("enemy"))
        self.session.turns.current_side = "enemy"
        self.sessions._run_enemy_phase(self.session)
        self.assertEqual(self.session.roborrubka_turns, 4)
        self.assertEqual(len(self.session.battle.get_alive_units("enemy")), 1)

    def test_five_robot_defeats_spawn_boss_and_three_give_drop(self):
        for robot in list(self.session.battle.get_alive_units("enemy")):
            self.session.battle.apply_damage(robot.unit_id, robot.max_health)
        self.sessions._spawn_roborrubka_robot(self.session, "Робот-боксёр", None, scaling=True)
        self.sessions._spawn_roborrubka_robot(self.session, "Робот-стрелок", None, scaling=True)
        for robot in list(self.session.battle.get_alive_units("enemy")):
            self.session.battle.apply_damage(robot.unit_id, robot.max_health)
        drops = self.sessions.process_roborrubka_progress(self.session)
        self.assertEqual(drops, 1)
        self.assertEqual(self.session.roborrubka_bosses_spawned, 1)
        alive = self.session.battle.get_alive_units("enemy")
        self.assertEqual(sum(u.fighter_name != "Робот-босс" for u in alive), 3)
        self.assertEqual(sum(u.fighter_name == "Робот-босс" for u in alive), 1)

    def test_boss_is_added_when_five_regular_defeats_are_reached_during_active_wave(self):
        # Оставляем стартовую тройку живой и отдельно доводим счётчик
        # побеждённых обычных роботов до пяти.
        for name in ("Робот-боксёр", "Робот-стрелок", "Робот-собачка", "Робот в мусорке", "Робот из прошлого"):
            unit_id = self.sessions._spawn_roborrubka_robot(self.session, name, None, scaling=True)
            self.session.battle.apply_damage(unit_id, self.session.battle.get_unit(unit_id).max_health)

        self.sessions.process_roborrubka_progress(self.session)
        alive = self.session.battle.get_alive_units("enemy")
        self.assertEqual(sum(u.fighter_name == "Робот-босс" for u in alive), 1)
        self.assertEqual(sum(u.fighter_name != "Робот-босс" for u in alive), 3)

    def test_clearing_wave_immediately_spawns_three_random_robots(self):
        for robot in list(self.session.battle.get_alive_units("enemy")):
            self.session.battle.apply_damage(robot.unit_id, robot.max_health)
        self.sessions.process_roborrubka_progress(self.session)
        alive = self.session.battle.get_alive_units("enemy")
        self.assertEqual(len(alive), 3)
        self.assertTrue(all(u.fighter_name != "Робот-босс" for u in alive))
        self.assertEqual(self.session.roborrubka_spawns, 6)

    def test_defeating_boss_also_starts_next_wave_without_counting_boss_as_five_robots(self):
        # Сначала доводим обычных побеждённых роботов до пяти и вызываем босса.
        for robot in list(self.session.battle.get_alive_units("enemy")):
            self.session.battle.apply_damage(robot.unit_id, robot.max_health)
        self.sessions._spawn_roborrubka_robot(self.session, "Робот-боксёр", None, scaling=True)
        self.sessions._spawn_roborrubka_robot(self.session, "Робот-стрелок", None, scaling=True)
        for robot in list(self.session.battle.get_alive_units("enemy")):
            self.session.battle.apply_damage(robot.unit_id, robot.max_health)
        self.sessions.process_roborrubka_progress(self.session)
        self.assertEqual(self.session.roborrubka_bosses_spawned, 1)

        # После победы над боссом и оставшимися роботами появляется новая тройка,
        # но сам босс не засчитывается как ещё пять обычных роботов.
        for robot in list(self.session.battle.get_alive_units("enemy")):
            self.session.battle.apply_damage(robot.unit_id, robot.max_health)
        self.sessions.process_roborrubka_progress(self.session)
        alive = self.session.battle.get_alive_units("enemy")
        self.assertEqual(len(alive), 3)
        self.assertTrue(all(u.fighter_name != "Робот-босс" for u in alive))
        self.assertEqual(self.session.roborrubka_bosses_spawned, 1)

    def test_mode_survives_session_snapshot_restore(self):
        data = self.sessions.export(123)
        self.sessions.remove(123)
        restored = self.sessions.restore(123, 25, data)
        self.assertEqual(restored.mode, "roborrubka")
        self.assertTrue(restored.battle.endless_mode)
        self.assertEqual(restored.roborrubka_spawns, 3)


if __name__ == "__main__":
    unittest.main()
