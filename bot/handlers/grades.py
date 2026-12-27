"""Ota-ona farzandining baholari va davomatini istalgan paytda ko'radi: /baholar yoki «📊 Baholar».

Matnni platforma tayyorlaydi (faqat shu Telegram ulangan farzandlar uchun), bot uni tugmalar bilan ko'rsatadi.
Bitta xabar yangilanib turadi — chat to'lib ketmaydi.
"""
import logging
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import platform
from bot.keyboards import GRADES_BUTTON

log = logging.getLogger(__name__)

VIEWS = {"week": "📊 Hafta", "term": "📈 Chorak", "attendance": "📅 Davomat"}
FAILED = "Hozir ma'lumotni olib bo'lmadi. Birozdan keyin qayta urinib ko'ring."

router = Router(name="grades")
router.message.filter(F.chat.type == "private")


def _button(text: str, *parts) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=":".join(["g", *map(str, parts)]))


def _render(data: dict) -> tuple[str, InlineKeyboardMarkup | None]:
    if not data["ok"]:
        return escape(data["message"]), None
    if data["student"] is None:
        rows = [[_button(f"{c['name']} ({c['class_name'] or '—'})", c["id"], "week")] for c in data["children"]]
        return "Farzandingizni tanlang:", InlineKeyboardMarkup(inline_keyboard=rows)
    sid, view = data["student"], data["view"]
    rows = []
    paging = [_button(text, sid, "week", data[key]) for key, text in
              (("prev", "◀️ Oldingi hafta"), ("next", "Keyingi hafta ▶️")) if data.get(key)]
    if paging:
        rows.append(paging)
    rows.append([_button(f"· {label} ·" if key == view else label, sid, key) for key, label in VIEWS.items()])
    if len(data["children"]) > 1:
        rows.append([_button("👧👦 Boshqa farzandim", "pick")])
    return data["text"], InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("baholar"))
@router.message(F.text == GRADES_BUTTON)
async def show(message: Message) -> None:
    try:
        text, kb = _render(await platform.child(message.from_user.id))
    except platform.PlatformError as e:
        log.warning("Baholarni olib bo'lmadi: %s", e)
        text, kb = FAILED, None
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("g:"))
async def turn(cb: CallbackQuery) -> None:
    parts = cb.data.split(":")[1:]
    student, view, week = (*parts, "", "")[:3] if parts[0] != "pick" else ("", "", "")
    try:
        text, kb = _render(await platform.child(cb.from_user.id, student, view, week))
    except platform.PlatformError as e:
        log.warning("Baholarni olib bo'lmadi: %s", e)
        await cb.answer(FAILED, show_alert=True)
        return
    await cb.answer()
    try:
        await cb.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):  # o'sha tugma qayta bosildi — o'zgarish yo'q
            raise
