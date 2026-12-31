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
                await c.execute("""INSERT INTO tutorial_progress(user_id,current_step) VALUES($1,'intro')
                    ON CONFLICT(user_id) DO NOTHING""",user_id)
            else:
                await c.execute("UPDATE players SET username=$2,display_name=$3,updated_at=NOW() WHERE user_id=$1",user_id,username,display_name)

            # Шелли — обязательный стартовый боец. Проверяем при каждом /start,
            # чтобы восстановить её у аккаунтов, созданных до этой выдачи.
            # _grant_fighter идемпотентна: повторный /start не создаёт дубликат.
            await _grant_fighter(c,user_id,"Шелли")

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

async def claim_new_year_gift(pool, user_id):
    """Однократная атомарная выдача новогоднего бойца Айси и его скина."""
    async with pool.acquire() as c:
        async with c.transaction():
            exists = await c.fetchval(
                "SELECT user_id FROM players WHERE user_id=$1 FOR UPDATE", user_id
            )
            if exists is None:
                raise PlayerNotFoundError("Игрок не найден.")
            claimed = await c.fetchval(
                """INSERT INTO player_gifts(user_id,gift_key)
                   VALUES($1,'new_year_2027')
                   ON CONFLICT(user_id,gift_key) DO NOTHING
                   RETURNING user_id""",
                user_id,
            )
            if claimed is None:
                return False
            fighter_id = await c.fetchval(
                "SELECT fighter_id FROM fighters WHERE name='Айси'"
            )
            if fighter_id is None:
                raise ValueError("Боец Айси отсутствует в каталоге.")
            await _grant_fighter(c, user_id, "Айси")
            skin_id = await c.fetchval(
                "SELECT skin_id FROM skins WHERE fighter_id=$1 AND name='Пингвиненок Айси' AND is_default=FALSE",
                fighter_id,
            )
            if skin_id is None:
                raise ValueError("Скин «Пингвиненок Айси» отсутствует в каталоге.")
            await c.execute(
                "INSERT INTO player_skins(user_id,skin_id) VALUES($1,$2) ON CONFLICT DO NOTHING",
                user_id, skin_id,
            )
            return True


async def get_owned_fighters(pool,user_id):
    async with pool.acquire() as c:
        return await c.fetch("""SELECT pf.player_fighter_id,pf.level,pf.experience,pf.active_skin_id,
            active_skin.name AS active_skin_name,
            f.fighter_id,f.name,f.description,f.rarity,f.base_health,f.base_attack
            FROM player_fighters pf
            JOIN fighters f USING(fighter_id)
            LEFT JOIN skins active_skin ON active_skin.skin_id=pf.active_skin_id
            WHERE pf.user_id=$1 ORDER BY pf.obtained_at,pf.player_fighter_id""",user_id)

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

async def complete_campaign_level(pool,user_id,level,coins=25):
    """Завершает уровень идемпотентно: первая победа выдаёт награду уровня,
    повторное прохождение — 25 монет. Уникальные награды не дублируются."""
    if not 1<=level<=25: raise ValueError("Уровень должен быть от 1 до 25.")
    from game.campaign import get_campaign_level
    cfg = get_campaign_level(level) or {}
    reward = cfg.get("reward") or {}
    async with pool.acquire() as c:
        async with c.transaction():
            # Строка прогресса уровня может ещё не существовать, поэтому SELECT ...
            # FOR UPDATE по campaign_progress не защищает две одновременные первые
            # победы. Блокируем строку игрока: все завершения его уровней идут
            # последовательно, и уникальная награда выдаётся только один раз.
            player_exists = await c.fetchval(
                "SELECT user_id FROM players WHERE user_id=$1 FOR UPDATE", user_id
            )
            if player_exists is None:
                raise PlayerNotFoundError("Игрок не найден.")
            previous = await c.fetchval(
                "SELECT is_completed FROM campaign_progress WHERE user_id=$1 AND level_number=$2 FOR UPDATE",
                user_id, level,
            )
            first_clear = not bool(previous)
            await c.execute("""INSERT INTO campaign_progress(user_id,level_number,is_completed,stars,completed_at)
                VALUES($1,$2,TRUE,1,NOW()) ON CONFLICT(user_id,level_number) DO UPDATE SET
                is_completed=TRUE,stars=GREATEST(campaign_progress.stars,1),completed_at=COALESCE(campaign_progress.completed_at,NOW())""",user_id,level)
            await c.execute("UPDATE players SET campaign_level=GREATEST(campaign_level,$2+1),updated_at=NOW() WHERE user_id=$1",user_id,level)
            coin_reward = int(reward.get("coins", 0)) if first_clear else 25
            if not first_clear and coin_reward == 0:
                coin_reward = 25
            balance = await c.fetchval(
                "UPDATE players SET coins=coins+$2,updated_at=NOW() WHERE user_id=$1 RETURNING coins",
                user_id, coin_reward,
            )
            if coin_reward:
                await c.execute("""INSERT INTO currency_transactions(user_id,currency,operation,amount,balance_after,reason)
                    VALUES($1,'coins','credit',$2,$3,$4)""",user_id,coin_reward,balance,
                    f"Первая победа на уровне {level}" if first_clear else f"Повторное прохождение уровня {level}")
                await c.execute("""INSERT INTO player_rewards(user_id,reward_type,reward_data,source)
                    VALUES($1,'campaign_coins',jsonb_build_object('amount',$2::integer,'level',$3::integer),'campaign')""",user_id,coin_reward,level)
            fighter_granted = False
            if first_clear and reward.get("fighter"):
                fighter_granted = await _grant_fighter(c, user_id, reward["fighter"])
                if fighter_granted:
                    await c.execute("INSERT INTO player_rewards(user_id,reward_type,reward_data,source) VALUES($1,'campaign_fighter',jsonb_build_object('name',$2::text,'level',$3::integer),'campaign')",
                        user_id,reward["fighter"],level)
            if first_clear and reward.get("item"):
                # Кампанийные предметы являются полноценной экипировкой с
                # фиксированными эффектами, а не коллекционными предметами.
                equipment = await c.fetchrow(
                    "SELECT equipment_id,equipment_type FROM equipment_templates WHERE name=$1 AND rarity='common' AND catalog_key LIKE 'campaign_%'",
                    reward["item"],
                )
                if equipment is None:
                    raise ValueError(f"Кампанийная экипировка «{reward['item']}» отсутствует в каталоге.")
                await c.execute(
                    "INSERT INTO player_equipment(user_id,equipment_id,equipment_type) VALUES($1,$2,$3)",
                    user_id, equipment["equipment_id"], equipment["equipment_type"],
                )
                await c.execute("INSERT INTO player_rewards(user_id,reward_type,reward_data,source) VALUES($1,'campaign_equipment',jsonb_build_object('name',$2::text,'level',$3::integer),'campaign')",
                    user_id,reward["item"],level)
            if first_clear and reward.get("starr_drops"):
                for _ in range(int(reward["starr_drops"])):
                    await c.execute("INSERT INTO starr_drops(user_id,reward_type,reward_data) VALUES($1,'campaign',jsonb_build_object('level',$2::integer))",user_id,level)
            return {
                "balance": balance,
                "coins_awarded": coin_reward,
                "first_clear": first_clear,
                "fighter": reward.get("fighter") if fighter_granted else None,
                "item": reward.get("item") if first_clear else None,
                "item_type": reward.get("item_type") if first_clear else None,
                "starr_drops": int(reward.get("starr_drops", 0)) if first_clear else 0,
            }

async def get_campaign_progress(pool,user_id):
    async with pool.acquire() as c:
        return await c.fetch("SELECT level_number,is_completed,stars FROM campaign_progress WHERE user_id=$1 ORDER BY level_number",user_id)

SHOP_EXCLUDED_FIGHTERS = ("Айси", "Вайт", "Скай", "Честер")
TROPHY_ONLY_SKINS = ("Звёздная Шелли", "Эль Рудо Примо", "Поко Старр")
SHOP_ONLY_80_GEM_SKINS = (
    "Праздничный Фрэнк", "Сантамайк", "Снеговик Тик",
    "Хладнокровная Наджия", "Бревновогодний Спайк",
)
DROP_EXCLUDED_SKINS = TROPHY_ONLY_SKINS + SHOP_ONLY_80_GEM_SKINS + ("Пингвиненок Айси",)


def skin_shop_price(skin_name: str) -> int:
    return 80 if skin_name in SHOP_ONLY_80_GEM_SKINS else 50


async def purchase_fighter(pool,user_id,fighter_name,price=100):
    async with pool.acquire() as c:
        async with c.transaction():
            fighter_id=await c.fetchval(
                "SELECT fighter_id FROM fighters WHERE name=$1 AND is_available=TRUE "
                "AND name <> ALL($2::text[])",
                fighter_name, list(SHOP_EXCLUDED_FIGHTERS),
            )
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


async def get_shop_fighters(pool, user_id):
    """Бойцы, доступные для покупки; стартовые и Trophy Road бойцы исключены."""
    async with pool.acquire() as c:
        return await c.fetch("""SELECT f.fighter_id, f.name, f.rarity, f.description
            FROM fighters f
            WHERE f.is_available=TRUE
              AND f.name <> ALL($2::text[])
              AND NOT EXISTS(SELECT 1 FROM player_fighters pf
                             WHERE pf.user_id=$1 AND pf.fighter_id=f.fighter_id)
            ORDER BY f.name""", user_id, ["Шелли", "Поко", *SHOP_EXCLUDED_FIGHTERS])


async def exchange_currency(pool, user_id, from_currency, amount):
    """Обмен валюты по курсу 1 гем = 10 монет в одной транзакции."""
    if from_currency not in ("coins", "gems"):
        raise ValueError("Неизвестная валюта для обмена.")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise ValueError("Укажи положительное целое количество валюты.")
    if from_currency == "coins" and amount % 10:
        raise ValueError("Монеты можно обменивать только кратно 10.")
    to_currency = "gems" if from_currency == "coins" else "coins"
    received = amount // 10 if from_currency == "coins" else amount * 10
    async with pool.acquire() as c:
        async with c.transaction():
            balance = await c.fetchval(
                f"UPDATE players SET {from_currency}={from_currency}-$2, updated_at=NOW() "
                f"WHERE user_id=$1 AND {from_currency}>=$2 RETURNING {from_currency}",
                user_id, amount,
            )
            if balance is None:
                exists = await c.fetchval("SELECT EXISTS(SELECT 1 FROM players WHERE user_id=$1)", user_id)
                if not exists:
                    raise PlayerNotFoundError("Игрок не найден.")
                raise InsufficientFundsError("Недостаточно средств для обмена.")
            new_balance = await c.fetchval(
                f"UPDATE players SET {to_currency}={to_currency}+$2, updated_at=NOW() "
                "WHERE user_id=$1 RETURNING " + to_currency,
                user_id, received,
            )
            await c.execute("""INSERT INTO currency_transactions
                (user_id,currency,operation,amount,balance_after,reason)
                VALUES($1,$2,'debit',$3,$4,$5)""",
                user_id, from_currency, amount, balance, "Обмен валюты")
            await c.execute("""INSERT INTO currency_transactions
                (user_id,currency,operation,amount,balance_after,reason)
                VALUES($1,$2,'credit',$3,$4,$5)""",
                user_id, to_currency, received, new_balance, "Обмен валюты")
            return {"spent_currency": from_currency, "spent": amount,
                    "received_currency": to_currency, "received": received,
                    "coins": new_balance if to_currency == "coins" else balance,
                    "gems": new_balance if to_currency == "gems" else balance}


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
            source_slot = await c.fetchval(
                "SELECT slot FROM team_slots WHERE team_id=$1 AND player_fighter_id=$2",
                team_id, player_fighter_id,
            )
            if source_slot is not None and int(source_slot) != slot:
                # Если боец уже стоит в другом слоте, меняем бойцов местами.
                # Удаляем обе строки внутри транзакции, чтобы не нарушить UNIQUE.
                target_fighter_id = await c.fetchval(
                    "SELECT player_fighter_id FROM team_slots WHERE team_id=$1 AND slot=$2 FOR UPDATE",
                    team_id, slot,
                )
                await c.execute(
                    "DELETE FROM team_slots WHERE team_id=$1 AND slot IN ($2,$3)",
                    team_id, int(source_slot), slot,
                )
                if target_fighter_id is not None:
                    await c.execute(
                        "INSERT INTO team_slots(team_id,user_id,slot,player_fighter_id) VALUES($1,$2,$3,$4)",
                        team_id, user_id, int(source_slot), target_fighter_id,
                    )
                await c.execute(
                    "INSERT INTO team_slots(team_id,user_id,slot,player_fighter_id) VALUES($1,$2,$3,$4)",
                    team_id, user_id, slot, player_fighter_id,
                )
            else:
                await c.execute(
                    "INSERT INTO team_slots(team_id,user_id,slot,player_fighter_id) VALUES($1,$2,$3,$4) "
                    "ON CONFLICT(team_id,slot) DO UPDATE SET player_fighter_id=EXCLUDED.player_fighter_id",
                    team_id, user_id, slot, player_fighter_id,
                )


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
        return await c.fetch("""SELECT pe.player_equipment_id,pe.fighter_id,pe.is_equipped,et.name,et.equipment_type,et.rarity,et.base_stats,
                   COALESCE(pe.effect_override,et.effect) AS effect,
                   nxt.base_stats AS next_base_stats,
                   nxt.rarity AS next_rarity,
                   (nxt.equipment_id IS NOT NULL) AS has_next
            FROM player_equipment pe JOIN equipment_templates et USING(equipment_id)
            LEFT JOIN equipment_templates nxt ON nxt.catalog_key=et.catalog_key
              AND nxt.rarity=CASE et.rarity WHEN 'common' THEN 'rare' WHEN 'rare' THEN 'epic' ELSE '' END
            WHERE pe.user_id=$1 ORDER BY pe.obtained_at DESC""",user_id)

async def equip_item(pool,user_id,item_id,player_fighter_id):
    async with pool.acquire() as c:
        async with c.transaction():
            item=await c.fetchrow("SELECT equipment_type FROM player_equipment WHERE player_equipment_id=$1 AND user_id=$2 FOR UPDATE",item_id,user_id)
            if item is None: raise ValueError("Предмет не найден.")
            owned=await c.fetchval("SELECT EXISTS(SELECT 1 FROM player_fighters WHERE player_fighter_id=$1 AND user_id=$2)",player_fighter_id,user_id)
            if not owned: raise ValueError("Боец не принадлежит тебе.")
            # Освобождаем слот и снимаем старую привязку: снятый предмет больше не должен
            # отображаться как назначенный прежнему бойцу в списке переноса.
            await c.execute("UPDATE player_equipment SET is_equipped=FALSE,fighter_id=NULL WHERE user_id=$1 AND fighter_id=$2 AND equipment_type=$3 AND is_equipped=TRUE",user_id,player_fighter_id,item["equipment_type"])
            # Если предмет был надет на другого бойца, его fighter_id переназначается сюда.
            await c.execute("UPDATE player_equipment SET fighter_id=$2,is_equipped=TRUE WHERE player_equipment_id=$1 AND user_id=$3",item_id,player_fighter_id,user_id)

async def upgrade_equipment(pool,user_id,item_id):
    costs={"common":("rare",250),"rare":("epic",400)}
    async with pool.acquire() as c:
        async with c.transaction():
            row=await c.fetchrow("""SELECT pe.equipment_id,et.name,et.rarity,et.equipment_type,et.catalog_key,pe.fighter_id
                FROM player_equipment pe JOIN equipment_templates et USING(equipment_id)
                WHERE pe.player_equipment_id=$1 AND pe.user_id=$2 FOR UPDATE""",item_id,user_id)
            if row is None: raise ValueError("Предмет не найден.")
            if row["rarity"] not in costs: raise ValueError("Предмет уже эпический.")
            new_rarity,cost=costs[row["rarity"]]
            # Названия шаблонов меняются между редкостями (например,
            # «Простой клинок» -> «Укреплённый клинок»), поэтому связь
            # уровня улучшения определяется типом слота и следующей редкостью.
            # Ранее шаблоны выбирались по WHERE equipment_type=$1 AND rarity=$2;
            # теперь используем catalog_key, чтобы не подменять предмет другим; исходные параметры были row["equipment_type"], new_rarity.
            new_id=await c.fetchval(
                "SELECT equipment_id FROM equipment_templates WHERE catalog_key=$1 AND rarity=$2 ORDER BY equipment_id LIMIT 1",
                row["catalog_key"], new_rarity,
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
        "SELECT equipment_id,name,rarity,equipment_type FROM equipment_templates WHERE rarity='common' AND is_available=TRUE AND catalog_key IS NOT NULL ORDER BY RANDOM() LIMIT 1"
    )
    if row is None:
        return None
    import random, json
    effect_override = None
    if row["equipment_type"] == "weapon" and random.random() < 0.15:
        pool = [
            {"id":"chain_attack","name":"Цепная атака","chance":15},
            {"id":"stun_chance","name":"Оглушающий удар","chance":5},
            {"id":"critical_hit","name":"Критический удар","chance":10},
            {"id":"lifesteal","name":"Самолечение","chance":100},
            {"id":"lucky_drop","name":"Везучий удар","chance":1},
            {"id":"supercharged","name":"Суперзаряженный","chance":100},
            {"id":"cleanse","name":"Очищение","chance":13},
        ]
        effect_override = random.choice(pool)
    player_equipment_id = await c.fetchval(
        "INSERT INTO player_equipment(user_id,equipment_id,equipment_type,effect_override) VALUES($1,$2,$3,$4::jsonb) RETURNING player_equipment_id",
        user_id, row["equipment_id"], row["equipment_type"],
        json.dumps(effect_override, ensure_ascii=False) if effect_override else None,
    )
    return {"player_equipment_id": player_equipment_id, "name": row["name"], "rarity": row["rarity"], "effect": effect_override}


async def grant_random_equipment(pool,user_id):
    async with pool.acquire() as c:
        async with c.transaction():
            reward = await _grant_random_equipment(c, user_id)
            if reward is None:
                raise ValueError("Каталог обычной экипировки пуст.")
            return reward["player_equipment_id"]


# ---------- Starr Drop ----------
# Базовые вероятности из утверждённой таблицы пользователя. Сумма = 100%.
STARR_DROP_TABLE = (
    ("coins", 18, {"min": 15, "max": 25}),
    ("coins", 10, {"min": 26, "max": 40}),
    ("coins", 4, {"min": 60, "max": 90}),
    ("coins", 1, {"min": 100, "max": 150}),
    ("gems", 10, {"min": 1, "max": 2}),
    ("gems", 5, {"min": 3, "max": 4}),
    ("gems", 2, {"min": 5, "max": 8}),
    ("equipment", 12, {"equipment_type": "weapon", "rarity": "common"}),
    ("equipment", 12, {"equipment_type": "defense", "rarity": "common"}),
    ("equipment", 4, {"equipment_type": "weapon", "rarity": "rare"}),
    ("equipment", 4, {"equipment_type": "defense", "rarity": "rare"}),
    ("equipment", 1.5, {"equipment_type": "weapon", "rarity": "epic"}),
    ("equipment", 1.5, {"equipment_type": "defense", "rarity": "epic"}),
    ("fighter", 9, {}),
    ("skin", 6, {}),
)

WEAPON_DROP_EFFECTS = (
    {"id": "chain_attack", "name": "Цепная атака", "chance": 15},
    {"id": "stun_chance", "name": "Оглушающий удар", "chance": 5},
    {"id": "critical_hit", "name": "Критический удар", "chance": 10},
    {"id": "lifesteal", "name": "Самолечение", "chance": 100},
    {"id": "lucky_drop", "name": "Везучий удар", "chance": 1},
    {"id": "supercharged", "name": "Суперзаряженный", "chance": 100},
    {"id": "cleanse", "name": "Очищение", "chance": 13},
)
DEFENSE_DROP_EFFECTS = (
    {"id": "dodge", "name": "Скольжение", "chance": 5},
    {"id": "counterattack", "name": "Контратака", "chance": 15},
    {"id": "amplifier", "name": "Усилитель", "chance": 100},
    {"id": "energy_saver", "name": "Энергосберегающий", "chance": 9},
    {"id": "armored", "name": "Бронированный", "chance": 100},
)


def _weighted_choice(rows, rng):
    total = sum(float(row[1]) for row in rows)
    point = rng.random() * total
    for row in rows:
        point -= float(row[1])
        if point < 0:
            return row
    return rows[-1]


async def _open_starr_drop(c, user_id, drop_id):
    """Атомарно открывает Starr Drop по утверждённым шансам и правилам уникальности."""
    import json
    import random

    player = await c.fetchrow("SELECT user_id FROM players WHERE user_id=$1 FOR UPDATE", user_id)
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

    # Проверяем доступность каждой ветки. Если коллекция бойцов/скинов исчерпана,
    # её вес автоматически перераспределяется между оставшимися исходами.
    all_equipment_owned = not await c.fetchval(
        """SELECT EXISTS(SELECT 1 FROM equipment_templates et
           WHERE et.is_available=TRUE AND et.catalog_key IS NOT NULL
             AND NOT EXISTS(SELECT 1 FROM player_equipment pe
                            WHERE pe.user_id=$1 AND pe.equipment_id=et.equipment_id))""",
        user_id,
    )
    available = []
    for entry in STARR_DROP_TABLE:
        kind, weight, meta = entry
        if kind == "fighter":
            exists = await c.fetchval(
                """SELECT EXISTS(SELECT 1 FROM fighters f WHERE f.is_available=TRUE
                   AND f.name <> ALL($2::text[])
                   AND NOT EXISTS(SELECT 1 FROM player_fighters pf WHERE pf.user_id=$1 AND pf.fighter_id=f.fighter_id))""",
                user_id, ["Айси", "Вайт", "Скай", "Честер"],
            )
            if not exists:
                continue
        elif kind == "skin":
            exists = await c.fetchval(
                """SELECT EXISTS(SELECT 1 FROM skins s
                   JOIN player_fighters pf ON pf.fighter_id=s.fighter_id AND pf.user_id=$1
                   WHERE s.is_default=FALSE
                     AND s.name <> ALL($2::text[])
                   AND NOT EXISTS(SELECT 1 FROM player_skins ps WHERE ps.user_id=$1 AND ps.skin_id=s.skin_id))""",
                user_id, list(DROP_EXCLUDED_SKINS),
            )
            if not exists:
                continue
        elif kind == "equipment":
            exists = await c.fetchval(
                """SELECT EXISTS(SELECT 1 FROM equipment_templates et
                   WHERE et.is_available=TRUE AND et.catalog_key IS NOT NULL
                     AND et.equipment_type=$1 AND et.rarity=$2
                     AND NOT EXISTS(SELECT 1 FROM player_equipment pe
                                    WHERE pe.user_id=$3 AND pe.equipment_id=et.equipment_id))""",
                meta["equipment_type"], meta["rarity"], user_id,
            )
            if not exists and not all_equipment_owned:
                continue
        available.append(entry)

    # Если вся коллекция экипировки собрана, её вероятности не исчезают:
    # выпавшая категория экипировки превращается в гемовую компенсацию.

    if not available:
        # Защита от пустого каталога всех наград: выдаём небольшую компенсацию.
        reward = await _credit_starr_currency(c, user_id, "gems", 2, "Компенсация Starr Drop")
    else:
        kind, _, meta = _weighted_choice(available, random)
        if kind in ("coins", "gems"):
            amount = random.randint(meta["min"], meta["max"])
            reward = await _credit_starr_currency(c, user_id, kind, amount, "Открытие Starr Drop")
        elif kind == "fighter":
            fighter = await c.fetchrow(
                """SELECT fighter_id,name FROM fighters f WHERE is_available=TRUE
                   AND f.name <> ALL($2::text[])
                   AND NOT EXISTS(SELECT 1 FROM player_fighters pf WHERE pf.user_id=$1 AND pf.fighter_id=f.fighter_id)
                   ORDER BY RANDOM() LIMIT 1""", user_id, ["Айси", "Вайт", "Скай", "Честер"],
            )
            if fighter is None or not await _grant_fighter(c, user_id, fighter["name"]):
                raise RuntimeError("Не удалось выдать уникального бойца из Starr Drop.")
            reward = {"type": "fighter", "name": fighter["name"]}
        elif kind == "skin":
            skin = await c.fetchrow(
                """SELECT s.skin_id,s.name,f.name AS fighter_name
                   FROM skins s JOIN fighters f USING(fighter_id)
                   JOIN player_fighters pf ON pf.fighter_id=s.fighter_id AND pf.user_id=$1
                   WHERE s.is_default=FALSE
                     AND s.name <> ALL($2::text[])
                     AND NOT EXISTS(SELECT 1 FROM player_skins ps WHERE ps.user_id=$1 AND ps.skin_id=s.skin_id)
                   ORDER BY RANDOM() LIMIT 1""", user_id, list(DROP_EXCLUDED_SKINS),
            )
            if skin is None:
                raise RuntimeError("Не удалось подобрать уникальный скин для принадлежащего бойца.")
            await c.execute("INSERT INTO player_skins(user_id,skin_id) VALUES($1,$2)", user_id, skin["skin_id"])
            reward = {"type": "skin", "name": skin["name"], "fighter_name": skin["fighter_name"]}
        else:  # equipment
            if all_equipment_owned:
                compensation = {"common": 2, "rare": 4, "epic": 6}[meta["rarity"]]
                reward = await _credit_starr_currency(c, user_id, "gems", compensation,
                                                       "Компенсация за собранную экипировку")
                reward["compensation_for"] = meta["rarity"]
                item = None
            else:
                item = await c.fetchrow(
                """SELECT et.equipment_id,et.name,et.rarity,et.equipment_type
                   FROM equipment_templates et
                   WHERE et.is_available=TRUE AND et.catalog_key IS NOT NULL
                     AND et.equipment_type=$1 AND et.rarity=$2
                     AND NOT EXISTS(SELECT 1 FROM player_equipment pe
                                    WHERE pe.user_id=$3 AND pe.equipment_id=et.equipment_id)
                   ORDER BY RANDOM() LIMIT 1""",
                    meta["equipment_type"], meta["rarity"], user_id,
                )
            if all_equipment_owned:
                item = None
            elif item is None:
                raise RuntimeError("В выбранной категории закончилась уникальная экипировка.")
            if item is None:
                pass
            else:
                effect = None
                if random.random() < 0.15:
                    pool = WEAPON_DROP_EFFECTS if item["equipment_type"] == "weapon" else DEFENSE_DROP_EFFECTS
                    effect = dict(random.choice(pool))
                pe_id = await c.fetchval(
                    """INSERT INTO player_equipment(user_id,equipment_id,equipment_type,effect_override)
                       VALUES($1,$2,$3,$4::jsonb) RETURNING player_equipment_id""",
                    user_id, item["equipment_id"], item["equipment_type"],
                    json.dumps(effect, ensure_ascii=False) if effect else None,
                )
                reward = {"type": "equipment", "name": item["name"], "rarity": item["rarity"],
                          "equipment_type": item["equipment_type"], "player_equipment_id": pe_id, "effect": effect}

    final_data = {**source_data, **reward, "source": source}
    await c.execute(
        "UPDATE starr_drops SET reward_type=$2,reward_data=$3::jsonb,opened_at=NOW() WHERE drop_id=$1",
        drop_id, reward["type"], json.dumps(final_data, ensure_ascii=False),
    )
    await c.execute(
        "INSERT INTO player_rewards(user_id,reward_type,reward_data,source) VALUES($1,$2,$3::jsonb,'starr_drop')",
        user_id, reward["type"], json.dumps(final_data, ensure_ascii=False),
    )
    return {**reward, "drop_id": drop_id, "source": source, "level": source_data.get("level")}


async def _credit_starr_currency(c, user_id, currency, amount, reason):
    balance = await c.fetchval(
        f"UPDATE players SET {currency}={currency}+$2,updated_at=NOW() WHERE user_id=$1 RETURNING {currency}",
        user_id, amount,
    )
    if balance is None:
        raise PlayerNotFoundError("Игрок не найден.")
    await c.execute(
        """INSERT INTO currency_transactions(user_id,currency,operation,amount,balance_after,reason)
           VALUES($1,$2,'credit',$3,$4,$5)""",
        user_id, currency, amount, balance, reason,
    )
    return {"type": currency, "amount": amount, "balance": balance}


async def grant_lucky_starr_drop(pool, user_id, level):
    async with pool.acquire() as c:
        return await c.fetchval(
            "INSERT INTO starr_drops(user_id,reward_type,reward_data) VALUES($1,'lucky',jsonb_build_object('level',$2::integer)) RETURNING drop_id",
            user_id, level,
        )


async def purchase_starr_drop(pool, user_id, price=10):
    """Покупает один Starr Drop за гемы и ставит его в очередь наград атомарно."""
    if isinstance(price, bool) or not isinstance(price, int) or price != 10:
        raise ValueError("Цена Starr Drop составляет 10 гемов.")
    async with pool.acquire() as c:
        async with c.transaction():
            balance = await c.fetchval(
                "UPDATE players SET gems=gems-$2,updated_at=NOW() "
                "WHERE user_id=$1 AND gems >= $2 RETURNING gems",
                user_id, price,
            )
            if balance is None:
                exists = await c.fetchval("SELECT EXISTS(SELECT 1 FROM players WHERE user_id=$1)", user_id)
                if not exists:
                    raise PlayerNotFoundError("Игрок не найден.")
                raise InsufficientFundsError("Недостаточно гемов. Для покупки Starr Drop нужно 10 💎.")
            await c.execute(
                """INSERT INTO currency_transactions
                   (user_id,currency,operation,amount,balance_after,reason)
                   VALUES($1,'gems','debit',$2,$3,'Покупка Starr Drop')""",
                user_id, price, balance,
            )
            drop_id = await c.fetchval(
                """INSERT INTO starr_drops(user_id,reward_type,reward_data)
                   VALUES($1,'shop','{}'::jsonb) RETURNING drop_id""",
                user_id,
            )
            return {"drop_id": drop_id, "gems": balance}


async def get_pending_campaign_starr_drops(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetch(
            """SELECT drop_id,reward_type,reward_data,created_at FROM starr_drops
               WHERE user_id=$1 AND reward_type IN ('campaign','lucky','shop','trophy_road') AND opened_at IS NULL
               ORDER BY created_at,drop_id""",
            user_id,
        )


async def open_campaign_starr_drop(pool, user_id, drop_id):
    async with pool.acquire() as c:
        async with c.transaction():
            return await _open_starr_drop(c, user_id, drop_id)


# ---------- Ежедневные награды ----------
async def record_campaign_win(pool, user_id):
    """Учитывает победу и выдаёт отдельный Starr Drop за каждую из первых трёх побед дня."""
    async with pool.acquire() as c:
        async with c.transaction():
            await c.execute(
                """INSERT INTO player_daily_stats(user_id, stat_date, wins, daily_drop_claimed)
                   VALUES($1, CURRENT_DATE, 1, FALSE)
                   ON CONFLICT(user_id) DO UPDATE SET
                       wins = CASE
                           WHEN player_daily_stats.stat_date = CURRENT_DATE THEN player_daily_stats.wins + 1
                           ELSE 1
                       END,
                       daily_drop_claimed = FALSE,
                       stat_date = CURRENT_DATE""",
                user_id,
            )
            row = await c.fetchrow(
                "SELECT wins FROM player_daily_stats WHERE user_id=$1 FOR UPDATE",
                user_id,
            )
            drop_earned = row["wins"] <= 3
            if drop_earned:
                await c.execute(
                    """INSERT INTO starr_drops(user_id, reward_type, reward_data)
                       VALUES($1, 'daily', jsonb_build_object('win', $2::integer))""",
                    user_id, row["wins"],
                )
            return {"wins": row["wins"], "drop_earned": drop_earned}


async def get_pending_daily_starr_drops(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetch(
            """SELECT drop_id, reward_data, created_at FROM starr_drops
               WHERE user_id=$1 AND reward_type='daily' AND opened_at IS NULL
               ORDER BY created_at, drop_id""",
            user_id,
        )

# ---------- Данные для боёв и экранов прогрессии ----------
async def get_team_battle_stats(pool, user_id):
    """Возвращает активную команду с учётом надетой экипировки."""
    async with pool.acquire() as c:
        async with c.transaction():
            team_id = await _get_or_create_team(c, user_id)
            return await c.fetch("""
            SELECT pf.player_fighter_id, pf.level, f.name,
                   COALESCE(active_skin.name, 'default') AS active_skin_name,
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
                   ),0) AS weapon_damage_bonus,
                   COALESCE(jsonb_agg(COALESCE(pe.effect_override,et.effect)) FILTER (WHERE pe.player_equipment_id IS NOT NULL AND COALESCE(pe.effect_override,et.effect) IS NOT NULL),'[]'::jsonb) AS equipment_effects
            FROM team_slots ts
            JOIN player_fighters pf ON pf.player_fighter_id=ts.player_fighter_id
            JOIN fighters f ON f.fighter_id=pf.fighter_id
            LEFT JOIN skins active_skin ON active_skin.skin_id=pf.active_skin_id
            LEFT JOIN player_equipment pe ON pe.user_id=ts.user_id
                AND pe.fighter_id=pf.player_fighter_id AND pe.is_equipped=TRUE
            LEFT JOIN equipment_templates et ON et.equipment_id=pe.equipment_id
            WHERE ts.team_id=$1
            GROUP BY ts.slot,pf.player_fighter_id,pf.level,f.name,f.base_health,f.base_attack,active_skin.name
            ORDER BY ts.slot
        """, team_id)

async def get_daily_stats(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetchrow("""SELECT wins FROM player_daily_stats
            WHERE user_id=$1 AND stat_date=CURRENT_DATE""", user_id)

async def get_equipment_for_player(pool, user_id):
    return await get_equipment(pool, user_id)

async def get_owned_skins(pool, user_id):
    async with pool.acquire() as c:
        return await c.fetch("""SELECT ps.skin_id,s.name,f.name AS fighter_name
            FROM player_skins ps JOIN skins s USING(skin_id)
            JOIN fighters f USING(fighter_id) WHERE ps.user_id=$1 ORDER BY f.name,s.name""", user_id)

async def purchase_skin(pool, user_id, skin_id, price=None):
    async with pool.acquire() as c:
        async with c.transaction():
            skin = await c.fetchrow(
                "SELECT skin_id,name FROM skins WHERE skin_id=$1 AND is_default=FALSE "
                "AND name <> ALL($2::text[])",
                skin_id, list(TROPHY_ONLY_SKINS + ("Пингвиненок Айси",)),
            )
            if skin is None:
                raise ValueError("Скин недоступен для покупки.")
            # Цена определяется каталогом на сервере: обычные 50, пять
            # эксклюзивных зимних скинов — 80 гемов.
            price = skin_shop_price(skin["name"])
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
            WHERE s.is_default=FALSE
              AND s.name <> ALL($2::text[])
              AND f.name <> 'Айси'
              AND EXISTS(SELECT 1 FROM player_fighters pf WHERE pf.user_id=$1 AND pf.fighter_id=s.fighter_id)
            ORDER BY f.name,s.skin_id""", user_id, list(TROPHY_ONLY_SKINS + ("Пингвиненок Айси",)))


async def get_fighter_skin_options(pool, user_id, fighter_id):
    """Возвращает все скины конкретного принадлежащего игроку бойца."""
    async with pool.acquire() as c:
        return await c.fetch("""SELECT s.skin_id, s.name, s.description, s.is_default,
            EXISTS(SELECT 1 FROM player_skins ps
                   WHERE ps.user_id=$1 AND ps.skin_id=s.skin_id) AS is_owned,
            (pf.active_skin_id=s.skin_id) AS is_active
            FROM player_fighters pf
            JOIN skins s ON s.fighter_id=pf.fighter_id
            WHERE pf.user_id=$1 AND pf.fighter_id=$2
              AND (s.is_default=TRUE OR s.name <> ALL($3::text[]))
            ORDER BY s.is_default DESC, s.skin_id""", user_id, fighter_id,
            list(TROPHY_ONLY_SKINS + ("Пингвиненок Айси",)))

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


async def reset_player_progress(pool, user_id):
    """Полностью сбрасывает игровой прогресс, сохраняя Telegram-аккаунт игрока.

    История боёв, в которых участвовал игрок, удаляется вместе с зависимыми
    записями, чтобы внешние ключи не мешали удалению его бойцов.
    """
    async with pool.acquire() as c:
        async with c.transaction():
            exists = await c.fetchval(
                "SELECT EXISTS(SELECT 1 FROM players WHERE user_id=$1)", user_id
            )
            if not exists:
                raise PlayerNotFoundError("Игрок не найден.")

            # Удаляем целые матчи, связанные с игроком: battle_units могут
            # ссылаться на его player_fighters даже после завершения матча.
            await c.execute(
                """DELETE FROM battles
                   WHERE winner_player_id=$1
                      OR battle_id IN (
                          SELECT battle_id FROM battle_participants WHERE user_id=$1
                      )""",
                user_id,
            )

            await c.execute("DELETE FROM active_battle_sessions WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_teams WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_equipment WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_fighters WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_skins WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_inventory WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM campaign_progress WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM tutorial_progress WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM currency_transactions WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM starr_drops WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_daily_stats WHERE user_id=$1", user_id)
            await c.execute("DELETE FROM player_trophy_claims WHERE user_id=$1", user_id)

            await c.execute(
                """UPDATE players
                   SET coins=100, gems=10, campaign_level=1, trophies=0, pvp_wins=0, pvp_losses=0, updated_at=NOW()
                   WHERE user_id=$1""",
                user_id,
            )
            for currency, amount in (("coins", 100), ("gems", 10)):
                await c.execute(
                    """INSERT INTO currency_transactions
                       (user_id,currency,operation,amount,balance_after,reason)
                       VALUES($1,$2,'credit',$3,$3,'Стартовый бонус после сброса')""",
                    user_id, currency, amount,
                )
            await _grant_fighter(c, user_id, "Шелли")
            await c.execute(
                """INSERT INTO tutorial_progress(user_id,current_step)
                   VALUES($1,'intro') ON CONFLICT(user_id) DO NOTHING""",
                user_id,
            )
