"""PvP trophy ladder and one-time Trophy Road rewards."""
from __future__ import annotations

from dataclasses import dataclass

MAX_TROPHIES = 500
LEAGUES = (
    {"name": "Бронза", "minimum": 0, "maximum": 99, "emoji_id": "5427309258649676444", "win": 13, "loss": 0},
    {"name": "Серебро", "minimum": 100, "maximum": 199, "emoji_id": "5427050272121727404", "win": 11, "loss": -2},
    {"name": "Золото", "minimum": 200, "maximum": 299, "emoji_id": "5427396278982064848", "win": 10, "loss": -4},
    {"name": "Алмаз", "minimum": 300, "maximum": 500, "emoji_id": "5427217921875159266", "win": 8, "loss": -6},
)

TROPHY_REWARDS = (
    (10, "coins", 25), (20, "gems", 10), (30, "coins", 50),
    (40, "starr_drops", 1), (50, "gems", 10), (60, "skin", "Звёздная Шелли"),
    (70, "coins", 50), (80, "starr_drops", 1), (90, "gems", 10),
    (100, "coins", 75), (115, "fighter", "Вайт"), (130, "starr_drops", 1),
    (150, "starr_drops", 1), (165, "gems", 15), (180, "coins", 100),
    (195, "coins", 100), (200, "skin", "Эль Рудо Примо"),
    (225, "coins", 150), (250, "gems", 15), (275, "fighter", "Скай"),
    (300, "starr_drops", 3), (325, "skin", "Поко Старр"),
    (350, "coins", 150), (375, "gems", 15), (400, "fighter", "Честер"),
    (425, "starr_drops", 1), (450, "gems", 30), (475, "coins", 500),
    (500, "starr_drops", 5),
)


def get_league(trophies: int) -> dict:
    value = max(0, min(MAX_TROPHIES, int(trophies)))
    return next(league for league in reversed(LEAGUES) if value >= league["minimum"])


def calculate_trophy_change(trophies: int, won: bool) -> tuple[int, int, str]:
    """Return (new total, signed delta, league used for the match result)."""
    current = max(0, min(MAX_TROPHIES, int(trophies)))
    league = get_league(current)
    requested = league["win"] if won else league["loss"]
    updated = max(0, min(MAX_TROPHIES, current + requested))
    return updated, updated - current, league["name"]


async def apply_pvp_result(pool, winner_id: int, loser_id: int) -> dict[int, dict]:
    """Apply a real human-vs-human result atomically, once per call."""
    ids = sorted((int(winner_id), int(loser_id)))
    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await conn.fetch(
                "SELECT user_id,trophies FROM players WHERE user_id=ANY($1::bigint[]) ORDER BY user_id FOR UPDATE",
                ids,
            )
            if len(rows) != 2:
                raise ValueError("Один из участников PvP не найден в базе.")
            by_id = {int(row["user_id"]): int(row["trophies"]) for row in rows}
            result = {}
            for uid, won in ((int(winner_id), True), (int(loser_id), False)):
                before = by_id[uid]
                after, delta, league_name = calculate_trophy_change(before, won)
                if won:
                    await conn.execute(
                        "UPDATE players SET trophies=$2,pvp_wins=pvp_wins+1,updated_at=NOW() WHERE user_id=$1",
                        uid, after,
                    )
                else:
                    await conn.execute(
                        "UPDATE players SET trophies=$2,pvp_losses=pvp_losses+1,updated_at=NOW() WHERE user_id=$1",
                        uid, after,
                    )
                result[uid] = {"before": before, "after": after, "delta": delta,
                               "league": league_name, "won": won}
            return result


async def get_trophy_state(pool, user_id: int) -> dict:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT trophies,pvp_wins,pvp_losses FROM players WHERE user_id=$1", int(user_id)
        )
        if row is None:
            raise ValueError("Профиль не найден.")
        claimed_rows = await conn.fetch(
            "SELECT milestone FROM player_trophy_claims WHERE user_id=$1 ORDER BY milestone",
            int(user_id),
        )
    return {"trophies": int(row["trophies"]), "wins": int(row["pvp_wins"]),
            "losses": int(row["pvp_losses"]), "claimed": {int(r["milestone"]) for r in claimed_rows}}


async def claim_trophy_reward(pool, user_id: int, milestone: int) -> dict:
    """Claim one reached milestone exactly once and grant its reward transactionally."""
    reward = next((item for item in TROPHY_REWARDS if item[0] == int(milestone)), None)
    if reward is None:
        raise ValueError("Такой награды в Trophy Road нет.")
    _, kind, value = reward
    uid = int(user_id)
    async with pool.acquire() as conn:
        async with conn.transaction():
            player = await conn.fetchrow(
                "SELECT trophies,coins,gems FROM players WHERE user_id=$1 FOR UPDATE", uid
            )
            if player is None:
                raise ValueError("Профиль не найден.")
            if int(player["trophies"]) < int(milestone):
                raise ValueError("Сначала набери нужное количество трофеев.")
            claimed = await conn.fetchval(
                """INSERT INTO player_trophy_claims(user_id,milestone)
                   VALUES($1,$2) ON CONFLICT DO NOTHING RETURNING milestone""", uid, int(milestone)
            )
            if claimed is None:
                raise ValueError("Эта награда уже получена.")
            if kind in ("coins", "gems"):
                balance = await conn.fetchval(
                    f"UPDATE players SET {kind}={kind}+$2,updated_at=NOW() WHERE user_id=$1 RETURNING {kind}",
                    uid, int(value),
                )
                await conn.execute(
                    """INSERT INTO currency_transactions(user_id,currency,operation,amount,balance_after,reason)
                       VALUES($1,$2,'credit',$3,$4,$5)""",
                    uid, kind, int(value), int(balance), f"Дорожка трофеев · {milestone}",
                )
            elif kind == "starr_drops":
                for _ in range(int(value)):
                    await conn.execute(
                        """INSERT INTO starr_drops(user_id,reward_type,reward_data)
                           VALUES($1,'trophy_road',jsonb_build_object('milestone',$2::integer))""",
                        uid, int(milestone),
                    )
            elif kind == "fighter":
                fighter_id = await conn.fetchval("SELECT fighter_id FROM fighters WHERE name=$1", value)
                if fighter_id is None:
                    raise ValueError(f"Боец «{value}» отсутствует в каталоге.")
                await conn.execute(
                    """INSERT INTO player_fighters(user_id,fighter_id)
                       VALUES($1,$2) ON CONFLICT(user_id,fighter_id) DO NOTHING""", uid, fighter_id,
                )
            elif kind == "skin":
                skin_id = await conn.fetchval("SELECT skin_id FROM skins WHERE name=$1", value)
                if skin_id is None:
                    raise ValueError(f"Скин «{value}» отсутствует в каталоге.")
                await conn.execute(
                    "INSERT INTO player_skins(user_id,skin_id) VALUES($1,$2) ON CONFLICT DO NOTHING",
                    uid, skin_id,
                )
            await conn.execute(
                """INSERT INTO player_rewards(user_id,reward_type,reward_data,source)
                   VALUES($1,'trophy_road',jsonb_build_object('milestone',$2::integer,'kind',$3::text,'value',$4::text),'trophy_road')""",
                uid, int(milestone), kind, str(value),
            )
    return {"milestone": int(milestone), "kind": kind, "value": value}
