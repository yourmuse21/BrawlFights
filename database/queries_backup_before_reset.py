from __future__ import annotations

class InsufficientFundsError(Exception): pass
class PlayerNotFoundError(Exception): pass

async def _grant_fighter(connection,user_id,fighter_name):
    fighter_id=await connection.fetchval("SELECT fighter_id FROM fighters WHERE name=$1",fighter_name)
    if fighter_id is None: raise ValueError(f"Боец «{fighter_name}» отсутствует в каталоге.")
    result=await connection.fetchval("""INSERT INTO player_fighters(user_id,fighter_id) VALUES($1,$2)
        ON CONFLICT(user_id,fighter_id) DO NOTHING RETURNING player_fighter_id""",user_id,fighter_id)
    if result is not None:
        default_skin = await connection.fetchval("SELECT skin_id FROM skins WHERE fighter_id=$1 AND is_default=TRUE ORDER BY skin_id LIMIT 1", fighter_id)
        if default_skin is not None:
            await connection.execute("UPDATE player_fighters SET active_skin_id=$2 WHERE player_fighter_id=$1", result, default_skin)
            await connection.execute("INSERT INTO player_skins(user_id,skin_id) VALUES($1,$2) ON CONFLICT DO NOTHING", user_id, default_skin)
    return result is not None

async def register_player(pool,user_id,username,display_name):
    async with pool.acquire() as c:
        async with c.transaction():
            created=await c.fetchval("""INSERT INTO players(user_id,username,display_name,coins,gems)
                VALUES($1,$2,$3,100,10) ON CONFLICT(user_id) DO NOTHING RETURNING user_id""",user_id,username,display_name)
            if created:
                for currency,amount in (("coins",100),("gems",10)):
                    await c.execute("""INSERT INTO currency_transactions(user_id,currency,operation,amount,balance_after,reason)
                        VALUES($1,$2,'credit',$3,$3,'Стартовый бонус')""",user_id,currency,amount)
                await _grant_fighter(c,user_id,"Шелли")
                await c.execute("""INSERT INTO tutorial_progress(user_id,current_step) VALUES($1,'intro')
                    ON CONFLICT(user_id) DO NOTHING""",user_id)
            else:
                await c.execute("UPDATE players SET username=$2,display_name=$3,updated_at=NOW() WHERE user_id=$1",user_id,username,display_name)
            # Поддержка аккаунтов, созданных до внедрения обучения.
            await c.execute("""INSERT INTO tutorial_progress(user_id,current_step)
                VALUES($1,'intro') ON CONFLICT(user_id) DO NOTHING""", user_id)
            return bool(created)

async def get_player(pool,user_id):
    async with pool.acquire() as c: return await c.fetchrow("SELECT * FROM players WHERE user_id=$1",user_id)

async def change_currency(pool,user_id,currency,amount,operation,reason):
    if currency not in ("coins","gems") or operation not in ("credit","debit"): raise ValueError("Некорректная валютная операция.")
    if isinstance(amount,bool) or not isinstance(amount,int) or amount<=0: raise ValueError("Сумма должна быть положительным целым числом.")
    if not isinstance(reason,str) or not reason.strip(): raise ValueError("Не указана причина операции.")
    async with pool.acquire() as c:
        async with c.transaction():
            sign="+" if operation=="credit" else "-"
            condition="" if operation=="credit" else f" AND {currency}>=$2"
            balance=await c.fetchval(f"UPDATE players SET {currency}={currency}{sign}$2,updated_at=NOW() WHERE user_id=$1{condition} RETURNING {currency}",user_id,amount)
            if balance is None:
                exists=await c.fetchval("SELECT EXISTS(SELECT 1 FROM players WHERE user_id=$1)",user_id)
                if not exists: raise PlayerNotFoundError("Игрок не найден.")
                raise InsufficientFundsError("Недостаточно средств.")
            await c.execute("""INSERT INTO currency_transactions(user_id,currency,operation,amount,balance_after,reason)
                VALUES($1,$2,$3,$4,$5,$6)""",user_id,currency,operation,amount,balance,reason.strip())
            return balance

async def add_currency(pool,user_id,currency,amount,reason): return await change_currency(pool,user_id,currency,amount,"credit",reason)
async def spend_currency(pool,user_id,currency,amount,reason): return await change_currency(pool,user_id,currency,amount,"debit",reason)

async def get_currency_history(pool,user_id,limit=10):
    if not 1<=limit<=100: raise ValueError("Лимит должен быть от 1 до 100.")
    async with pool.acquire() as c:
        return await c.fetch("SELECT * FROM currency_transactions WHERE user_id=$1 ORDER BY created_at DESC,transaction_id DESC LIMIT $2",user_id,limit)

async def grant_fighter(pool,user_id,fighter_name):
    async with pool.acquire() as c:
        async with c.transaction(): return await _grant_fighter(c,user_id,fighter_name)

async def get_owned_fighters(pool,user_id):
    async with pool.acquire() as c:
        return await c.fetch("""SELECT pf.player_fighter_id,pf.level,pf.experience,pf.active_skin_id,f.fighter_id,f.name,f.description,
            f.rarity,f.base_health,f.base_attack FROM player_fighters pf
            JOIN fighters f USING(fighter_id) WHERE pf.user_id=$1 ORDER BY pf.obtained_at,pf.player_fighter_id""",user_id)

async def get_tutorial_progress(pool,user_id):
    async with pool.acquire() as c: return await c.fetchrow("SELECT * FROM tutorial_progress WHERE user_id=$1",user_id)

async def set_tutorial_step(pool,user_id,step):
    async with pool.acquire() as c:
        return await c.fetchval("""UPDATE tutorial_progress SET current_step=$2,
            completed_at=CASE WHEN $2='completed' THEN COALESCE(completed_at,NOW()) ELSE completed_at END,
            updated_at=NOW() WHERE user_id=$1 RETURNING user_id""",user_id,step) is not None

async def complete_tutorial(pool,user_id):
    async with pool.acquire() as c:
        async with c.transaction():
            row=await c.fetchrow("SELECT completed_at FROM tutorial_progress WHERE user_id=$1 FOR UPDATE",user_id)
            if row is None: raise PlayerNotFoundError("Прогресс обучения не найден.")
            if row["completed_at"] is not None: return False
            await _grant_fighter(c,user_id,"Поко")
            await c.execute("UPDATE tutorial_progress SET current_step='completed',completed_at=NOW(),updated_at=NOW() WHERE user_id=$1",user_id)
            return True

async def complete_campaign_level(pool, user_id, level, coins=25):
    """Завершает уровень идемпотентно.

    Первая победа выдаёт награды, указанные в конфигурации уровня.
    Повторное прохождение выдаёт coins монет. Все изменения выполняются
    в одной транзакции, поэтому при ошибке не останется частично выданных наград.
    """
    if not 1 <= level <= 25:
        raise ValueError("Уровень должен быть от 1 до 25.")
    if isinstance(coins, bool) or not isinstance(coins, int) or coins < 0:
        raise ValueError("Количество монет за повторное прохождение должно быть неотрицательным целым числом.")

    from game.campaign import get_campaign_level

    cfg = get_campaign_level(level) or {}
    reward = cfg.get("reward") or {}

    async with pool.acquire() as c:
        async with c.transaction():
            # Блокируем игрока: это не позволяет двум одновременным победам
            # одновременно посчитать уровень впервые пройденным.
            player_exists = await c.fetchval(
                "SELECT user_id FROM players WHERE user_id=$1 FOR UPDATE",
                user_id,
            )
            if player_exists is None:
                raise PlayerNotFoundError("Игрок не найден.")

            previous = await c.fetchval(
                "SELECT is_completed FROM campaign_progress "
                "WHERE user_id=$1 AND level_number=$2 FOR UPDATE",
                user_id,
                level,
            )
            first_clear = not bool(previous)

            await c.execute(
                """INSERT INTO campaign_progress(
                       user_id, level_number, is_completed, stars, completed_at
                   )
                   VALUES($1, $2, TRUE, 1, NOW())
                   ON CONFLICT(user_id, level_number) DO UPDATE SET
                       is_completed=TRUE,
                       stars=GREATEST(campaign_progress.stars, 1),
                       completed_at=COALESCE(
                           campaign_progress.completed_at, NOW()
                       )""",
                user_id,
                level,
            )

            await c.execute(
                """UPDATE players
                   SET campaign_level=GREATEST(campaign_level, $2 + 1),
                       updated_at=NOW()
                   WHERE user_id=$1""",
                user_id,
                level,
            )

            coin_reward = int(reward.get("coins", 0)) if first_clear else coins
            balance = await c.fetchval(
                """UPDATE players
                   SET coins=coins + $2, updated_at=NOW()
                   WHERE user_id=$1
                   RETURNING coins""",
                user_id,
                coin_reward,
            )

            if balance is None:
                raise PlayerNotFoundError("Игрок не найден.")

            if coin_reward > 0:
                reason = (
                    f"Первая победа на уровне {level}"
                    if first_clear
                    else f"Повторное прохождение уровня {level}"
                )
                await c.execute(
                    """INSERT INTO currency_transactions(
                           user_id, currency, operation, amount, balance_after, reason
                       )
                       VALUES($1, 'coins', 'credit', $2, $3, $4)""",
                    user_id,
                    coin_reward,
                    balance,
                    reason,
                )
                await c.execute(
                    """INSERT INTO player_rewards(
                           user_id, reward_type, reward_data, source
                       )
                       VALUES(
                           $1,
                           'campaign_coins',
                           jsonb_build_object(
                               'amount', $2::integer,
                               'level', $3::integer
                           ),
                           'campaign'
                       )""",
                    user_id,
                    coin_reward,
                    level,
                )

            if first_clear and reward.get("fighter"):
                fighter_name = reward["fighter"]
                await _grant_fighter(c, user_id, fighter_name)
                await c.execute(
                    """INSERT INTO player_rewards(
                           user_id, reward_type, reward_data, source
                       )
                       VALUES(
                           $1,
                           'campaign_fighter',
                           jsonb_build_object(
                               'name', $2::text,
                               'level', $3::integer
                           ),
                           'campaign'
                       )""",
                    user_id,
                    fighter_name,
                    level,
                )

            if first_clear and reward.get("item"):
                item_name = reward["item"]
                item_id = await c.fetchval(
                    "SELECT item_id FROM inventory_items WHERE name=$1",
                    item_name,
                )
                if item_id is None:
                    raise ValueError(
                        f"Предмет кампании «{item_name}» отсутствует "
                        "в каталоге инвентаря."
                    )

                # Выдаём предмет в инвентарь; повторное прохождение сюда
                # не попадёт, поэтому уникальная награда не дублируется.
                await c.execute(
                    """INSERT INTO player_inventory(user_id, item_id, quantity)
                       VALUES($1, $2, 1)
                       ON CONFLICT(user_id, item_id) DO UPDATE
                       SET quantity=player_inventory.quantity + 1""",
                    user_id,
                    item_id,
                )
                await c.execute(
                    """INSERT INTO player_rewards(
                           user_id, reward_type, reward_data, source
                       )
                       VALUES(
                           $1,
                           'campaign_item',
                           jsonb_build_object(
                               'name', $2::text,
                               'item_type', $3::text,
                               'level', $4::integer
                           ),
                           'campaign'
                       )""",
                    user_id,
                    item_name,
                    reward.get("item_type"),
                    level,
                )

            starr_drops = int(reward.get("starr_drops", 0)) if first_clear else 0
            if starr_drops < 0:
                raise ValueError("Количество Starr Drop в награде не может быть отрицательным.")

            for _ in range(starr_drops):
                await c.execute(
                    """INSERT INTO starr_drops(
                           user_id, reward_type, reward_data
                       )
                       VALUES(
                           $1,
                           'campaign',
                           jsonb_build_object('level', $2::integer)
                       )""",
                    user_id,
                    level,
                )

            return {
                "balance": balance,
                "coins_awarded": coin_reward,
                "first_clear": first_clear,
                "fighter": reward.get("fighter") if first_clear else None,
                "item": reward.get("item") if first_clear else None,
                "item_type": reward.get("item_type") if first_clear else None,
                "starr_drops": starr_drops,
            }

async def get_campaign_progress(pool,user_id):
    async with pool.acquire() as c:
        return await c.fetch("SELECT level_number,is_completed,stars FROM campaign_progress WHERE user_id=$1 ORDER BY level_number",user_id)

async def purchase_fighter(pool,user_id,fighter_name,price=100):
    async with pool.acquire() as c:
        async with c.transaction():
            fighter_id=await c.fetchval("SELECT fighter_id FROM fighters WHERE name=$1 AND is_available=TRUE",fighter_name)
            if fighter_id is None: raise ValueError("Боец недоступен.")
            owned=await c.fetchval("SELECT EXISTS(SELECT 1 FROM player_fighters WHERE user_id=$1 AND fighter_id=$2)",user_id,fighter_id)
            if owned: raise ValueError("Этот боец уже есть в коллекции.")
            balance=await c.fetchval("UPDATE players SET gems=gems-$2,updated_at=NOW() WHERE user_id=$1 AND gems >= $2 RETURNING gems",user_id,price)
            if balance is None: raise InsufficientFundsError("Недостаточно гемов.")
            pf_id=await c.fetchval("INSERT INTO player_fighters(user_id,fighter_id) VALUES($1,$2) RETURNING player_fighter_id",user_id,fighter_id)
            default_skin=await c.fetchval("SELECT skin_id FROM skins WHERE fighter_id=$1 AND is_default=TRUE ORDER BY skin_id LIMIT 1",fighter_id)
            if default_skin is not None:
                await c.execute("UPDATE player_fighters SET active_skin_id=$2 WHERE player_fighter_id=$1",pf_id,default_skin)
                await c.execute("INSERT INTO player_skins(user_id,skin_id) VALUES($1,$2) ON CONFLICT DO NOTHING",user_id,default_skin)
            await c.execute("""INSERT INTO currency_transactions(user_id,currency,operation,amount,balance_after,reason)
                VALUES($1,'gems','debit',$2,$3,$4)""",user_id,price,balance,f"Покупка бойца {fighter_name}")
            return True


# ---------- Команда игрока ----------
async def _get_or_create_team(c, user_id):
    """Получает или создаёт активную команду на уже открытом соединении."""
    # Блокировка игрока сериализует одновременное первое создание команды.
    player_id = await c.fetchval(
        "SELECT user_id FROM players WHERE user_id=$1 FOR UPDATE", user_id
    )
    if player_id is None:
        raise PlayerNotFoundError("Игрок не найден.")
    team=await c.fetchrow("SELECT team_id FROM player_teams WHERE user_id=$1 AND is_active=TRUE",user_id)
    if team is None:
        team_id=await c.fetchval("INSERT INTO player_teams(user_id,name,is_active) VALUES($1,'Основная команда',TRUE) RETURNING team_id",user_id)
        owned=await c.fetch("SELECT player_fighter_id FROM player_fighters WHERE user_id=$1 ORDER BY obtained_at LIMIT 3",user_id)
        for slot,row in enumerate(owned,1):
            await c.execute("INSERT INTO team_slots(team_id,user_id,slot,player_fighter_id) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING",team_id,user_id,slot,row["player_fighter_id"])
        return team_id
    return team["team_id"]


async def get_or_create_team(pool,user_id):
    async with pool.acquire() as c:
        async with c.transaction():
            return await _get_or_create_team(c, user_id)

async def get_team(pool,user_id):
    team_id=await get_or_create_team(pool,user_id)
    async with pool.acquire() as c:
        return await c.fetch("""SELECT ts.slot,pf.player_fighter_id,f.name,pf.level,f.base_health,f.base_attack
            FROM team_slots ts JOIN player_fighters pf ON pf.player_fighter_id=ts.player_fighter_id
            JOIN fighters f ON f.fighter_id=pf.fighter_id WHERE ts.team_id=$1 ORDER BY ts.slot""",team_id)

async def set_team_slot(pool,user_id,slot,player_fighter_id):
    if slot not in (1,2,3): raise ValueError("Слот команды должен быть от 1 до 3.")
    async with pool.acquire() as c:
        async with c.transaction():
            team_id=await _get_or_create_team(c,user_id)
            owned=await c.fetchval("SELECT EXISTS(SELECT 1 FROM player_fighters WHERE user_id=$1 AND player_fighter_id=$2)",user_id,player_fighter_id)
            if not owned: raise ValueError("Этот боец не принадлежит тебе.")
            duplicate=await c.fetchval("SELECT EXISTS(SELECT 1 FROM team_slots WHERE team_id=$1 AND player_fighter_id=$2 AND slot<>$3)",team_id,player_fighter_id,slot)
            if duplicate: raise ValueError("Этот боец уже находится в другом слоте.")
            await c.execute("INSERT INTO team_slots(team_id,user_id,slot,player_fighter_id) VALUES($1,$2,$3,$4) ON CONFLICT(team_id,slot) DO UPDATE SET player_fighter_id=EXCLUDED.player_fighter_id",team_id,user_id,slot,player_fighter_id)


async def clear_team_slot(pool, user_id, slot):
    """Освобождает слот активной команды, не затрагивая коллекцию бойцов."""
    if slot not in (1, 2, 3):
        raise ValueError("Слот команды должен быть от 1 до 3.")
    async with pool.acquire() as c:
        async with c.transaction():
            team_id = await _get_or_create_team(c, user_id)
            result = await c.execute(
                "DELETE FROM team_slots WHERE team_id=$1 AND user_id=$2 AND slot=$3",
                team_id, user_id, slot,
            )
            return result.endswith("1")

# ---------- Инвентарь ----------
async def get_inventory(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetch("""SELECT ii.item_id,ii.name,ii.description,ii.item_type,pi.quantity
            FROM player_inventory pi JOIN inventory_items ii USING(item_id)
            WHERE pi.user_id=$1 AND pi.quantity>0
            ORDER BY CASE ii.item_type WHEN 'weapon' THEN 1 WHEN 'defense' THEN 2 ELSE 3 END,ii.name""", user_id)


# ---------- Экипировка ----------
async def get_equipment(pool,user_id):
    async with pool.acquire() as c:
        return await c.fetch("""SELECT pe.player_equipment_id,pe.fighter_id,pe.is_equipped,et.name,et.equipment_type,et.rarity,et.base_stats,et.effect
            FROM player_equipment pe JOIN equipment_templates et USING(equipment_id)
            WHERE pe.user_id=$1 ORDER BY pe.obtained_at DESC""",user_id)

async def equip_item(pool,user_id,item_id,player_fighter_id):
    async with pool.acquire() as c:
        async with c.transaction():
            item=await c.fetchrow("SELECT equipment_type FROM player_equipment WHERE player_equipment_id=$1 AND user_id=$2 FOR UPDATE",item_id,user_id)
            if item is None: raise ValueError("Предмет не найден.")
            owned=await c.fetchval("SELECT EXISTS(SELECT 1 FROM player_fighters WHERE player_fighter_id=$1 AND user_id=$2)",player_fighter_id,user_id)
            if not owned: raise ValueError("Боец не принадлежит тебе.")
            await c.execute("UPDATE player_equipment SET is_equipped=FALSE WHERE user_id=$1 AND fighter_id=$2 AND equipment_type=$3",user_id,player_fighter_id,item["equipment_type"])
            await c.execute("UPDATE player_equipment SET fighter_id=$2,is_equipped=TRUE WHERE player_equipment_id=$1",item_id,player_fighter_id)

async def upgrade_equipment(pool,user_id,item_id):
    costs={"common":("rare",250),"rare":("epic",400)}
    async with pool.acquire() as c:
        async with c.transaction():
            row=await c.fetchrow("""SELECT pe.equipment_id,et.name,et.rarity,et.equipment_type,pe.fighter_id
                FROM player_equipment pe JOIN equipment_templates et USING(equipment_id)
                WHERE pe.player_equipment_id=$1 AND pe.user_id=$2 FOR UPDATE""",item_id,user_id)
            if row is None: raise ValueError("Предмет не найден.")
            if row["rarity"] not in costs: raise ValueError("Предмет уже эпический.")
            new_rarity,cost=costs[row["rarity"]]
            # Названия шаблонов меняются между редкостями (например,
            # «Простой клинок» -> «Укреплённый клинок»), поэтому связь
            # уровня улучшения определяется типом слота и следующей редкостью.
            new_id=await c.fetchval(
                "SELECT equipment_id FROM equipment_templates WHERE equipment_type=$1 AND rarity=$2 ORDER BY equipment_id LIMIT 1",
                row["equipment_type"], new_rarity,
            )
            if new_id is None: raise ValueError("Следующий уровень предмета отсутствует в каталоге.")
            balance=await c.fetchval("UPDATE players SET coins=coins-$2,updated_at=NOW() WHERE user_id=$1 AND coins >= $2 RETURNING coins",user_id,cost)
            if balance is None: raise InsufficientFundsError("Недостаточно монет.")
            await c.execute("UPDATE player_equipment SET equipment_id=$2 WHERE player_equipment_id=$1",item_id,new_id)
            await c.execute("""INSERT INTO currency_transactions(user_id,currency,operation,amount,balance_after,reason)
                VALUES($1,'coins','debit',$2,$3,'Улучшение экипировки')""",user_id,cost,balance)
            return new_rarity,balance

async def _grant_random_equipment(c, user_id):
    """Выдаёт случайный обычный предмет из существующего каталога."""
    row = await c.fetchrow(
        "SELECT equipment_id,name,rarity FROM equipment_templates WHERE rarity='common' ORDER BY RANDOM() LIMIT 1"
    )
    if row is None:
        return None
    player_equipment_id = await c.fetchval(
        "INSERT INTO player_equipment(user_id,equipment_id) VALUES($1,$2) RETURNING player_equipment_id",
        user_id, row["equipment_id"],
    )
    return {"player_equipment_id": player_equipment_id, "name": row["name"], "rarity": row["rarity"]}


async def grant_random_equipment(pool,user_id):
    async with pool.acquire() as c:
        async with c.transaction():
            reward = await _grant_random_equipment(c, user_id)
            if reward is None:
                raise ValueError("Каталог обычной экипировки пуст.")
            return reward["player_equipment_id"]


# ---------- Starr Drop ----------
STARR_DROP_REWARD_TYPES = ("fighter", "equipment", "coins")
STARR_DROP_COIN_REWARD = 50


async def _open_starr_drop(c, user_id, drop_id):
    """Атомарно открывает один ожидающий Starr Drop и выдаёт награду.

    Временная таблица выпадения: три равновероятных типа награды.
    Если уникальные бойцы закончились или каталог экипировки пуст,
    соответствующая ветка безопасно заменяется монетами.
    """
    import json
    import random

    player = await c.fetchval("SELECT user_id FROM players WHERE user_id=$1 FOR UPDATE", user_id)
    if player is None:
        raise PlayerNotFoundError("Игрок не найден.")
    drop = await c.fetchrow(
        "SELECT drop_id,reward_type,reward_data FROM starr_drops "
        "WHERE drop_id=$1 AND user_id=$2 AND opened_at IS NULL FOR UPDATE",
        drop_id, user_id,
    )
    if drop is None:
        raise ValueError("Этот Starr Drop уже открыт или не принадлежит тебе.")

    source = drop["reward_type"]
    source_data = drop["reward_data"] or {}
    if isinstance(source_data, str):
        source_data = json.loads(source_data)

    reward_type = random.choice(STARR_DROP_REWARD_TYPES)
    reward = None
    if reward_type == "fighter":
        fighter = await c.fetchrow(
            """SELECT fighter_id,name FROM fighters f WHERE is_available=TRUE
               AND NOT EXISTS(SELECT 1 FROM player_fighters pf WHERE pf.user_id=$1 AND pf.fighter_id=f.fighter_id)
               ORDER BY RANDOM() LIMIT 1""",
            user_id,
        )
        if fighter is not None and await _grant_fighter(c, user_id, fighter["name"]):
            reward = {"type": "fighter", "name": fighter["name"]}
        else:
            reward_type = "coins"

    if reward_type == "equipment":
        equipment = await _grant_random_equipment(c, user_id)
        if equipment is not None:
            reward = {"type": "equipment", "name": equipment["name"], "rarity": equipment["rarity"],
                      "player_equipment_id": equipment["player_equipment_id"]}
        else:
            reward_type = "coins"

    if reward_type == "coins":
        balance = await c.fetchval(
            "UPDATE players SET coins=coins+$2,updated_at=NOW() WHERE user_id=$1 RETURNING coins",
            user_id, STARR_DROP_COIN_REWARD,
        )
        if balance is None:
            raise PlayerNotFoundError("Игрок не найден.")
        await c.execute(
            """INSERT INTO currency_transactions(user_id,currency,operation,amount,balance_after,reason)
               VALUES($1,'coins','credit',$2,$3,'Открытие Starr Drop')""",
            user_id, STARR_DROP_COIN_REWARD, balance,
        )
        reward = {"type": "coins", "amount": STARR_DROP_COIN_REWARD, "balance": balance}

    final_data = {**source_data, **reward, "source": source}
    await c.execute(
        "UPDATE starr_drops SET reward_type=$2,reward_data=$3::jsonb,opened_at=NOW() WHERE drop_id=$1",
        drop_id, reward_type, json.dumps(final_data, ensure_ascii=False),
    )
    await c.execute(
        "INSERT INTO player_rewards(user_id,reward_type,reward_data,source) VALUES($1,$2,$3::jsonb,'starr_drop')",
        user_id, reward_type, json.dumps(final_data, ensure_ascii=False),
    )
    return {**reward, "drop_id": drop_id, "source": source, "level": source_data.get("level")}


async def get_pending_campaign_starr_drops(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetch(
            """SELECT drop_id,reward_data,created_at FROM starr_drops
               WHERE user_id=$1 AND reward_type='campaign' AND opened_at IS NULL
               ORDER BY created_at,drop_id""",
            user_id,
        )


async def open_campaign_starr_drop(pool, user_id, drop_id):
    async with pool.acquire() as c:
        async with c.transaction():
            return await _open_starr_drop(c, user_id, drop_id)


# ---------- Ежедневная награда ----------
async def record_campaign_win(pool,user_id):
    async with pool.acquire() as c:
        async with c.transaction():
            await c.execute("""INSERT INTO player_daily_stats(user_id,stat_date,wins,daily_drop_claimed)
                VALUES($1,CURRENT_DATE,1,FALSE)
                ON CONFLICT(user_id) DO UPDATE SET
                wins=CASE WHEN player_daily_stats.stat_date=CURRENT_DATE THEN player_daily_stats.wins+1 ELSE 1 END,
                daily_drop_claimed=CASE WHEN player_daily_stats.stat_date=CURRENT_DATE THEN player_daily_stats.daily_drop_claimed ELSE FALSE END,
                stat_date=CURRENT_DATE""",user_id)
            return await c.fetchrow("SELECT wins,daily_drop_claimed FROM player_daily_stats WHERE user_id=$1",user_id)

async def claim_daily_starr_drop(pool,user_id):
    import json
    async with pool.acquire() as c:
        async with c.transaction():
            row=await c.fetchrow("SELECT wins,daily_drop_claimed FROM player_daily_stats WHERE user_id=$1 AND stat_date=CURRENT_DATE FOR UPDATE",user_id)
            if row is None or row["wins"]<3: raise ValueError("Сначала одержи 3 победы за сегодня.")
            if row["daily_drop_claimed"]: raise ValueError("Ежедневный Starr Drop уже получен.")
            await c.execute("UPDATE player_daily_stats SET daily_drop_claimed=TRUE WHERE user_id=$1",user_id)
            drop_id=await c.fetchval(
                "INSERT INTO starr_drops(user_id,reward_type,reward_data) VALUES($1,'daily','{}'::jsonb) RETURNING drop_id",
                user_id,
            )
            return await _open_starr_drop(c,user_id,drop_id)

# ---------- Данные для боёв и экранов прогрессии ----------
async def get_team_battle_stats(pool, user_id):
    """Возвращает активную команду с учётом надетой экипировки."""
    async with pool.acquire() as c:
        async with c.transaction():
            team_id = await _get_or_create_team(c, user_id)
            return await c.fetch("""
            SELECT pf.player_fighter_id, pf.level, f.name,
                   f.base_health + COALESCE(SUM(
                       CASE WHEN et.equipment_type='defense'
                            THEN COALESCE((et.base_stats->>'health')::int,0)
                            ELSE 0 END
                   ),0) AS base_health,
                   f.base_attack AS base_attack,
                   COALESCE(SUM(
                       CASE WHEN et.equipment_type='weapon'
                            THEN COALESCE((et.base_stats->>'attack')::int,0)
                            ELSE 0 END
                   ),0) AS weapon_damage_bonus
            FROM team_slots ts
            JOIN player_fighters pf ON pf.player_fighter_id=ts.player_fighter_id
            JOIN fighters f ON f.fighter_id=pf.fighter_id
            LEFT JOIN player_equipment pe ON pe.user_id=ts.user_id
                AND pe.fighter_id=pf.player_fighter_id AND pe.is_equipped=TRUE
            LEFT JOIN equipment_templates et ON et.equipment_id=pe.equipment_id
            WHERE ts.team_id=$1
            GROUP BY ts.slot,pf.player_fighter_id,pf.level,f.name,f.base_health,f.base_attack
            ORDER BY ts.slot
        """, team_id)

async def get_daily_stats(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetchrow("""SELECT wins,daily_drop_claimed FROM player_daily_stats
            WHERE user_id=$1 AND stat_date=CURRENT_DATE""", user_id)

async def get_equipment_for_player(pool, user_id):
    return await get_equipment(pool, user_id)

async def get_owned_skins(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetch("""SELECT ps.skin_id,s.name,f.name AS fighter_name
            FROM player_skins ps JOIN skins s USING(skin_id)
            JOIN fighters f USING(fighter_id) WHERE ps.user_id=$1 ORDER BY f.name,s.name""", user_id)

async def purchase_skin(pool, user_id, skin_id, price=50):
    async with pool.acquire() as c:
        async with c.transaction():
            skin = await c.fetchrow("SELECT skin_id,name FROM skins WHERE skin_id=$1 AND is_default=FALSE", skin_id)
            if skin is None:
                raise ValueError("Скин недоступен.")
            fighter_owned = await c.fetchval("SELECT EXISTS(SELECT 1 FROM player_fighters WHERE user_id=$1 AND fighter_id=(SELECT fighter_id FROM skins WHERE skin_id=$2))", user_id, skin_id)
            if not fighter_owned:
                raise ValueError("Сначала открой соответствующего бойца.")
            exists = await c.fetchval("SELECT EXISTS(SELECT 1 FROM player_skins WHERE user_id=$1 AND skin_id=$2)", user_id, skin_id)
            if exists:
                raise ValueError("Этот скин уже есть.")
            balance = await c.fetchval("UPDATE players SET gems=gems-$2,updated_at=NOW() WHERE user_id=$1 AND gems >= $2 RETURNING gems", user_id, price)
            if balance is None:
                raise InsufficientFundsError("Недостаточно гемов.")
            await c.execute("INSERT INTO player_skins(user_id,skin_id) VALUES($1,$2)", user_id, skin_id)
            await c.execute("""INSERT INTO currency_transactions(user_id,currency,operation,amount,balance_after,reason)
                VALUES($1,'gems','debit',$2,$3,$4)""", user_id, price, balance, f"Покупка скина {skin['name']}")
            return balance


async def get_skin_catalog(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetch("""SELECT s.skin_id,s.name,s.description,s.is_default,f.name AS fighter_name,
            EXISTS(SELECT 1 FROM player_skins ps WHERE ps.user_id=$1 AND ps.skin_id=s.skin_id) AS is_owned
            FROM skins s JOIN fighters f USING(fighter_id)
            WHERE s.is_default=FALSE AND EXISTS(SELECT 1 FROM player_fighters pf WHERE pf.user_id=$1 AND pf.fighter_id=s.fighter_id)
            ORDER BY f.name,s.skin_id""", user_id)

async def set_active_skin(pool, user_id, skin_id):
    async with pool.acquire() as c:
        async with c.transaction():
            row = await c.fetchrow("""SELECT s.fighter_id FROM skins s
                JOIN player_skins ps ON ps.skin_id=s.skin_id AND ps.user_id=$1
                WHERE s.skin_id=$2 FOR UPDATE""", user_id, skin_id)
            if row is None:
                raise ValueError("Этот скин не принадлежит тебе.")
            updated = await c.fetchval("""UPDATE player_fighters SET active_skin_id=$3
                WHERE user_id=$1 AND fighter_id=$2 RETURNING player_fighter_id""", user_id, row["fighter_id"], skin_id)
            if updated is None:
                raise ValueError("Соответствующий боец не найден.")
            return True


async def save_active_battle(pool, user_id, level, session_data):
    import json
    async with pool.acquire() as c:
        await c.execute("""INSERT INTO active_battle_sessions(user_id,campaign_level,session_data,updated_at)
            VALUES($1,$2,$3::jsonb,NOW())
            ON CONFLICT(user_id) DO UPDATE SET campaign_level=EXCLUDED.campaign_level,
            session_data=EXCLUDED.session_data,updated_at=NOW()""", user_id, level,
            json.dumps(session_data, ensure_ascii=False))


async def load_active_battle(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetchrow("SELECT campaign_level,session_data FROM active_battle_sessions WHERE user_id=$1", user_id)


async def delete_active_battle(pool, user_id):
    async with pool.acquire() as c:
        await c.execute("DELETE FROM active_battle_sessions WHERE user_id=$1", user_id)


async def reset_player_progress(pool, user_id: int):
    """Полностью сбрасывает игровой прогресс одного игрока, сохраняя его профиль."""
    async with pool.acquire() as c:
        async with c.transaction():
            exists = await c.fetchval(
                "SELECT user_id FROM players WHERE user_id=$1 FOR UPDATE",
                user_id,
            )
            if exists is None:
                raise PlayerNotFoundError("Профиль не найден. Сначала отправь /start.")

            # Сначала удаляем историю действий и юнитов, зависящую от бойцов игрока.
            await c.execute(
                """DELETE FROM battle_actions ba
                   USING battle_units bu
                   WHERE ba.battle_id=bu.battle_id
                     AND ba.battle_unit_id=bu.battle_unit_id
                     AND bu.user_id=$1""",
                user_id,
            )
            await c.execute("DELETE FROM battle_units WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM battle_participants WHERE user_id=$1", user_id)

            # Сохранённый бой, обучение, награды и ежедневный прогресс.
            await c.execute("DELETE FROM active_battle_sessions WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM tutorial_progress WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM campaign_progress WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_daily_stats WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM starr_drops WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_rewards WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM currency_transactions WHERE user_id=$1", user_id)

            # Коллекция и связанные с ней предметы.
            await c.execute("DELETE FROM player_equipment WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_inventory WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_skins WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_teams WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_fighters WHERE user_id=$1", user_id)

            # Начальные значения профиля.
            await c.execute(
                """UPDATE players
                   SET coins=100, gems=10, campaign_level=1, updated_at=NOW()
                   WHERE user_id=$1""",
                user_id,
            )
            await c.execute(
                """INSERT INTO currency_transactions(
                       user_id,currency,operation,amount,balance_after,reason
                   ) VALUES
                       ($1,'coins','credit',100,100,'Стартовый бонус после сброса'),
                       ($1,'gems','credit',10,10,'Стартовый бонус после сброса')""",
                user_id,
            )

            # Возвращаем только стартового бойца и первый шаг обучения.
            await _grant_fighter(c, user_id, "Шелли")
            await c.execute(
                """INSERT INTO tutorial_progress(user_id,current_step)
                   VALUES($1,'intro')""",
                user_id,
            )

            return True
