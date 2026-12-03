"""Ota-onalar va ularning tasdiqlari bilan ishlash (baza)."""
import re

from sqlalchemy import func, select

from bot.db import Session
from bot.models import Child, Consent, Parent, utcnow

APOSTROPHES = "'`ʻʼ‘’ʹ"


def normalize(text: str) -> str:
    text = text.lower()
    for ch in APOSTROPHES:
        text = text.replace(ch, "")
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def children_text(parent: Parent) -> str:
    return "; ".join(f"{c.full_name} ({c.class_name})" for c in parent.children)


def statement(parent: Parent) -> str:
    kids = ", ".join(f"{c.full_name} ({c.class_name})" for c in parent.children)
    return (
        f"Men, {parent.full_name}, ITLINE Maktabining ichki tartib-intizom qoidalari bilan "
        f"tanishib chiqdim va farzandim {kids} qoidabuzarlik qilgan holatda qo'llanishi mumkin "
        "bo'lgan barcha intizomiy choralarga roziman."
    )


def text_confirms(parent: Parent, text: str) -> bool:
    """Yozma tasdiq: "roziman" so'zi va ro'yxatdan o'tgan ismning kamida 2 qismi bo'lishi kerak."""
    words = set(normalize(text).split())
    if not ({"roziman", "розиман", "согласен", "согласна"} & words):
        return False
    name_parts = [w for w in normalize(parent.full_name or "").split() if len(w) > 1]
    needed = min(2, len(name_parts))
    return sum(1 for w in name_parts if w in words) >= needed


async def get_parent(user_id: int) -> Parent | None:
    async with Session() as session:
        return await session.get(Parent, user_id)


async def get_or_create(user_id: int, username: str | None) -> Parent:
    async with Session() as session:
        parent = await session.get(Parent, user_id)
        if parent is None:
            parent = Parent(user_id=user_id, username=username, step="read")
            session.add(parent)
            await session.commit()
            parent = await session.get(Parent, user_id)
        return parent


async def update(user_id: int, **fields) -> Parent:
    async with Session() as session:
        parent = await session.get(Parent, user_id)
        for key, value in fields.items():
            setattr(parent, key, value)
        await session.commit()
        await session.refresh(parent, ["children"])
        return parent


async def add_child(user_id: int, full_name: str, class_name: str) -> Parent:
    async with Session() as session:
        session.add(Child(parent_id=user_id, full_name=full_name, class_name=class_name))
        parent = await session.get(Parent, user_id)
        parent.pending_child = None
        parent.step = "more"
        await session.commit()
        await session.refresh(parent, ["children"])
        return parent


async def set_children(user_id: int, children: list[tuple[str, str]], step: str) -> Parent:
    """Farzandlar ro'yxatini butunlay almashtiradi (platformadan topilganlar)."""
    async with Session() as session:
        for child in await session.scalars(select(Child).where(Child.parent_id == user_id)):
            await session.delete(child)
        for full_name, class_name in children:
            session.add(Child(parent_id=user_id, full_name=full_name, class_name=class_name))
        parent = await session.get(Parent, user_id)
        parent.pending_child = None
        parent.step = step
        await session.commit()
        await session.refresh(parent, ["children"])
        return parent


async def reset_children(user_id: int) -> None:
    async with Session() as session:
        parent = await session.get(Parent, user_id)
        parent.children.clear()
        parent.kids_from_platform = False
        await session.commit()


async def remove_child(user_id: int, child_id: int) -> Parent:
    """Ota-ona platforma topgan ro'yxatdan «mening farzandim emas» deb olib tashladi."""
    async with Session() as session:
        child = await session.get(Child, child_id)
        if child is not None and child.parent_id == user_id:
            await session.delete(child)
        await session.commit()
        parent = await session.get(Parent, user_id)
        await session.refresh(parent, ["children"])
        return parent


async def last_consent(user_id: int) -> Consent | None:
    async with Session() as session:
        return await session.scalar(
            select(Consent).where(Consent.parent_id == user_id).order_by(Consent.id.desc()).limit(1)
        )


async def create_consent(parent: Parent, rules_version: int, method: str, status: str,
                         **fields) -> Consent:
    async with Session() as session:
        consent = Consent(
            parent_id=parent.user_id,
            rules_version=rules_version,
            method=method,
            status=status,
            parent_name=parent.full_name or "",
            phone=parent.phone or "",
            phone_verified=bool(parent.phone_verified),
            children_confirmed=bool(parent.kids_from_platform),
            children_text=children_text(parent),
            statement=statement(parent),
            **fields,
        )
        session.add(consent)
        db_parent = await session.get(Parent, parent.user_id)
        db_parent.step = "done" if status == "confirmed" else "phone_wait"
        await session.commit()
        return await session.get(Consent, consent.id)


async def set_voice_path(consent_id: int, path: str) -> None:
    async with Session() as session:
        consent = await session.get(Consent, consent_id)
        consent.voice_path = path
        await session.commit()


async def review(consent_id: int, status: str, reviewer: str) -> Consent | None:
    """Admin qarori. Allaqachon ko'rib chiqilgan bo'lsa None qaytaradi."""
    async with Session() as session:
        consent = await session.get(Consent, consent_id)
        if consent is None:
            return None
        allowed = (consent.status == "pending") or (
            consent.status == "confirmed" and status == "rejected" and consent.reviewed_by is None
        )
        if not allowed:
            return None
        consent.status = status
        consent.reviewed_by = reviewer
        consent.reviewed_at = utcnow()
        parent = await session.get(Parent, consent.parent_id)
        parent.step = "done" if status == "confirmed" else "method"
        await session.commit()
        return await session.get(Consent, consent_id)


async def reregister(consent_id: int, reviewer: str) -> Consent | None:
    """Ota-ona ma'lumotlari maktab ro'yxatiga mos kelmadi: tasdiq(lar) bekor qilinadi, ism, telefon
    va farzandlar o'chiriladi, ota-ona ro'yxatdan o'tishning boshiga (ism-familiya) qaytariladi.
    Allaqachon rad etilgan bo'lsa None qaytaradi."""
    async with Session() as session:
        consent = await session.get(Consent, consent_id)
        if consent is None or consent.status == "rejected":
            return None
        now = utcnow()
        active = await session.scalars(
            select(Consent).where(Consent.parent_id == consent.parent_id, Consent.status != "rejected")
        )
        for c in active:
            c.status = "rejected"
            c.reviewed_by = f"{reviewer} · qayta ro'yxatdan o'tishga qaytarildi"
            c.reviewed_at = now
        for child in await session.scalars(select(Child).where(Child.parent_id == consent.parent_id)):
            await session.delete(child)
        parent = await session.get(Parent, consent.parent_id)
        parent.full_name = None
        parent.phone = None
        parent.phone_verified = False
        parent.kids_from_platform = False
        parent.pending_child = None
        parent.step = "name"
        await session.commit()
        return await session.get(Consent, consent_id)


async def not_found_on_platform() -> list[Consent]:
    """Platformaga yuborilgan, lekin u yerda hech bir o'quvchiga bog'lanmagan tasdiqlar."""
    from bot.models import PlatformSync

    async with Session() as session:
        rows = await session.scalars(
            select(Consent).join(PlatformSync, PlatformSync.consent_id == Consent.id)
            .where(Consent.status == "confirmed", PlatformSync.sent_status == "confirmed",
                   PlatformSync.needs_review.is_(True))
            .order_by(Consent.id)
        )
        return list(rows)


async def cancel_pending(user_id: int) -> None:
    """Ota-ona telefon usulidan boshqa usulga o'tmoqchi."""
    async with Session() as session:
        rows = await session.scalars(
            select(Consent).where(Consent.parent_id == user_id, Consent.status == "pending")
        )
        for consent in rows:
            consent.status = "rejected"
            consent.reviewed_by = "ota-ona usulni o'zgartirdi"
            consent.reviewed_at = utcnow()
        parent = await session.get(Parent, user_id)
        parent.step = "method"
        await session.commit()


async def pending_consents() -> list[Consent]:
    async with Session() as session:
        rows = await session.scalars(
            select(Consent).where(Consent.status == "pending").order_by(Consent.id)
        )
        return list(rows)


async def stats() -> dict:
    async with Session() as session:
        by_method = dict((await session.execute(
            select(Consent.method, func.count()).where(Consent.status == "confirmed")
            .group_by(Consent.method)
        )).all())
        pending = await session.scalar(
            select(func.count()).select_from(Consent).where(Consent.status == "pending")
        )
        confirmed_parents = select(Consent.parent_id).where(Consent.status == "confirmed")
        unfinished = await session.scalar(
            select(func.count()).select_from(Parent).where(
                Parent.step.not_in(["done", "phone_wait"]),
                Parent.user_id.not_in(confirmed_parents),
            )
        )
        by_class = (await session.execute(
            select(Child.class_name, func.count())
            .where(Child.parent_id.in_(confirmed_parents))
            .group_by(Child.class_name).order_by(Child.class_name)
        )).all()
    return {
        "by_method": by_method,
        "confirmed": sum(by_method.values()),
        "pending": pending or 0,
        "unfinished": unfinished or 0,
        "by_class": by_class,
    }


async def export_rows() -> tuple[list[Consent], list[Parent]]:
    async with Session() as session:
        consents = list(await session.scalars(
            select(Consent).where(Consent.status.in_(["confirmed", "pending"])).order_by(Consent.id)
        ))
        confirmed_parents = select(Consent.parent_id).where(Consent.status.in_(["confirmed", "pending"]))
        unfinished = list(await session.scalars(
            select(Parent).where(Parent.user_id.not_in(confirmed_parents)).order_by(Parent.created_at)
        ))
    return consents, unfinished
