"""Adminlar uchun tasdiq kartochkalari (Tasdiqlar guruhi yoki adminlarning shaxsiy chati)."""
import logging
from datetime import timedelta, timezone
from html import escape

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.config import settings
from bot.models import Consent

log = logging.getLogger(__name__)
TASHKENT = timezone(timedelta(hours=5))

METHODS = {
    "text": "✍️ Yozma",
    "voice": "🎙 Ovozli xabar",
    "phone": "📞 Telefon orqali",
    "manual": "🗂 Qo'lda kiritilgan",
}
STATUSES = {"pending": "⏳ Kutilmoqda", "confirmed": "✅ Tasdiqlangan", "rejected": "❌ Rad etilgan"}


def fmt_time(dt) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TASHKENT).strftime("%d.%m.%Y %H:%M")


def card_text(c: Consent) -> str:
    lines = [
        f"<b>Tasdiq #{c.id}</b> · {STATUSES.get(c.status, c.status)}",
        f"👤 Ota-ona: {escape(c.parent_name)}",
        f"📱 Telefon: {escape(c.phone or '—')}",
        f"🧒 Farzand(lar): {escape(c.children_text)}",
        f"Usul: {METHODS.get(c.method, c.method)}",
        f"Sana: {fmt_time(c.created_at)} · qoidalar v{c.rules_version}",
    ]
    if c.text_value:
        lines.append(f"Yozgani: «{escape(c.text_value)}»")
    if c.voice_duration:
        lines.append(f"Ovozli xabar: {c.voice_duration} soniya")
    if c.reviewed_by:
        lines.append(f"Ko'rib chiqdi: {escape(c.reviewed_by)} · {fmt_time(c.reviewed_at)}")
    return "\n".join(lines)


def card_kb(c: Consent) -> InlineKeyboardMarkup | None:
    # Ism-familiya maktab ro'yxatiga mos kelmasa — ota-ona boshidan ro'yxatdan o'tadi
    rereg = [InlineKeyboardButton(text="🔄 Ism-familiya noto'g'ri — qaytarish",
                                  callback_data=f"c:re:{c.id}")]
    if c.status == "pending":
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Telefonda tasdiqladi", callback_data=f"c:ok:{c.id}"),
            InlineKeyboardButton(text="❌ Bog'lanib bo'lmadi", callback_data=f"c:no:{c.id}"),
        ], rereg])
    if c.status == "confirmed" and c.reviewed_by is None:
        # Yozma/ovozli tasdiq noto'g'ri bo'lsa (masalan, bo'sh ovozli xabar) admin rad eta oladi
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="❌ Rad etish (tasdiqni qayta so'rash)", callback_data=f"c:no:{c.id}"),
        ], rereg])
    if c.status == "confirmed":
        return InlineKeyboardMarkup(inline_keyboard=[rereg])
    return None


def destinations() -> list[int]:
    return [settings.consent_chat_id] if settings.consent_chat_id else sorted(settings.admin_ids)


NOT_FOUND_HEAD = (
    "⚠️ <b>Platformada topilmadi</b>\n"
    "Ota-ona yoki farzand ism-familiyasi maktab ro'yxatiga mos kelmadi. Tekshiring:\n"
    "• yozuvda xato bo'lsa — «🔄 Ism-familiya noto'g'ri — qaytarish» (ota-ona qaytadan ro'yxatdan o'tadi);\n"
    "• to'g'ri bo'lsa — platformada «Ko'rib chiqish kerak» bo'limida o'quvchiga bog'lang.\n\n"
)


async def send_card(bot: Bot, c: Consent, chat_ids: list[int] | None = None, head: str = "") -> None:
    for chat_id in chat_ids or destinations():
        try:
            if c.voice_file_id:
                await bot.send_voice(chat_id, c.voice_file_id, caption=head + card_text(c),
                                     reply_markup=card_kb(c))
            else:
                await bot.send_message(chat_id, head + card_text(c), reply_markup=card_kb(c))
        except Exception:
            log.exception("Tasdiq kartochkasini %s ga yuborib bo'lmadi", chat_id)


async def alert_not_found(bot: Bot, items: list[Consent]) -> None:
    """Platforma bog'lay olmagan tasdiqlar — adminlarga darhol, «qaytarish» tugmasi bilan."""
    for c in items:
        await send_card(bot, c, head=NOT_FOUND_HEAD)
