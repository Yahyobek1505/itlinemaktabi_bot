from uuid import uuid4

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from bot.config import settings
from bot.models import Base

_engine_kwargs: dict = {}
if settings.database_url.startswith("postgresql+asyncpg"):
    # Serverless: har so'rov o'z ulanishini ochib-yopadi (Neon uxlab qolsa ham eski ulanish qolmaydi).
    # statement_cache_size=0 va noyob nomlar — Neon'ning pooler (PgBouncer) manzili bilan ham ishlashi uchun.
    _engine_kwargs = {"poolclass": NullPool, "connect_args": {
        "statement_cache_size": 0,
        "prepared_statement_name_func": lambda: f"__asyncpg_{uuid4()}__",
    }}

engine = create_async_engine(settings.database_url, **_engine_kwargs)
Session = async_sessionmaker(engine, expire_on_commit=False)


# Mavjud bazaga keyin qo'shilgan ustunlar (create_all eski jadvalni o'zgartirmaydi)
ADDED_COLUMNS = {
    "parents": {"phone_verified": "BOOLEAN NOT NULL DEFAULT FALSE",
                "kids_from_platform": "BOOLEAN NOT NULL DEFAULT FALSE"},
    "consents": {"phone_verified": "BOOLEAN NOT NULL DEFAULT FALSE",
                 "children_confirmed": "BOOLEAN NOT NULL DEFAULT FALSE"},
}


def _add_missing_columns(conn) -> None:
    insp = inspect(conn)
    for table, columns in ADDED_COLUMNS.items():
        if not insp.has_table(table):
            continue
        have = {c["name"] for c in insp.get_columns(table)}
        for name, ddl in columns.items():
            if name not in have:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)
