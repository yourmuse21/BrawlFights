
from pathlib import Path

from asyncpg import Pool


MIGRATIONS_DIR = Path(__file__).parent / "migrations"


async def run_migrations(pool: Pool):
    async with pool.acquire() as connection:
        async with connection.transaction():

            # Не допускаем одновременного применения миграций
            await connection.execute(
                "SELECT pg_advisory_xact_lock(748291);"
            )

            # Таблица истории миграций
            await connection.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )

            migration_files = sorted(
                MIGRATIONS_DIR.glob("*.sql")
            )

            for migration_file in migration_files:
                version = migration_file.name

                already_applied = await connection.fetchval(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM schema_migrations
                        WHERE version = $1
                    );
                    """,
                    version,
                )

                if already_applied:
                    continue

                sql = migration_file.read_text(encoding="utf-8")

                await connection.execute(sql)

                await connection.execute(
                    """
                    INSERT INTO schema_migrations (version)
                    VALUES ($1);
                    """,
                    version,
                )

                print(f"Применена миграция: {version}")

    print("Проверка миграций завершена.")
