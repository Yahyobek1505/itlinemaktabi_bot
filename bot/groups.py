"""Guruhlar ro'yxati bilan ishlash.

Telegram "bot qaysi guruhlarda bor" degan ro'yxatni bermaydi, shuning uchun bot
qo'shilgan / admin qilingan / chiqarilgan paytdagi o'zgarishlarni o'zi bazaga yozib boradi.
"""
from sqlalchemy import select

from bot.db import Session
from bot.models import Group


async def upsert(chat_id: int, title: str, is_admin: bool) -> Group:
    async with Session() as session:
        group = await session.get(Group, chat_id)
        if group is None:
            group = Group(chat_id=chat_id)
            session.add(group)
        group.title = title or ""
        group.is_admin = is_admin
        group.active = True
        await session.commit()
        return group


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
            select(Group).where(Group.active, Group.is_admin).order_by(Group.title)
        )
        return list(rows)


async def not_admin_groups() -> list[Group]:
    """Bot a'zo, lekin admin emas — bu guruhlarga xabar yuborilmaydi."""
    async with Session() as session:
        rows = await session.scalars(
            select(Group).where(Group.active, Group.is_admin.is_(False)).order_by(Group.title)
        )
        return list(rows)
