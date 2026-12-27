"""Runtime mechanics for the ten additional playable fighters."""
from __future__ import annotations
import random
from game.action_executor import ActionResult
from game.battle import BattleUnit, Effect
from game.targeting import get_row, get_column

NAMES=("Байрон","Лу","Наджия","Винс","Спайк","Вольт","Честер","Вайт","Айси","Скай")
SUPER_IDS={"Байрон":"byron_super","Лу":"lou_super","Наджия":"nadjiya_super","Винс":"vince_super","Спайк":"spike_super","Вольт":"volt_super","Честер":"chester_super","Вайт":"white_super","Айси":"icy_super","Скай":"sky_super"}

def _result(actor,target=None,damage=0,affected=(),kind="attack",extra_action=False,description=None):
    return ActionResult(unit_id=actor.unit_id,kind=kind,target_id=target,damage=damage,
        affected_target_ids=tuple(dict.fromkeys(affected)),extra_action=extra_action,description=description)
def _enemies(b,a): return b.get_alive_units("enemy" if a.side=="player" else "player")
def _allies(b,a): return b.get_alive_units(a.side)
def _stack(u,name,power,duration,source):
    i=1
    while f"{name}:{i}" in u.effects: i+=1
    u.effects[f"{name}:{i}"]=Effect(name,duration,power,source)
def _freeze(b,source,target,points):
    """Добавляет очки в общую шкалу заморозки цели независимо от источника."""
    if not target.is_alive:return
    key="freeze_points"
    # Переносим накопление из старых сохранений, где шкала называлась
    # lou_freeze_points, чтобы прогресс не сбрасывался после обновления.
    legacy=target.effects.pop("lou_freeze_points",None)
    old=target.effects.get(key)
    value=min(8,(old.power if old else 0)+(legacy.power if legacy else 0)+points)
    if value>=8:
        target.effects.pop(key,None)
        b.apply_stun(target.unit_id,1,source_id=source.unit_id)
    else:
        target.effects[key]=Effect("freeze_points",99,value,source.unit_id,False,True)
def _step(b,u,toward):
    r,c=get_row(u.position),get_column(u.position); tr,tc=get_row(toward.position),get_column(toward.position)
    options=[]
    for dr,dc in ((1,0),(-1,0),(0,1),(0,-1)):
        nr,nc=r+dr,c+dc
        if 0<=nr<5 and 0<=nc<5:
            pos=nr*5+nc+1
            if b.get_unit_at(pos) is None: options.append((abs(tr-nr)+abs(tc-nc),pos))
    if options: b.move_unit(u.unit_id,min(options)[1])
def execute_attack(b,a,t,secondary_target_id=None):
    n=a.fighter_name
    if n not in NAMES:return None
    hit=[]; total=0
    if n=="Вайт":
        e=a.effects.get("white_clouds"); count=e.power if e else 0
        if count>=3: raise ValueError("У Вайта уже 3 облака.")
        a.effects["white_clouds"]=Effect("white_clouds",999,count+1,a.unit_id)
        return _result(a,a.unit_id,0,[a.unit_id])
    if t is None or not t.is_alive or t.side==a.side: raise ValueError("Выбери живого противника.")
    if n=="Байрон":
        total+=b.apply_attack_damage(a.unit_id,t.unit_id,7)
        _stack(t,"byron_poison",7,2,a.unit_id); hit=[t.unit_id]
    elif n=="Лу":
        for _ in range(3):
            if not t.is_alive:break
            total+=b.apply_attack_damage(a.unit_id,t.unit_id,9); _freeze(b,a,t,1)
        hit=[t.unit_id]
    elif n=="Наджия":
        # Запоминаем клетку попадания вазы: супер использует её как точку призыва.
        a.effects["nadjiya_vase_position"]=Effect("nadjiya_vase_position",999,t.position,a.unit_id)
        col=get_column(t.position); row=get_row(t.position); direction=-1 if a.side=="player" else 1
        line=[t]
        rr=row+direction
        while 0<=rr<5:
            u=b.get_unit_at(rr*5+col+1)
            if u and u.side!=a.side and u.is_alive:line.append(u)
            rr+=direction
        for u in line:
            total+=b.apply_attack_damage(a.unit_id,u.unit_id,10); hit.append(u.unit_id)
        snake=b.get_unit(secondary_target_id) if secondary_target_id is not None else None
        if snake is not None and snake.is_alive and snake.side!=a.side and snake.unit_id not in hit:
            # Бонус «Хладнокровия» усиливает только яд змеи, но не урон вазы.
            snake_boost=a.effects.pop("nadjiya_snake_damage_boost",None)
            snake_damage=4+(snake_boost.power if snake_boost is not None else 0)
            _stack(snake,"nadjiya_poison",snake_damage,3,a.unit_id);hit.append(snake.unit_id)
    elif n=="Винс":
        total=b.apply_attack_damage(a.unit_id,t.unit_id,20);hit=[t.unit_id]
    elif n=="Спайк":
        total=b.apply_attack_damage(a.unit_id,t.unit_id,30);hit=[t.unit_id]
        if random.random()<.30:
            for u in _enemies(b,a):
                if u.unit_id!=t.unit_id:
                    d=b.apply_attack_damage(a.unit_id,u.unit_id,10);total+=d
                    if d:hit.append(u.unit_id)
    elif n=="Вольт":
        lvl=a.effects.get("volt_level"); lvl=lvl.power if lvl else 1
        total=b.apply_attack_damage(a.unit_id,t.unit_id,28);hit=[t.unit_id]
        if lvl>=4:
            extra=b.apply_attack_damage(a.unit_id,t.unit_id,14);total+=extra
        if lvl>=2:
            rest=[u for u in _enemies(b,a) if u.unit_id!=t.unit_id]
            rest.sort(key=lambda u:(abs(get_row(u.position)-get_row(t.position))+abs(get_column(u.position)-get_column(t.position)),u.position))
            for u in (rest if lvl>=4 else rest[:2]):
                d=b.apply_attack_damage(a.unit_id,u.unit_id,14);total+=d
                if d:hit.append(u.unit_id)
    elif n=="Честер":
        e=a.effects.get("chester_bells"); count=e.power if e else 1
        for _ in range(count):
            if t.is_alive:total+=b.apply_attack_damage(a.unit_id,t.unit_id,10)
        a.effects["chester_bells"]=Effect("chester_bells",999,1 if count>=4 else count+1,a.unit_id)
        hit=[t.unit_id]
    elif n=="Айси":
        for _ in range(2):
            if not t.is_alive:break
            total+=b.apply_attack_damage(a.unit_id,t.unit_id,13)
            if random.random()<.10:_freeze(b,a,t,1)
        if any(e.name in {"percent_shield","flat_shield","icy_shield"} for e in t.effects.values()):
            sh=t.effects.get("icy_shield")
            t.effects["icy_shield"]=Effect(
                "icy_shield", 999, min(20, (sh.power if sh else 0) + 1),
                a.unit_id, max_power=20,
            )
        hit=[t.unit_id]
    elif n=="Скай":
        rink=a.effects.get("sky_rink")
        if rink:
            steps,damage,freeze=(1,31,0) if random.random()<.65 else (2,45,1)
        else:
            roll=random.random()
            steps,damage,freeze=(1,26,0) if roll<.45 else ((1,31,0) if roll<.80 else (2,45,1))
        for _ in range(steps):_step(b,a,t)
        bonus=a.effects.pop("sky_next_damage",None)
        total=b.apply_attack_damage(a.unit_id,t.unit_id,damage+(bonus.power if bonus else 0))
        if freeze:_freeze(b,a,t,freeze)
        hit=[a.unit_id,t.unit_id]
    return _result(a,t.unit_id,total,hit)

def _ally(b,a,tid):
    t=b.get_unit(tid) if tid is not None else None
    if t is None or not t.is_alive or t.side!=a.side:raise ValueError("Выбери живого союзника.")
    return t
def execute_defense(b,uid,tid):
    a=b.get_unit(uid)
    if a is None or not a.is_alive:raise ValueError("Боец не найден.")
    n=a.fighter_name
    t=_ally(b,a,tid)
    affected=[t.unit_id]; amount=0
    if n=="Байрон":
        amount=-b.heal(t.unit_id,7)
        _stack(t,"byron_heal",7,2,uid)
    elif n=="Лу":
        if any(e.get("kind")=="lou_ice_block_charge" and e.get("source_id")==uid for e in b.delayed_events): raise ValueError("Лу уже заряжает Ледышку.")
        b.delayed_events.append({"kind":"lou_ice_block_charge","source_id":uid,"target_id":t.unit_id,"side":a.side,"remaining_rounds":1,"total_rounds":2})
    elif n=="Наджия":
        _step(b,t,a);t.effects["percent_shield"]=Effect("percent_shield",2,20,uid,True)
    elif n=="Винс":
        for k in list(t.effects):
            if t.effects[k].name in {"poison","byron_poison","nadjiya_poison","chester_poison","stun","burn","slow","weakness","silence","blind","freeze","bleed","damage_taken_up"}:del t.effects[k]
        t.effects["damage_boost"]=Effect("damage_boost",1,25,uid,True)
    elif n=="Спайк":
        healed=b.heal(t.unit_id,t.max_health//10);amount=-healed
        for enemy in _enemies(b,a):
            d=b.apply_attack_damage(uid,enemy.unit_id,healed//2);amount+=d
            if d:affected.append(enemy.unit_id)
    elif n=="Вольт":
        # Усиление Вайта не запускает атаку: оно даёт ему ещё одно облако.
        if t.fighter_name == "Вайт":
            clouds = t.effects.get("white_clouds")
            count = clouds.power if clouds is not None else 0
            t.effects["white_clouds"] = Effect("white_clouds", 999, min(3, count + 1), uid)
        else:
            charge=next((e for e in b.delayed_events if e.get("source_id")==t.unit_id and e.get("kind","").endswith("_basic_charge")),None)
            if charge:
                charge["remaining_rounds"]=max(0,int(charge.get("remaining_rounds",1))-1)
                if charge["remaining_rounds"]==0:
                    from game.abilities import advance_delayed_events
                    advance_delayed_events(b,basic_only=True,side=t.side)
            else:
                enemies=_enemies(b,a)
                if not enemies:raise ValueError("Нет врагов для усиленной атаки.")
                enemy=min(enemies,key=lambda u:(abs(u.position-t.position),u.position))
                amount=b.apply_attack_damage(t.unit_id,enemy.unit_id,max(1,t.attack//2));affected.append(enemy.unit_id)
    elif n=="Честер":
        roll=random.randrange(5)
        if roll==0:
            healed=b.heal(t.unit_id,25)
            amount=-healed
            description=f"Джокер: {t.fighter_name} восстановил {healed} HP"
        elif roll==1:
            t.effects["chester_flat_damage"]=Effect("chester_flat_damage",1,20,uid,True)
            description=f"Джокер: +20% к урону следующей атаки бойца {t.fighter_name}"
        elif roll==2:
            enemies=_enemies(b,a)
            if enemies:
                _step(b,t,min(enemies,key=lambda u:abs(u.position-t.position)))
                description=f"Джокер: {t.fighter_name} сделал шаг к ближайшему врагу"
            else:
                description=f"Джокер: у {t.fighter_name} нет врагов для перемещения"
        elif roll==3:
            t.effects["percent_shield"]=Effect("percent_shield",1,20,uid,True)
            description=f"Джокер: щит −20% входящего урона для {t.fighter_name}"
        else:
            amount=b.apply_damage(t.unit_id,25)
            description=f"Джокер: {t.fighter_name} получил 25 урона"
    elif n=="Вайт":
        missing=max(0,t.max_health-t.current_health)
        healed=b.heal(t.unit_id,missing*55//100);amount=-healed
        t.effects["percent_shield"]=Effect("percent_shield",2,10,uid,True)
    elif n=="Айси":
        e=t.effects.get("icy_shield")
        if e is None:
            current_add = maximum_add = 15
            current = maximum = 15
        else:
            # Повторный щит добавляет к текущей и максимальной прочности
            # предыдущий максимум + 1: 3/15 превращается в 19/31.
            current_add = maximum_add = (e.max_power if e.max_power is not None else e.power) + 1
            current = e.power + current_add
            maximum = (e.max_power if e.max_power is not None else e.power) + maximum_add
        t.effects["icy_shield"]=Effect(
            "icy_shield", 999, current, uid, max_power=maximum,
        )
    elif n=="Скай":
        if t.fighter_name in {"Скай","Айси"}:raise ValueError("Скай не может выбрать себя или Айси.")
        _step(b,a,t)
        amount=b.apply_damage(t.unit_id,max(1,t.current_health*13//100))
        a.effects["sky_next_damage"]=Effect("sky_next_damage",999,amount,uid)
    else:raise ValueError("Защитная способность не найдена.")
    return _result(a,t.unit_id,amount,affected,"defensive",description=description if n=="Честер" else None)

def _spawn(b,a,name,hp,pos):
    if not pos or b.get_unit_at(pos):return None
    uid=max(b.units,default=0)+1;u=BattleUnit(uid,name,a.side,pos,hp,0,is_summon=True);b.add_unit(u);return u
def _free_near_position(b,position):
    choices=[(abs(get_row(p)-get_row(position))+abs(get_column(p)-get_column(position)),p) for p in range(1,26) if b.get_unit_at(p) is None]
    return min(choices)[1] if choices else None
def _free_near(b,u):
    return _free_near_position(b,u.position)
def create_super(name):
    def run(b,uid,tid):
        a=b.get_unit(uid);enemies=_enemies(b,a);allies=_allies(b,a);hit=[];total=0
        if name=="Байрон":
            for e in enemies:total+=b.apply_attack_damage(uid,e.unit_id,45);hit.append(e.unit_id)
            for u in allies:b.heal(u.unit_id,45);hit.append(u.unit_id)
        elif name=="Лу":
            for e in enemies:total+=b.apply_attack_damage(uid,e.unit_id,15);_freeze(b,a,e,4);hit.append(e.unit_id)
        elif name=="Наджия":
            # Если в этом действии была брошена ваза — используем её точку
            # попадания. Иначе ставим змей перед Наджией, со стороны врагов.
            vase_position=a.effects.pop("nadjiya_vase_position",None)
            if vase_position is not None:
                anchor_position=vase_position.power
            else:
                direction=-1 if a.side=="player" else 1
                front_row=get_row(a.position)+direction
                anchor_position=(front_row*5+get_column(a.position)+1) if 0<=front_row<5 else a.position
            for _ in range(3):
                pos=_free_near_position(b,anchor_position)
                if pos is None:break
                snake=_spawn(b,a,"Змея Наджии",8,pos)
                if snake:snake.effects["snake_poison"]=Effect("snake_poison",99,5,uid);hit.append(snake.unit_id)
        elif name=="Винс":
            e=a.effects.get("vince_moths");m=e.power if e else 0
            if m<5:raise ValueError("Винсу нужно минимум 5 мотыльков.")
            if m>=15:targets=list(enemies);dmg=18 if m>=20 else 15
            else:
                rows=sorted({get_row(e.position) for e in enemies})
                if not rows:raise ValueError("Нет врагов.")
                row=random.choice(rows);selected={row}
                if m>=10:selected|={row-1,row+1}
                targets=[e for e in enemies if get_row(e.position) in selected];dmg=12 if m>=10 else 10
            for e in targets:
                total+=b.apply_attack_damage(uid,e.unit_id,dmg)
                e.effects["vince_mark"]=Effect("vince_mark",3,m*3,uid,True);hit.append(e.unit_id)
            if m>=20:return _result(a,None,total,hit,"ability",True)
        elif name=="Спайк":
            for e in enemies:
                d=b.apply_attack_damage(uid,e.unit_id,20);total+=d
                b.heal(uid,8)
                hit.append(e.unit_id)
        elif name=="Вольт":
            if not enemies:raise ValueError("Нет врагов.")
            e=min(enemies,key=lambda u:(abs(u.position-a.position),u.position));_step(b,a,e)
            total=b.apply_attack_damage(uid,e.unit_id,25);hit=[e.unit_id]
            old=a.effects.get("volt_level");a.effects["volt_level"]=Effect("volt_level",999,min(4,(old.power if old else 1)+1),uid)
        elif name=="Честер":
            roll=random.randrange(5)
            if roll==0:
                for e in enemies:total+=b.apply_attack_damage(uid,e.unit_id,50);hit.append(e.unit_id)
            elif roll==1:
                for e in enemies:_stack(e,"chester_poison",8,4,uid);hit.append(e.unit_id)
            elif roll==2:_stack(a,"vince_heal",15,3,uid);hit=[uid]
            elif roll==3 and enemies:
                e=random.choice(enemies);b.apply_stun(e.unit_id,2);total=b.apply_attack_damage(uid,e.unit_id,15);hit=[e.unit_id]
            else:
                for u in list(b.get_alive_units()):
                    if u.unit_id!=uid:total+=b.apply_damage(u.unit_id,20);hit.append(u.unit_id)
        elif name=="Вайт":
            for u in allies:
                u.effects["white_regen"]=Effect("white_regen",3,12,uid,False)
                u.effects["dodge_chance"]=Effect("dodge_chance",3,45,uid,True);hit.append(u.unit_id)
        elif name=="Айси":
            pos=_free_near(b,a)
            if pos is None:raise ValueError("Нет клетки для турели.")
            u=_spawn(b,a,"Снежная турель",55,pos)
            if u:hit=[u.unit_id]
        elif name=="Скай":
            for u in list(b.get_alive_units()):
                if u.fighter_name in {"Скай","Айси"}:continue
                total+=b.apply_attack_damage(uid,u.unit_id,15);_freeze(b,a,u,2);hit.append(u.unit_id)
            a.effects["sky_rink"]=Effect("sky_rink",2,1,uid,True)
        return _result(a,tid,total,hit,"ability")
    return run

def register_new_fighters(executor):
    for name,ability_id in SUPER_IDS.items():executor.register_ability(ability_id,create_super(name))
    for name in NAMES:executor.register_defensive(name,execute_defense)

def tick_new_effects(b,unit):
    total=0
    for key in list(unit.effects):
        e=unit.effects.get(key)
        if e is None:continue
        if e.name in {"byron_poison","beach_byron_poison","nadjiya_poison","chester_poison","snake_poison"}:
            dmg=e.power*80//100 if unit.fighter_name=="Наджия" else e.power
            total+=b.apply_damage(unit.unit_id,dmg)
        elif e.name in {"vince_heal","white_regen"}:b.heal(unit.unit_id,e.power)
        if not unit.is_alive:return total
        if e.name in {"byron_poison","beach_byron_poison","nadjiya_poison","chester_poison","snake_poison","vince_heal","white_regen"}:
            e.duration-=1
            if e.duration<=0:unit.effects.pop(key,None)
    # Единая шкала заморозки для Лу, Айси, Скай и любых будущих источников.
    legacy=unit.effects.pop("lou_freeze_points",None)
    freeze=unit.effects.get("freeze_points")
    if legacy is not None:
        if freeze is None:
            unit.effects["freeze_points"]=legacy
            freeze=legacy
        else:
            freeze.power=min(8,freeze.power+legacy.power)
    if freeze is not None and freeze.power >= 8:
        unit.effects.pop("freeze_points", None)
        b.apply_stun(unit.unit_id, 1, source_id=freeze.source_id)
        return total
    if freeze and freeze.power>0:
        if freeze.skip_first_tick:freeze.skip_first_tick=False
        else:
            freeze.power-=1
            if freeze.power<=0:unit.effects.pop("freeze_points",None)
    return total

def tick_new_round_effects(b,side):
    # tick_round_effects("player") вызывается после вражеской фазы,
    # то есть в начале нового хода игрока: турель стреляет именно здесь.
    if side=="player":
        # Пассивка Винса: он начинает бой с 1 мотыльком и получает ещё
        # одного в начале каждого нового хода игрока, после фазы врагов.
        for vince in b.get_alive_units("player"):
            if vince.fighter_name == "Винс":
                moths = vince.effects.get("vince_moths")
                if moths is None:
                    vince.effects["vince_moths"] = Effect("vince_moths", 999, 2, vince.unit_id)
                else:
                    moths.power += 1

        # Лечение Байрона срабатывает один раз в начале фазы игрока,
        # а не после каждого отдельного действия союзника.
        for ally in b.get_alive_units("player"):
            for key, effect in list(ally.effects.items()):
                if effect.name != "byron_heal":
                    continue
                b.heal(ally.unit_id, effect.power)
                effect.duration -= 1
                if effect.duration <= 0:
                    ally.effects.pop(key, None)

        # Змеи, призванные в прошлый ход, срабатывают только в начале
        # следующего хода игрока: отравляют всех врагов и исчезают.
        for snake in list(b.get_alive_units("player")):
            if snake.is_summon and snake.fighter_name=="Змея Наджии":
                marker=snake.effects.get("snake_poison")
                source_id=marker.source_id if marker and marker.source_id is not None else snake.unit_id
                for enemy in list(b.get_alive_units("enemy")):
                    _stack(enemy,"nadjiya_poison",5,2,source_id)
                snake.current_health=0
                snake.is_alive=False
                snake.effects.clear()

        turrets=[u for u in b.get_alive_units() if u.is_summon and u.fighter_name=="Снежная турель"]
        target=b.get_unit(getattr(b,"last_enemy_attacker_id",None))
        if target is not None and target.is_alive and target.side=="enemy" and turrets:
            owners=[u for u in b.get_alive_units("player") if u.fighter_name=="Айси"]
            total_damage=0
            affected=[]
            first_turret=turrets[0]
            for turret in turrets:
                if not target.is_alive:
                    break
                dealt=b.apply_attack_damage(turret.unit_id,target.unit_id,14)
                total_damage+=dealt
                if dealt>0 and target.unit_id not in affected:
                    affected.append(target.unit_id)
                if target.is_alive and owners and random.random()<.25:
                    _freeze(b,owners[0],target,2)
            if total_damage or affected:
                return {
                    "unit_id": first_turret.unit_id, "kind": "attack",
                    "target_id": target.unit_id, "damage": total_damage,
                    "affected_target_ids": affected, "skipped": False,
                    "shield_applied": False, "turret_attack": True,
                }
        return None
    if side!="enemy":return None
