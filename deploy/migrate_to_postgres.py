"""Eski SQLite bazani (VPS'dagi itline.db) Neon/Postgres'ga ko'chirish.

Ishlatish (kompyuterda yoki serverda, loyiha papkasida):
    SOURCE_DB=itline.db DATABASE_URL='postgresql://...neon.tech/neondb?sslmode=require' \
        python -m deploy.migrate_to_postgres

- Postgres'da jadvallar bo'lmasa yaratadi. Har jadvalda allaqachon yozuv bo'lsa — o'sha jadvalni o'tkazib yuboradi
  (ikki marta ishga tushirilsa ham ma'lumot ikkilanmaydi).
- Avtomatik raqamlanadigan ID'lar (e'lonlar, tasdiqlar...) saqlanadi va Postgres hisoblagichi ulardan keyinga suriladi.
- Vaqtinchalik holat jadvallari (fsm_state, album_parts, kv) ko'chirilmaydi.
"""
import asyncio
import os
import sys

from sqlalchemy import Integer, func, select, text
from sqlalchemy.ext.asyncio import create_async_engine

SKIP = {"fsm_state", "album_parts", "kv"}


async def main() -> None:
    source = os.environ.get("SOURCE_DB", "itline.db")
    if not os.path.exists(source):
        sys.exit(f"Manba baza topilmadi: {source}")
    os.environ.setdefault("BOT_TOKEN", "0:migrate")
    os.environ.setdefault("ADMIN_IDS", "0")
    from bot.config import settings
    from bot.db import engine as target, init_db
    from bot.models import Base

    if not settings.database_url.startswith("postgresql"):
        sys.exit("DATABASE_URL Postgres (Neon) manzili bo'lishi kerak.")
    await init_db()
    src = create_async_engine(f"sqlite+aiosqlite:///{source}")

    async with src.connect() as s, target.begin() as t:
        src_tables = set(await s.run_sync(lambda c: __import__("sqlalchemy").inspect(c).get_table_names()))
        for table in Base.metadata.sorted_tables:
            if table.name in SKIP or table.name not in src_tables:
                continue
            if (await t.execute(select(func.count()).select_from(table))).scalar():
                print(f"  {table.name}: Postgres'da allaqachon bor — o'tkazib yuborildi")
                continue
            src_cols = {r[1] for r in (await s.execute(text(f"PRAGMA table_info({table.name})"))).all()}
            cols = [c for c in table.columns if c.name in src_cols]
            rows = (await s.execute(select(*[table.c[c.name] for c in cols]))).mappings().all()
            if rows:
                await t.execute(table.insert(), [dict(r) for r in rows])
            # SERIAL hisoblagichini eng katta ID'dan keyinga surish
            pk = list(table.primary_key.columns)
            if len(pk) == 1 and isinstance(pk[0].type, Integer) and pk[0].autoincrement is not False and rows:
                await t.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table.name}', '{pk[0].name}'), "
                    f"(SELECT COALESCE(MAX({pk[0].name}), 1) FROM {table.name}))"))
            print(f"  {table.name}: {len(rows)} ta yozuv")
    await src.dispose()
    print("Tayyor.")


if __name__ == "__main__":
    asyncio.run(main())
