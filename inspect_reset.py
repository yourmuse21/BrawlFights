import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv
import asyncpg

load_dotenv(Path(".env"))

async def main():
    conn = await asyncpg.connect(
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"]
    )
    try:
        rows = await conn.fetch("""
            SELECT
                conrelid::regclass::text AS source_table,
                conname AS constraint_name,
                pg_get_constraintdef(oid) AS definition
            FROM pg_constraint
            WHERE contype = 'f'
              AND confrelid = 'player_fighters'::regclass
            ORDER BY source_table, constraint_name
        """)
        print("ТАБЛИЦЫ, ССЫЛАЮЩИЕСЯ НА БОЙЦОВ ИГРОКА:")
        for row in rows:
            print(dict(row))

        print("\nПРОФИЛЬ:")
        print(await conn.fetch(
            "SELECT user_id, display_name FROM players"
        ))
    finally:
        await conn.close()

asyncio.run(main())
