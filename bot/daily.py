"""Fon vazifalari: yuborilmagan tasdiqlarni platformaga qayta yuborish va kunlik hisobot.

  • har daqiqada — platformaga yuborilmay qolgan tasdiqlar va platformada bekor qilingan tasdiqlar;
  • har kuni DAILY_REPORT_AT da (Toshkent) — adminlarga «bugun kim tasdiqladi» va umumiy holat.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from html import escape

from aiogram import Bot
from sqlalchemy import select

from bot import consents, platform
from bot.cards import METHODS, TASHKENT
from bot.config import settings
from bot.db import Session
from bot.models import Consent

log = logging.getLogger(__name__)

RETRY_EVERY = 60  # platformada bekor qilingan tasdiq ota-onaga 1 daqiqada yetib boradi


def _report_time() -> tuple[int, int] | None:
    try:
        h, m = settings.daily_report_at.split(":")
        return int(h), int(m)
    except ValueError:
        return None


def next_report_at(now: datetime) -> datetime | None:
    hm = _report_time()
    if hm is None:
        return None
    at = now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
    return at if at > now else at + timedelta(days=1)


async def today_consents(now: datetime) -> list[Consent]:
    """Bugun (Toshkent vaqti) tasdiqlanganlar — telefon usulida admin tasdiqlagan vaqt hisobga olinadi."""
    start = now.astimezone(TASHKENT).replace(hour=0, minute=0, second=0, microsecond=0)
    async with Session() as session:
        rows = await session.scalars(
            select(Consent).where(Consent.status == "confirmed").order_by(Consent.id)
        )
        out = []
        for c in rows:
            when = c.reviewed_at if c.method == "phone" and c.reviewed_at else c.created_at
            if when.tzinfo is None:  # SQLite zonasiz qaytaradi — bazada UTC
                when = when.replace(tzinfo=timezone.utc)
            if when >= start:
                out.append(c)
        return out


async def report_text(now: datetime) -> str:
    today = await today_consents(now)
    lines = [f"<b>📋 Kunlik hisobot — qoidalar tasdig'i</b> ({now:%d.%m.%Y})", ""]
    if today:
        lines.append(f"<b>Bugun tasdiqladi: {len(today)} ota-ona</b>")
        for i, c in enumerate(today, 1):
            kids = ", ".join(f"{k['full_name']} ({k['class_name']})" for k in platform.parse_children(c.children_text))
            method = METHODS.get(c.method, c.method).split(" ", 1)[-1].lower()
            lines.append(f"{i}. {escape(c.parent_name, quote=False)} — {escape(kids, quote=False) or '—'} · {method}")
    else:
        lines.append("Bugun yangi tasdiq bo'lmadi.")

    s = await platform.summary()
    if s:
        lines += ["", f"<b>Platformada:</b> {s['confirmed']} / {s['total']} o'quvchi ({s['percent']}%)"]
        low = sorted((c for c in s["classes"] if c["total"]), key=lambda c: c["confirmed"] / c["total"])[:3]
        if low:
            lines.append("Eng past: " + ", ".join(
                f"{escape(c['name'], quote=False)} {c['confirmed']}/{c['total']}" for c in low))
        if s.get("needs_review"):
            lines.append(f"⚠️ Ko'rib chiqish kerak: {s['needs_review']} ta (platforma → Hisobotlar → Qoidalar tasdig'i)")
    else:
        st = await consents.stats()
        lines += ["", f"Botda jami tasdiqlagan ota-onalar: <b>{st['confirmed']}</b>"]
        if platform.enabled():
            lines.append("⚠️ Platformaga ulanib bo'lmadi — raqamlar faqat botdan.")
    left = await platform.pending_count()
    if left:
        lines.append(f"⏳ Platformaga hali yuborilmagan: {left} ta (avtomatik qayta yuboriladi)")
    st = await consents.stats()
    if st["pending"]:
        lines.append(f"📞 Telefon orqali kutilmoqda: {st['pending']} ta (/pending)")
    return "\n".join(lines)


async def send_report(bot: Bot) -> None:
    now = datetime.now(TASHKENT)
    try:
        await platform.sync()
    except Exception:
        log.exception("Kunlik hisobotdan oldin platformaga yuborib bo'lmadi")
    text = await report_text(now)
    for admin_id in sorted(settings.admin_ids):
        try:
            await bot.send_message(admin_id, text)
        except Exception:
            log.warning("Kunlik hisobotni admin %s ga yuborib bo'lmadi", admin_id)


async def run(bot: Bot) -> None:
    """Bot ishlab turgan vaqt davomida aylanadi."""
    await platform.refresh_classes()
    next_report = next_report_at(datetime.now(TASHKENT))
    while True:
        try:
            await platform.sync()
        except Exception:
            log.exception("Platformaga qayta yuborishda xato")
        now = datetime.now(TASHKENT)
        if next_report and now >= next_report:
            await send_report(bot)
            next_report = next_report_at(datetime.now(TASHKENT))
        wait = RETRY_EVERY
        if next_report:
            wait = min(wait, max(1, (next_report - now).total_seconds()))
        await asyncio.sleep(wait)
