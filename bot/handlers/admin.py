"""Admin bilan shaxsiy chat: e'lon qabul qilish, ko'rinishini ko'rsatish, tasdiqlash va yuborish."""
from __future__ import annotations

import asyncio
import html
import logging
import secrets
from dataclasses import dataclass

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandStart
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from bot.config import Config
from bot.db.database import Database
from bot.filters import IsAdmin
from bot.services.broadcast import BroadcastResult, run_broadcast
from bot.services.content import (
    ContentError,
    Payload,
    build_album_payload,
    build_payload,
    render_signature,
    send_payload,
)

log = logging.getLogger(__name__)

router = Router(name="admin")
router.message.filter(F.chat.type == ChatType.PRIVATE, IsAdmin())
router.callback_query.filter(IsAdmin())

# Albom qismlari alohida xabar bo'lib keladi: shuncha vaqt kutib, birga yig'amiz
ALBUM_WAIT_SECONDS = 1.2

HELP_TEXT = (
    "<b>IT Line maktabi — e'lon boti</b>\n\n"
    "Menga istalgan xabarni yuboring (matn, rasm, video, fayl, albom, ovozli xabar). "
    "Men uning ko'rinishini ko'rsataman, siz tasdiqlasangiz — men admin bo'lgan "
    "barcha guruhlarga yuboraman.\n\n"
    "<b>Buyruqlar</b>\n"
    "/groups — e'lon boradigan guruhlar ro'yxati\n"
    "/cancel — tayyorlangan e'lonni bekor qilish\n"
    "/help — yordam\n\n"
    "<b>Yangi guruh qo'shish</b>\n"
    "Botni guruhga qo'shing va admin qiling — guruh avtomatik ro'yxatga tushadi. "
    "Bot avvaldan guruhda bo'lsa, guruhda /register deb yozing."
)


class BroadcastAction(CallbackData, prefix="bc"):
    action: str  # send | cancel
    token: str


@dataclass
class Pending:
    token: str
    payload: Payload


# admin_id -> tayyorlangan e'lon. Bitta admin bir vaqtda bitta e'lon tayyorlaydi.
_pending: dict[int, Pending] = {}
# (chat_id, media_group_id) -> xabarlar
_albums: dict[tuple[int, str], list[Message]] = {}


def _signature(config: Config, message: Message) -> str | None:
    if not config.signature_enabled or not message.from_user:
        return None
    name = config.admin_names.get(message.from_user.id) or message.from_user.full_name
    return render_signature(config.signature_template, name)


def _confirm_kb(token: str, count: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"✅ Yuborish ({count} ta guruh)",
                    callback_data=BroadcastAction(action="send", token=token).pack(),
                )
            ],
            [
                InlineKeyboardButton(
                    text="❌ Bekor qilish", callback_data=BroadcastAction(action="cancel", token=token).pack()
                )
            ],
        ]
    )


@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message) -> None:
    if _pending.pop(message.from_user.id, None):
        await message.answer("❌ E'lon bekor qilindi.")
    else:
        await message.answer("Bekor qilinadigan e'lon yo'q.")


@router.message(Command("groups"))
async def cmd_groups(message: Message, db: Database) -> None:
    groups = await db.list_groups()
    if not groups:
        await message.answer(
            "Hozircha birorta guruh yo'q.\nBotni guruhga qo'shing va admin qiling "
            "(yoki guruhda /register deb yozing)."
        )
        return
    ready = [g for g in groups if g.is_admin and g.approved]
    lines = [f"<b>E'lon boradigan guruhlar: {len(ready)} ta</b>"]
    for i, g in enumerate(ready, 1):
        pin = "" if g.can_pin else " <i>(pin huquqi yo'q)</i>"
        lines.append(f"{i}. {html.escape(g.title)}{pin}")
    not_admin = [g for g in groups if g.approved and not g.is_admin]
    if not_admin:
        lines.append(f"\n<b>⚠️ Bot admin emas ({len(not_admin)} ta) — e'lon bormaydi:</b>")
        lines += [f"• {html.escape(g.title)}" for g in not_admin]
    unapproved = [g for g in groups if not g.approved]
    if unapproved:
        lines.append(f"\n<b>⏳ Tasdiqlanmagan ({len(unapproved)} ta) — e'lon bormaydi:</b>")
        lines += [f"• {html.escape(g.title)}" for g in unapproved]
    text = "\n".join(lines)
    # Telegram limiti 4096 belgi — uzun ro'yxatni bo'lib yuboramiz
    for start in range(0, len(text), 4000):
        await message.answer(text[start : start + 4000])


async def _prepare(message: Message, payload: Payload, bot: Bot, db: Database) -> None:
    targets = await db.list_groups(only_targets=True)
    if not targets:
        await message.answer(
            "⚠️ E'lon yuboriladigan guruh yo'q. Botni guruhlarga qo'shib admin qiling, so'ng /groups ni tekshiring."
        )
        return

    token = secrets.token_urlsafe(6)
    _pending[message.from_user.id] = Pending(token=token, payload=payload)

    await message.answer("👇 <b>Guruhlarda shunday ko'rinadi:</b>")
    await send_payload(bot, message.chat.id, payload)
    note = "" if payload.has_signature else "\n<i>(Bu turdagi xabarga imzo qo'shib bo'lmaydi.)</i>"
    await message.answer(
        f"Ushbu e'lon <b>{len(targets)} ta</b> guruhga yuborilsinmi?{note}",
        reply_markup=_confirm_kb(token, len(targets)),
    )


@router.message(F.media_group_id)
async def on_album_part(message: Message, bot: Bot, db: Database, config: Config) -> None:
    key = (message.chat.id, message.media_group_id)
    first = key not in _albums
    _albums.setdefault(key, []).append(message)
    if not first:
        return
    await asyncio.sleep(ALBUM_WAIT_SECONDS)
    parts = _albums.pop(key, [])
    try:
        payload = build_album_payload(parts, _signature(config, message))
    except ContentError as e:
        await message.answer(f"⚠️ {e}")
        return
    await _prepare(message, payload, bot, db)


@router.message(~F.text.startswith("/"))
async def on_announcement(message: Message, bot: Bot, db: Database, config: Config) -> None:
    try:
        payload = build_payload(message, _signature(config, message))
    except ContentError as e:
        await message.answer(f"⚠️ {e}")
        return
    await _prepare(message, payload, bot, db)


@router.message()
async def on_unknown_command(message: Message) -> None:
    await message.answer("Noma'lum buyruq. /help ni ko'ring.")


def _report(result: BroadcastResult) -> str:
    text = f"📬 <b>E'lon yuborildi</b>\n✅ Muvaffaqiyatli: {result.sent} / {result.total}"
    if result.failures:
        text += f"\n❌ Xato: {len(result.failures)}"
        for f in result.failures[:30]:
            text += f"\n• {html.escape(f.title)} — {html.escape(f.reason)}"
        if len(result.failures) > 30:
            text += f"\n… va yana {len(result.failures) - 30} ta"
    return text


@router.callback_query(BroadcastAction.filter())
async def on_broadcast_action(query: CallbackQuery, callback_data: BroadcastAction, bot: Bot, db: Database) -> None:
    admin_id = query.from_user.id
    pending = _pending.get(admin_id)
    if not pending or pending.token != callback_data.token:
        await query.answer("Bu e'lon eskirgan yoki allaqachon yuborilgan.", show_alert=True)
        if query.message:
            await query.message.edit_reply_markup(reply_markup=None)
        return

    _pending.pop(admin_id, None)  # ikki marta bosilsa ikki marta ketmasin

    if callback_data.action == "cancel":
        await query.answer("Bekor qilindi")
        if query.message:
            await query.message.edit_text("❌ E'lon bekor qilindi.")
        return

    await query.answer("Yuborilmoqda…")
    targets = await db.list_groups(only_targets=True)
    status = query.message
    if status:
        await status.edit_text(f"⏳ Yuborilmoqda: 0 / {len(targets)}")

    async def progress(done: int, total: int) -> None:
        if status:
            await status.edit_text(f"⏳ Yuborilmoqda: {done} / {total}")

    result = await run_broadcast(bot, db, pending.payload, admin_id, targets, progress)
    log.info("Broadcast #%s: %s/%s yuborildi", result.broadcast_id, result.sent, result.total)
    if status:
        await status.edit_text(_report(result))
    else:
        await bot.send_message(admin_id, _report(result))


# ---------- admin bo'lmaganlar ----------

public = Router(name="public")
public.message.filter(F.chat.type == ChatType.PRIVATE)


@public.message()
async def not_admin(message: Message) -> None:
    uid = message.from_user.id if message.from_user else "?"
    await message.answer(
        "Bu bot faqat IT Line maktabi administratorlari uchun.\n"
        f"Sizning Telegram ID: <code>{uid}</code>"
    )
