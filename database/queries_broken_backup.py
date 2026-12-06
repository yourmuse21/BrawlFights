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
