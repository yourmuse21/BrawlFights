
CREATE_PLAYERS_TABLE = """
CREATE TABLE IF NOT EXISTS players (
    user_id BIGINT PRIMARY KEY,
    username TEXT,
    coins INTEGER NOT NULL DEFAULT 0,
    gems INTEGER NOT NULL DEFAULT 0,
    campaign_level INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


async def create_tables(pool):
    async with pool.acquire() as connection:
        await connection.execute(CREATE_PLAYERS_TABLE)
