"""Read-only preflight for the Telegram bot and PostgreSQL deployment.

Run after installing requirements and filling .env. This script never applies
migrations, writes game data, or prints credentials.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parent
EXPECTED_MIGRATIONS = {
    path.name for path in (ROOT / "database" / "migrations").glob("*.sql")
}
REQUIRED_TABLES = {
    "players",
    "fighters",
    "player_fighters",
    "skins",
    "player_skins",
    "player_teams",
    "team_slots",
    "equipment_templates",
    "player_equipment",
    "inventory_items",
    "player_inventory",
    "campaign_progress",
    "currency_transactions",
    "tutorial_progress",
    "player_daily_stats",
    "starr_drops",
    "active_battle_sessions",
    "player_rewards",
}


def report(label: str, ok: bool, details: str = "") -> None:
    mark = "OK" if ok else "FAIL"
    suffix = f" — {details}" if details else ""
    print(f"[{mark}] {label}{suffix}")


async def main() -> int:
    load_dotenv(ROOT / ".env")

    token = os.getenv("BOT_TOKEN", "").strip()
    db_host = os.getenv("DB_HOST", "").strip()
    db_name = os.getenv("DB_NAME", "").strip()
    db_user = os.getenv("DB_USER", "").strip()
    db_password = os.getenv("DB_PASSWORD", "")
    try:
        db_port = int(os.getenv("DB_PORT", "5432"))
    except ValueError:
        db_port = -1

    missing = [
        key for key, value in {
            "BOT_TOKEN": token,
            "DB_HOST": db_host,
            "DB_NAME": db_name,
            "DB_USER": db_user,
            "DB_PASSWORD": db_password,
        }.items() if not value
    ]
    config_ok = not missing and 1 <= db_port <= 65535
    report("Конфигурация .env", config_ok,
           "все обязательные поля заполнены" if config_ok else
           "проверь поля: " + ", ".join(missing or ["DB_PORT (1–65535)"]))
    if not config_ok:
        return 1

    try:
        import asyncpg
    except ImportError:
        report("Пакет asyncpg", False, "установи зависимости: python -m pip install -r requirements.txt")
        return 1

    try:
        from aiogram import Bot
    except ImportError:
        report("Пакет aiogram", False, "установи зависимости: python -m pip install -r requirements.txt")
        return 1

    db_ok = False
    bot_ok = False
    pool = None
    bot = Bot(token=token)
    try:
        try:
            pool = await asyncpg.create_pool(
                host=db_host,
                port=db_port,
                database=db_name,
                user=db_user,
                password=db_password,
                min_size=1,
                max_size=2,
                command_timeout=10,
            )
            async with pool.acquire() as connection:
                await connection.fetchval("SELECT 1")
                report("Подключение PostgreSQL", True, f"{db_host}:{db_port}/{db_name}")

                table_rows = await connection.fetch(
                    "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"
                )
                existing_tables = {row["tablename"] for row in table_rows}
                if "schema_migrations" in existing_tables:
                    rows = await connection.fetch(
                        "SELECT version FROM schema_migrations ORDER BY version"
                    )
                    applied = {row["version"] for row in rows}
                else:
                    applied = set()
                missing_migrations = sorted(EXPECTED_MIGRATIONS - applied)
                report(
                    "SQL-миграции",
                    not missing_migrations,
                    "все применены" if not missing_migrations else
                    "не применены: " + ", ".join(missing_migrations),
                )

                missing_tables = sorted(REQUIRED_TABLES - existing_tables)
                report(
                    "Структура базы",
                    not missing_tables,
                    "обязательные таблицы на месте" if not missing_tables else
                    "отсутствуют: " + ", ".join(missing_tables),
                )

                if not missing_tables:
                    player_count = await connection.fetchval("SELECT COUNT(*) FROM players")
                    fighter_count = await connection.fetchval("SELECT COUNT(*) FROM fighters")
                    report("Чтение игровых данных", True,
                           f"игроков: {player_count}, бойцов в каталоге: {fighter_count}")
                db_ok = not missing_migrations and not missing_tables
        except Exception as exc:
            report("Подключение/проверка PostgreSQL", False,
                   f"{type(exc).__name__}: {str(exc)[:240]}")

        try:
            me = await bot.get_me()
            report("Telegram Bot API", True, f"бот @{me.username}" if me.username else "бот доступен")
            bot_ok = True
        except Exception as exc:
            report("Telegram Bot API", False,
                   f"{type(exc).__name__}: {str(exc)[:240]}")
    finally:
        if pool is not None:
            await pool.close()
        await bot.session.close()

    overall = db_ok and bot_ok
    report("ИТОГ", overall,
           "можно переходить к запуску main.py" if overall else
           "исправь отмеченные пункты; миграции этот тест не запускает")
    return 0 if overall else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
