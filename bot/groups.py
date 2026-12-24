"""Guruhlar ro'yxati bilan ishlash.

Telegram "bot qaysi guruhlarda bor" degan ro'yxatni bermaydi, shuning uchun bot
qo'shilgan / admin qilingan / chiqarilgan paytdagi o'zgarishlarni o'zi bazaga yozib boradi.
"""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from bot.config import settings
from bot.db import Session
from bot.models import Group, utcnow


async def upsert(chat_id: int, title: str, is_admin: bool) -> Group:
    # Bitta guruhdan bir vaqtda ikki xabar kelsa (masalan, bot qo'shilganda va
    # /register), "o'qib, keyin yozish" ikkala tomonda ham INSERT qilib, UNIQUE
    # xatosiga uchrardi. Shuning uchun bitta atomar INSERT ... ON CONFLICT.
    now = utcnow()
    values = {"title": title or "", "is_admin": is_admin, "active": True, "updated_at": now}
    insert = pg_insert if settings.database_url.startswith("postgresql") else sqlite_insert
    stmt = insert(Group).values(chat_id=chat_id, created_at=now, **values)
    stmt = stmt.on_conflict_do_update(index_elements=[Group.chat_id], set_=values)
    async with Session() as session:
        await session.execute(stmt)
        await session.commit()
        return await session.get(Group, chat_id)


async def deactivate(chat_id: int) -> None:
    async with Session() as session:
        group = await session.get(Group, chat_id)
        if group is not None:
            group.active = False
            group.is_admin = False
            await session.commit()


async def set_title(chat_id: int, title: str) -> None:
    async with Session() as session:
        group = await session.get(Group, chat_id)
        if group is not None:
            group.title = title
            await session.commit()


async def migrate(old_id: int, new_id: int) -> None:
    """Oddiy guruh supergroup'ga aylanganda ID o'zgaradi."""
    async with Session() as session:
        old = await session.get(Group, old_id)
        if old is None:
            return
        new = await session.get(Group, new_id)
        if new is None:
            new = Group(chat_id=new_id, title=old.title, is_admin=old.is_admin, active=True)
            session.add(new)
        await session.delete(old)
        await session.commit()


async def target_groups() -> list[Group]:
    """Xabar yuboriladigan guruhlar: bot a'zo va admin."""
    async with Session() as session:
        rows = await session.scalars(
            select(Group)
            # Tasdiqlar guruhiga e'lon yuborilmaydi
            .where(Group.active, Group.is_admin, Group.chat_id != settings.consent_chat_id)
            .order_by(Group.title)
        )
        return list(rows)


async def not_admin_groups() -> list[Group]:
    """Bot a'zo, lekin admin emas — bu guruhlarga xabar yuborilmaydi."""
    async with Session() as session:
        rows = await session.scalars(
            select(Group).where(Group.active, Group.is_admin.is_(False)).order_by(Group.title)
        )
        return list(rows)
