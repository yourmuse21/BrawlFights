
import asyncpg

from config import (
    DB_HOST,
    DB_PORT,
    DB_NAME,
    DB_USER,
    DB_PASSWORD,
    check_database_config,
)


async def create_db_pool():
    check_database_config()

    pool = await asyncpg.create_pool(
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        min_size=1,
        max_size=10,
        command_timeout=30,
    )

    return pool


async def close_db_pool(pool):
    if pool is not None:
        await pool.close()
