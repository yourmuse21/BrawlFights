import asyncio
import os
import subprocess
from pathlib import Path
from datetime import datetime

import asyncpg
from dotenv import load_dotenv

load_dotenv(Path(".env"))

EXPECTED_USER_ID = 5247931702

async def main():
    host = os.getenv("DB_HOST", "")
    db_name = os.getenv("DB_NAME", "")

    if host not in ("127.0.0.1", "localhost") or db_name != "brawlfights":
        print("ОСТАНОВКА: подключение не соответствует локальной базе.")
        return

    pg_dump = Path(r"C:\Program Files\PostgreSQL\19\bin\pg_dump.exe")
    if not pg_dump.exists():
        print("Не найден pg_dump:", pg_dump)
        return

    backup_dir = Path("backups")
    backup_dir.mkdir(exist_ok=True)
    backup_file = backup_dir / (
        "brawlfights_before_full_reset_"
        + datetime.now().strftime("%Y%m%d_%H%M%S")
        + ".dump"
    )

    env = os.environ.copy()
    env["PGPASSWORD"] = os.environ["DB_PASSWORD"]

    print("Создаю резервную копию...")
    subprocess.run([
        str(pg_dump),
        "-h", host,
        "-p", os.getenv("DB_PORT", "5432"),
        "-U", os.environ["DB_USER"],
        "-d", db_name,
        "-F", "c",
        "-f", str(backup_file)
    ], check=True, env=env)

    if not backup_file.exists() or backup_file.stat().st_size == 0:
        print("ОСТАНОВКА: резервная копия не создана.")
        return

    print("Резервная копия:", backup_file)

    conn = await asyncpg.connect(
        host=host,
        port=int(os.getenv("DB_PORT", "5432")),
        database=db_name,
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"]
    )

    try:
        players = await conn.fetch(
            "SELECT user_id, display_name FROM players"
        )

        if len(players) != 1 or players[0]["user_id"] != EXPECTED_USER_ID:
            print("ОСТАНОВКА: найден неожиданный состав аккаунтов.")
            print("Количество аккаунтов:", len(players))
            for player in players:
                print(dict(player))
            return

        user_id = EXPECTED_USER_ID

        print("\nБудет сброшен аккаунт:")
        print("Telegram ID:", user_id)
        print("Имя:", players[0]["display_name"])

        confirmation = input(
            "\nДля подтверждения полного сброса введи RESET: "
        ).strip()

        if confirmation != "RESET":
            print("Сброс отменён. Данные не изменены.")
            return

        async with conn.transaction():
            await conn.execute("""
                CREATE TEMP TABLE bf_reset_battle_ids
                ON COMMIT DROP AS
                SELECT battle_id
                FROM battles
                WHERE winner_player_id = $1

                UNION

                SELECT battle_id
                FROM battle_participants
                WHERE user_id = $1

                UNION

                SELECT battle_id
                FROM battle_units
                WHERE user_id = $1

                UNION

                SELECT bu.battle_id
                FROM battle_units bu
                JOIN player_fighters pf
                  ON pf.player_fighter_id = bu.player_fighter_id
                WHERE pf.user_id = $1
            """, user_id)

            print("\nУдаляю боевые данные...")

            await conn.execute("""
                DELETE FROM battle_units
                WHERE battle_id IN (
                    SELECT battle_id FROM bf_reset_battle_ids
                )
                OR user_id = $1
                OR player_fighter_id IN (
                    SELECT player_fighter_id
                    FROM player_fighters
                    WHERE user_id = $1
                )
            """, user_id)

            await conn.execute("""
                DELETE FROM battles
                WHERE battle_id IN (
                    SELECT battle_id FROM bf_reset_battle_ids
                )
            """)

            print("Удаляю слоты команды...")
            await conn.execute(
                "DELETE FROM team_slots WHERE user_id = $1",
                user_id
            )

            print("Удаляю экипировку...")
            await conn.execute(
                "DELETE FROM player_equipment WHERE user_id = $1",
                user_id
            )

            print("Удаляю профиль...")
            await conn.execute(
                "DELETE FROM players WHERE user_id = $1",
                user_id
            )

        remaining = await conn.fetchval(
            "SELECT COUNT(*) FROM players WHERE user_id = $1",
            user_id
        )

        if remaining == 0:
            print("\nПОЛНЫЙ СБРОС УСПЕШНО ВЫПОЛНЕН!")
            print("Профиль и связанные данные удалены.")
            print("Игровой каталог и настройки сохранены.")
        else:
            print("\nОШИБКА: профиль всё ещё существует.")

    finally:
        await conn.close()

asyncio.run(main())
