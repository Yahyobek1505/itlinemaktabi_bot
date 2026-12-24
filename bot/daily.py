"""Fon vazifalari: yuborilmagan tasdiqlarni platformaga qayta yuborish va kunlik hisobot.

  • har daqiqada — platformaga yuborilmay qolgan tasdiqlar va platformada bekor qilingan tasdiqlar;
  • har kuni DAILY_REPORT_AT da (Toshkent) — adminlarga «bugun kim tasdiqladi» va umumiy holat.
"""
import asyncio
import logging
import os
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

RETRY_EVERY = 60  # eski qiymat; endi platforma faqat ish vaqtida, POLL_EVERY_MIN daqiqada bir so'raladi

# Platformani davriy so'rash oynasi (Toshkent vaqti). Oynadan tashqarida bot platformaga o'zi murojaat qilmaydi —
# platforma bazasi (Neon, bepul tarif) 5 daqiqa so'rovsiz qolsa uxlaydi va oylik vaqt tejaladi.
# Yangi tasdiq baribir darhol yuboriladi (platform.sync_soon), kechqurungi hisobot ham o'z vaqtida.
POLL_HOURS = os.getenv("PLATFORM_POLL_HOURS", "07:00-20:00")
POLL_DAYS = os.getenv("PLATFORM_POLL_DAYS", "1-6")  # 1 — dushanba, 7 — yakshanba
POLL_EVERY_MIN = max(1, int(os.getenv("PLATFORM_POLL_EVERY_MIN", "10") or 1))


def _parse_window() -> tuple[tuple[int, int], tuple[int, int], set[int]] | None:
    try:
        a, b = POLL_HOURS.split("-")
        start = tuple(int(x) for x in a.strip().split(":"))
        end = tuple(int(x) for x in b.strip().split(":"))
        days: set[int] = set()
        for part in POLL_DAYS.replace(" ", "").split(","):
            if "-" in part:
                x, y = part.split("-")
                days.update(range(int(x), int(y) + 1))
            elif part:
                days.add(int(part))
        return start, end, days
    except ValueError:
        return None


def poll_open(now: datetime) -> bool:
    """Hozir platformani davriy so'rash vaqtimi (ish kuni va ish soati)."""
    window = _parse_window()
    if window is None:
        return True  # noto'g'ri sozlama — avvalgidek har doim
    start, end, days = window
    now = now.astimezone(TASHKENT)
    return now.isoweekday() in days and start <= (now.hour, now.minute) < end


def next_poll_at(now: datetime) -> datetime:
    """Keyingi so'rov: soat bo'yicha N daqiqalik belgida (+30 soniya), oyna ochiq bo'lgan birinchi daqiqada.
    Belgilar platformadagi HR cron bilan bir vaqtga to'g'ri keladi — baza bir uyg'onishda ikkalasiga xizmat qiladi."""
    now = now.astimezone(TASHKENT)
    t = now.replace(second=30, microsecond=0)
    t += timedelta(minutes=POLL_EVERY_MIN - (t.minute % POLL_EVERY_MIN))
    if t <= now:
        t += timedelta(minutes=POLL_EVERY_MIN)
    for _ in range(8 * 24 * 60 // POLL_EVERY_MIN + 1):  # ko'pi bilan bir hafta oldinga
        if poll_open(t):
            return t
        t += timedelta(minutes=POLL_EVERY_MIN)
    return now + timedelta(hours=1)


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
    next_poll = datetime.now(TASHKENT)  # ishga tushganda bir marta darhol
    while True:
        now = datetime.now(TASHKENT)
        if now >= next_poll:
            try:
                await platform.sync()
            except Exception:
                log.exception("Platformaga qayta yuborishda xato")
            next_poll = next_poll_at(datetime.now(TASHKENT))
        now = datetime.now(TASHKENT)
        if next_report and now >= next_report:
            await send_report(bot)
            next_report = next_report_at(datetime.now(TASHKENT))
        wake = min(x for x in (next_poll, next_report) if x)
        await asyncio.sleep(max(1, min(3600, (wake - now).total_seconds())))


# --- Serverless (Vercel) rejimi: doimiy aylanuvchi `run()` yo'q, o'rniga cron va webhook so'rovlari

LAST_POLL_KEY = "platform_last_poll"
LAST_REPORT_KEY = "daily_report_last_date"


async def poll_if_due(force: bool = False) -> bool:
    """Platformani so'rash vaqti kelgan bo'lsa (ish vaqti, oxirgisidan POLL_EVERY_MIN o'tgan) — so'raydi.
    Webhook har yangilanishdan keyin va tashqi cron chaqiradi; baza uxlab yotgan bo'lsa ortiqcha uyg'otmaydi."""
    from bot.state import kv_get, kv_set

    if not platform.enabled():
        return False
    now = datetime.now(TASHKENT)
    if not force and not poll_open(now):
        return False
    last = await kv_get(LAST_POLL_KEY)
    if not force and last:
        try:
            if now - datetime.fromisoformat(last) < timedelta(minutes=POLL_EVERY_MIN):
                return False
        except ValueError:
            pass
    await kv_set(LAST_POLL_KEY, now.isoformat())
    try:
        await platform.sync()
    except Exception:
        log.exception("Platformaga qayta yuborishda xato")
    return True


async def report_if_due(bot: Bot) -> bool:
    """Kunlik hisobot (cron chaqiradi). Bir kunda bir marta: cron takrorlansa ham ikki marta ketmaydi."""
    from bot.state import kv_get, kv_set

    if _report_time() is None:
        return False
    today = datetime.now(TASHKENT).date().isoformat()
    if await kv_get(LAST_REPORT_KEY) == today:
        return False
    await kv_set(LAST_REPORT_KEY, today)
    await send_report(bot)
    return True
