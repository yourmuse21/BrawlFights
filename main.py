
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand

from config import BOT_TOKEN
from bot.handlers import router
from database.connection import create_db_pool, close_db_pool
from database.models import create_tables
from database.migration_runner import run_migrations


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    dp.include_router(router)

    db_pool = None

    try:
        db_pool = await create_db_pool()

# Создаём базовую таблицу игроков
        await create_tables(db_pool)

# Применяем новые миграции
        await run_migrations(db_pool)

        dp["db_pool"] = db_pool

        await bot.set_my_commands([
            BotCommand(command="start", description="Главное меню"),
            BotCommand(command="help", description="Помощь"),
            BotCommand(command="cancel_battle", description="Отменить текущий бой без сброса прогресса"),
        ])

        logging.info("Brawl Fights запущен!")

        await dp.start_polling(bot)

    finally:
        if db_pool is not None:
            await close_db_pool(db_pool)

        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
