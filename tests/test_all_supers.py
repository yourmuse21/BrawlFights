import unittest
from game.battle import Battle, BattleUnit, Effect
from game.abilities import (
    create_shelly_super, create_el_primo_super, create_piper_super,
    create_poco_super, create_dynamike_super, create_mortis_super,
    create_eve_super, create_frank_super, create_tick_super,
    advance_delayed_events, register_core_abilities,
)
from game.action_executor import ActionExecutor
from game.turn_manager import TurnManager


class AllSupersTests(unittest.TestCase):
    def test_shelly_hits_selected_enemy_and_all_behind_same_column(self):
        b=Battle(); shelly=BattleUnit(1,"Шелли","player",21,285,32)
        a=BattleUnit(101,"A","enemy",1,500,10)
        c=BattleUnit(102,"C","enemy",6,500,10)
        d=BattleUnit(103,"D","enemy",11,500,10)
        for u in (shelly,a,c,d): b.add_unit(u)
        r=create_shelly_super()(b,1,101)
        self.assertEqual(set(r.affected_target_ids),{101,102,103})
        # Пассивка Шелли увеличивает прямой урон по одной линии на 50%.
        self.assertEqual(a.current_health,395)
        self.assertEqual(c.current_health,448)
        self.assertEqual(d.current_health,448)

    def test_el_primo_targets_selected_enemy_and_jumps_near_it(self):
        b=Battle(); p=BattleUnit(1,"Эль Примо","player",25,375,27); e=BattleUnit(101,"Враг","enemy",1,500,10)
        b.add_unit(p); b.add_unit(e)
        r=create_el_primo_super()(b,1,101)
        self.assertEqual(r.damage,55); self.assertEqual(e.current_health,445)
        self.assertEqual(len(r.movements),1)


    def test_el_primo_super_automatically_picks_a_random_enemy(self):
        from unittest.mock import patch
        b=Battle(); p=BattleUnit(1,"Эль Примо","player",25,375,27)
        a=BattleUnit(101,"A","enemy",1,500,10); z=BattleUnit(102,"Z","enemy",2,500,10)
        for u in (p,a,z): b.add_unit(u)
        with patch("game.abilities.random.choice", return_value=z):
            r=create_el_primo_super()(b,1,None)
        self.assertEqual(r.target_id,102)
        self.assertEqual(z.current_health,445)
        self.assertEqual(a.current_health,500)

    def test_mortis_super_automatically_picks_a_random_column(self):
        from unittest.mock import patch
        b=Battle(); m=BattleUnit(1,"Мортис","player",21,260,34)
        a=BattleUnit(101,"A","enemy",2,500,10); c=BattleUnit(102,"C","enemy",7,500,10)
        other=BattleUnit(103,"Other","enemy",3,500,10)
        for u in (m,a,c,other): b.add_unit(u)
        with patch("game.abilities.random.choice", return_value=a):
            r=create_mortis_super()(b,1,None)
        self.assertEqual(set(r.affected_target_ids),{101,102})
        self.assertEqual(other.current_health,500)

    def test_piper_attacks_nearest_from_old_position_then_moves_to_selected_cell(self):
        b=Battle(); p=BattleUnit(1,"Пайпер","player",21,195,30); e=BattleUnit(101,"Ближний","enemy",16,500,10)
        b.add_unit(p); b.add_unit(e)
        r=create_piper_super()(b,1,5)
        self.assertEqual(r.damage,55); self.assertEqual(e.current_health,445); self.assertEqual(p.position,5)

    def test_poco_heals_95_and_cleanses(self):
        b=Battle(); p=BattleUnit(1,"Поко","player",21,250,22,current_health=200); a=BattleUnit(2,"Союзник","player",22,400,40,current_health=200)
        b.add_unit(p); b.add_unit(a); b.apply_poison(2,2,12); b.apply_stun(1,1)
        create_poco_super()(b,1,None)
        self.assertEqual(p.current_health,250); self.assertEqual(a.current_health,295)
        self.assertNotIn("poison",a.effects); self.assertNotIn("stun",p.effects)

    def test_dynamike_bomb_countdown_starts_on_activation_round(self):
        b=Battle(); d=BattleUnit(1,"Динамайк","player",21,225,31); e=BattleUnit(101,"Враг","enemy",1,500,10)
        b.add_unit(d); b.add_unit(e); create_dynamike_super()(b,1,None)
        for _ in range(2):
            advance_delayed_events(b)
            self.assertEqual(e.current_health,500)
        advance_delayed_events(b)
        self.assertEqual(e.current_health,410)

    def test_mortis_hits_selected_column_and_heals_40_percent(self):
        b=Battle(); m=BattleUnit(1,"Мортис","player",21,260,34,current_health=200)
        a=BattleUnit(101,"A","enemy",2,500,10); c=BattleUnit(102,"C","enemy",7,500,10); other=BattleUnit(103,"Other","enemy",3,500,10)
        for u in (m,a,c,other): b.add_unit(u)
        r=create_mortis_super()(b,1,101)
        self.assertEqual(a.current_health,450); self.assertEqual(c.current_health,450); self.assertEqual(other.current_health,500)
        self.assertEqual(m.current_health,240); self.assertEqual(r.damage,100)

    def test_eve_egg_can_be_destroyed_before_hatching(self):
        b=Battle(); eve=BattleUnit(1,"Ева","player",21,240,24); e=BattleUnit(101,"Враг","enemy",1,500,10)
        b.add_unit(eve); b.add_unit(e); create_eve_super()(b,1,None)
        egg=next(u for u in b.get_alive_units("player") if u.fighter_name=="Яйцо Евы")
        self.assertEqual(egg.max_health,65)
        b.apply_damage(egg.unit_id,65)
        for _ in range(3): advance_delayed_events(b)
        self.assertEqual(e.current_health,500)

    def test_eve_egg_countdown_starts_on_activation_round(self):
        b=Battle(); eve=BattleUnit(1,"Ева","player",21,240,24); e=BattleUnit(101,"Враг","enemy",1,500,10)
        b.add_unit(eve); b.add_unit(e); create_eve_super()(b,1,None)
        for _ in range(3): advance_delayed_events(b)
        self.assertEqual(e.current_health,445); self.assertIn("poison",e.effects)

    def test_frank_charges_three_rounds_then_damages_and_stuns_line(self):
        b=Battle(); f=BattleUnit(1,"Фрэнк","player",21,430,30)
        a=BattleUnit(101,"A","enemy",1,500,10); c=BattleUnit(102,"C","enemy",6,500,10)
        for u in (f,a,c): b.add_unit(u)
        create_frank_super()(b,1,101)
        for _ in range(2): advance_delayed_events(b)
        self.assertEqual(a.current_health,500)
        advance_delayed_events(b)
        self.assertEqual(a.current_health,395); self.assertEqual(c.current_health,395)
        self.assertIn("stun",a.effects); self.assertIn("stun",c.effects)

    def test_tick_head_countdown_starts_on_activation_round(self):
        b=Battle(); tick=BattleUnit(1,"Тик","player",21,150,19); e=BattleUnit(101,"Враг","enemy",1,500,10)
        b.add_unit(tick); b.add_unit(e); create_tick_super()(b,1,None)
        head=next(u for u in b.get_alive_units("player") if u.fighter_name=="Голова Тика")
        self.assertEqual(head.max_health,65)
        self.assertEqual([u.unit_id for u in TurnManager(b).get_pending_units()], [1])
        advance_delayed_events(b); self.assertEqual(e.current_health,500); self.assertTrue(head.is_alive)
        advance_delayed_events(b); self.assertEqual(e.current_health,425); self.assertFalse(head.is_alive)

    def test_el_primo_and_frank_passives_charge_five_percent_per_damage_event(self):
        b=Battle(); primo=BattleUnit(1,"Эль Примо","player",21,650,85); frank=BattleUnit(2,"Фрэнк","player",22,780,100)
        enemy=BattleUnit(101,"Враг","enemy",1,500,10)
        for u in (primo,frank,enemy): b.add_unit(u)
        b.apply_damage(primo.unit_id,10); b.apply_damage(primo.unit_id,10); b.apply_damage(frank.unit_id,10)
        self.assertEqual(primo.super_charge,15); self.assertEqual(frank.super_charge,15)

    def test_all_nine_supers_are_registered(self):
        b=Battle(); t=TurnManager(b); ex=ActionExecutor(b,t); register_core_abilities(ex)
        self.assertEqual(set(ex.ability_handlers),{
            "shelly_super","piper_super","el_primo_super","poco_super",
            "dynamike_super","mortis_super","eve_super","frank_super","tick_super"
        })

    def test_delayed_super_and_tick_summon_survive_session_snapshot(self):
        from game.session import BattleSessions
        manager=BattleSessions()
        session=manager.create(99123,3,[
            {"name":"Динамайк","base_health":420,"base_attack":95,"level":1},
            {"name":"Шелли","base_health":285,"base_attack":32,"level":1},
        ])
        dynamike=session.battle.get_unit(1); dynamike.super_charge=100
        manager.use_super(99123,1)
        self.assertEqual(session.battle.delayed_events[0]["remaining_rounds"],2)
        snapshot=manager.export(99123)
        restored=manager.restore(99124,3,snapshot)
        self.assertEqual(restored.battle.delayed_events[0]["remaining_rounds"],2)

        tick_session=manager.create(99125,3,[
            {"name":"Тик","base_health":150,"base_attack":19,"level":1},
            {"name":"Шелли","base_health":285,"base_attack":32,"level":1},
        ])
        tick=tick_session.battle.get_unit(1); tick.super_charge=100
        manager.use_super(99125,1)
        tick_snapshot=manager.export(99125)
        restored_tick=manager.restore(99126,3,tick_snapshot)
        head=next(u for u in restored_tick.battle.get_alive_units("player") if u.fighter_name=="Голова Тика")
        self.assertTrue(head.is_summon)
        self.assertEqual(restored_tick.battle.delayed_events[0]["remaining_rounds"],1)
