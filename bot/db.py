from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot.config import settings
from bot.models import Base

engine = create_async_engine(settings.database_url)
Session = async_sessionmaker(engine, expire_on_commit=False)


# Mavjud bazaga keyin qo'shilgan ustunlar (create_all eski jadvalni o'zgartirmaydi)
ADDED_COLUMNS = {
    "parents": {"phone_verified": "BOOLEAN NOT NULL DEFAULT 0",
                "kids_from_platform": "BOOLEAN NOT NULL DEFAULT 0"},
    "consents": {"phone_verified": "BOOLEAN NOT NULL DEFAULT 0",
                 "children_confirmed": "BOOLEAN NOT NULL DEFAULT 0"},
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
