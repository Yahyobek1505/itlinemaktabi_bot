"""Administrator bilan shaxsiy chat: xabar → ko'rinish → tasdiq → barcha guruhlarga."""
import asyncio
import secrets
from datetime import timedelta, timezone
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import delete, select

from bot import groups
from bot.broadcast import broadcast
from bot.config import settings
from bot.db import Session
from bot.filters import AdminMode
from bot.models import AlbumPart, Broadcast, utcnow
from bot.payload import PayloadError, build_album, build_single, send_payload

TASHKENT = timezone(timedelta(hours=5))
ALBUM_WAIT = 1.5  # albom qismlarini yig'ish uchun kutish (soniya)
PROGRESS_EVERY = 10
REPORT_FAILURES_LIMIT = 20

router = Router(name="admin")
router.message.filter(F.chat.type == "private", AdminMode())
router.callback_query.filter(AdminMode())

HELP = (
    "👋 Assalomu alaykum! Men IT Line Maktabi e'lonlar botiman.\n\n"
    "<b>E'lon yuborish:</b> menga xabar yozing — matn, rasm, video, fayl, audio, "
    "ovozli xabar yoki albom. Men uni qanday ko'rinishda borishini ko'rsataman, "
    "tasdiqlasangiz bot admin bo'lgan barcha guruhlarga yuboraman.\n\n"
    "<b>Buyruqlar:</b>\n"
    "/groups — guruhlar ro'yxati\n"
    "/history — oxirgi e'lonlar\n"
    "/cancel — tayyorlangan e'lonni bekor qilish\n\n"
    "<b>Ota-onalar tasdig'i:</b>\n"
    "/setrules — ichki tartib qoidalarini yuklash (.docx yoki .pdf)\n"
    "/stats — nechta ota-ona tasdiqlagani\n"
    "/pending — telefon orqali tasdiq kutayotganlar\n"
    "/export — Excel hisobot\n"
    "/otaona — botni ota-ona sifatida sinab ko'rish\n\n"
    "<b>Guruh qo'shish:</b> botni guruhga qo'shib, <b>admin</b> qiling. "
    "Bot oldindan turgan guruhda esa /register yozing."
)

# Albom qismlari: media_group_id -> xabarlar
_albums: dict[str, list[Message]] = {}
# Hozir yuborish jarayonida bo'lgan adminlar (ikki marta bosishdan himoya)
_sending: set[int] = set()


def _admin_name(message_or_cb) -> str:
    user = message_or_cb.from_user
    return user.full_name if user else ""


def _confirm_kb(token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Yuborish", callback_data=f"bc:send:{token}"),
        InlineKeyboardButton(text="❌ Bekor qilish", callback_data=f"bc:cancel:{token}"),
    ]])


def _chunks(lines: list[str], limit: int = 3800) -> list[str]:
    parts, current = [], ""
    for line in lines:
        if current and len(current) + len(line) + 1 > limit:
            parts.append(current)
            current = ""
        current = f"{current}\n{line}" if current else line
    if current:
        parts.append(current)
    return parts


@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_start(message: Message) -> None:
    await message.answer(HELP)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Bekor qilindi.")


@router.message(Command("groups"))
async def cmd_groups(message: Message) -> None:
    targets = await groups.target_groups()
    others = await groups.not_admin_groups()
    lines = [f"✅ <b>E'lon boradigan guruhlar: {len(targets)}</b>"]
    lines += [f"{i}. {escape(g.title or str(g.chat_id))}" for i, g in enumerate(targets, 1)]
    if not targets:
        lines.append("Hali yo'q. Botni guruhga qo'shib, admin qiling.")
    if others:
        lines.append("")
        lines.append(f"⚠️ <b>Bot admin emas — e'lon bormaydi: {len(others)}</b>")
        lines += [f"• {escape(g.title or str(g.chat_id))}" for g in others]
    for part in _chunks(lines):
        await message.answer(part)


@router.message(Command("history"))
async def cmd_history(message: Message) -> None:
    async with Session() as session:
        rows = list(await session.scalars(
            select(Broadcast).order_by(Broadcast.id.desc()).limit(10)
        ))
    if not rows:
        await message.answer("Hali e'lon yuborilmagan.")
        return
    lines = ["<b>Oxirgi e'lonlar:</b>"]
    for b in rows:
        when = b.created_at.replace(tzinfo=b.created_at.tzinfo or timezone.utc)
        when = when.astimezone(TASHKENT).strftime("%d.%m %H:%M")
        lines.append(
            f"#{b.id} · {when} · {escape(b.admin_name)} · ✅{b.sent} ❌{b.failed}\n"
            f"   {escape(b.preview)}"
        )
    for part in _chunks(lines):
        await message.answer(part)


@router.message(F.text.startswith("/"))
async def unknown_command(message: Message) -> None:
    await message.answer("Noma'lum buyruq. /help ni ko'ring.")


async def _prepare(message: Message, state: FSMContext, bot: Bot, payload: dict) -> None:
    targets = await groups.target_groups()
    if not targets:
        await message.answer(
            "Hali birorta guruh yo'q. Botni guruhga qo'shib, admin qiling, so'ng qayta yuboring."
        )
        return

    await message.answer("👇 Guruhlarga shu ko'rinishda boradi:")
    try:
        await send_payload(bot, message.chat.id, payload)
    except TelegramBadRequest as e:
        await message.answer(f"Xabarni tayyorlab bo'lmadi: {escape(e.message)}")
        return

    token = secrets.token_hex(4)
    await state.update_data(pending=payload, token=token)
    await message.answer(
        f"Bu e'lon <b>{len(targets)}</b> ta guruhga yuboriladi. Tasdiqlaysizmi?",
        reply_markup=_confirm_kb(token),
    )


async def _album_parts_from_db(message: Message) -> list[Message] | None:
    """Serverless: har albom qismi alohida so'rov. Qismlar bazaga yoziladi; kutishdan keyin eng oxirgi
    qismni olgan so'rov albomni yig'adi, qolganlari jim chiqadi."""
    key = message.media_group_id
    async with Session() as session:
        session.add(AlbumPart(media_group_id=key, message_id=message.message_id,
                              message_json=message.model_dump_json(exclude_none=True)))
        await session.commit()
    await asyncio.sleep(ALBUM_WAIT)
    async with Session() as session:
        rows = list(await session.scalars(
            select(AlbumPart).where(AlbumPart.media_group_id == key).order_by(AlbumPart.message_id)
        ))
        if not rows or rows[-1].message_id != message.message_id:
            return None
        await session.execute(delete(AlbumPart).where(AlbumPart.media_group_id == key))
        # Yig'ilmay qolgan eski qismlarni ham tozalaymiz
        await session.execute(delete(AlbumPart).where(AlbumPart.created_at < utcnow() - timedelta(hours=1)))
        await session.commit()
    return [Message.model_validate_json(r.message_json) for r in rows]


@router.message(F.media_group_id)
async def on_album_part(message: Message, state: FSMContext, bot: Bot) -> None:
    if settings.serverless:
        parts = await _album_parts_from_db(message)
        if parts is None:
            return
        try:
            payload = build_album(parts, _admin_name(message))
        except PayloadError as e:
            await message.answer(str(e))
            return
        await _prepare(message, state, bot, payload)
        return
    key = message.media_group_id
    if key in _albums:
        _albums[key].append(message)
        return
    _albums[key] = [message]
    await asyncio.sleep(ALBUM_WAIT)
    parts = _albums.pop(key, [message])
    try:
        payload = build_album(parts, _admin_name(message))
    except PayloadError as e:
        await message.answer(str(e))
        return
    await _prepare(message, state, bot, payload)


@router.message()
async def on_post(message: Message, state: FSMContext, bot: Bot) -> None:
    try:
        payload = build_single(message, _admin_name(message))
    except PayloadError as e:
        await message.answer(str(e))
        return
    await _prepare(message, state, bot, payload)


async def _pending_for(cb: CallbackQuery, state: FSMContext) -> dict | None:
    token = cb.data.rsplit(":", 1)[-1]
    data = await state.get_data()
    if not data.get("pending") or data.get("token") != token:
        await cb.answer("Bu e'lon eskirgan yoki allaqachon yuborilgan.", show_alert=True)
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest:
            pass
        return None
    return data["pending"]


@router.callback_query(F.data.startswith("bc:cancel:"))
async def on_cancel(cb: CallbackQuery, state: FSMContext) -> None:
    if await _pending_for(cb, state) is None:
        return
    await state.clear()
    await cb.message.edit_text("❌ E'lon bekor qilindi.")
    await cb.answer()


@router.callback_query(F.data.startswith("bc:send:"))
async def on_send(cb: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    admin_id = cb.from_user.id
    if admin_id in _sending:
        await cb.answer("Yuborilmoqda, kuting…")
        return
    payload = await _pending_for(cb, state)
    if payload is None:
        return

    _sending.add(admin_id)
    await state.clear()
    try:
        await cb.answer()
        status = cb.message

        async def progress(done: int, total: int) -> None:
            if done % PROGRESS_EVERY == 0 and done < total:
                try:
                    await status.edit_text(f"⏳ Yuborilmoqda… {done}/{total}")
                except TelegramBadRequest:
                    pass

        await status.edit_text("⏳ Yuborilmoqda…")
        result = await broadcast(bot, payload, admin_id, _admin_name(cb), progress)

        lines = [f"<b>E'lon #{result.broadcast_id}</b>",
                 f"✅ Yuborildi: {result.sent} ta guruh"]
        if result.failures:
            lines.append(f"❌ Yuborilmadi: {len(result.failures)} ta")
            for title, reason in result.failures[:REPORT_FAILURES_LIMIT]:
                lines.append(f"• {escape(title)} — {escape(reason)}")
            hidden = len(result.failures) - REPORT_FAILURES_LIMIT
            if hidden > 0:
                lines.append(f"…va yana {hidden} ta")
        await status.edit_text("\n".join(lines))
    finally:
        _sending.discard(admin_id)
