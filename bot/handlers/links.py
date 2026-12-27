"""Farzandning davomat xabarlariga ulanish: maktab bergan QR-kod (t.me/<bot>?start=o_<kod>).

QR → «Siz kimsiz?» → ism-familiya → «Raqamimni yuborish» → platformada o'quvchiga bog'lanadi. Davomat xabarlarini
platformaning o'zi yuboradi. Adminlar ham (admin rejimidan chiqmasdan) ulana oladi.
Qadamlar xotirada: bot qayta ishga tushsa, ota-ona QR-kodni yana bir marta skanerlaydi.
"""
import logging
from html import escape

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, ReplyKeyboardRemove

from bot import consents, platform
from bot.handlers.parents import PHONE_KB, normalize_phone, valid_name
from bot.keyboards import GRADES_BUTTON, PARENT_MENU

log = logging.getLogger(__name__)

PREFIX = "o_"
RELATIONS = {"father": "👨 Otasiman", "mother": "👩 Onasiman", "guardian": "Vasiyman", "other": "Boshqa yaqini"}
FAILED = "Hozir ulab bo'lmadi. Birozdan keyin QR-kodni qayta skanerlang."

router = Router(name="links")
router.message.filter(F.chat.type == "private")


class Link(StatesGroup):
    relation = State()
    name = State()
    phone = State()


def _relation_kb() -> InlineKeyboardMarkup:
    items = [InlineKeyboardButton(text=text, callback_data=f"l:{key}") for key, text in RELATIONS.items()]
    return InlineKeyboardMarkup(inline_keyboard=[items[:2], items[2:]])


def _is_command(message: Message) -> bool:
    return bool(message.text and (message.text.startswith("/") or message.text == GRADES_BUTTON))


def _not_command(message: Message) -> bool:
    # SkipHandler'dan keyin shu routerdagi qolgan handlerlar eski holat bilan tekshiriladi
    return not _is_command(message)


@router.message(CommandStart(deep_link=True, magic=F.args.startswith(PREFIX)))
async def start_link(message: Message, command: CommandObject, state: FSMContext) -> None:
    await state.clear()
    code = command.args[len(PREFIX):]
    try:
        data = await platform.invite(code, message.from_user.id)
    except platform.PlatformError as e:
        log.warning("QR-kodni tekshirib bo'lmadi: %s", e)
        await message.answer(FAILED)
        return
    if not data["ok"]:
        await message.answer(escape(data["message"]))
        return
    await state.set_state(Link.relation)
    await state.update_data(code=code, known=data["known"])
    await message.answer(
        "Assalomu alaykum! Bu — <b>ITLINE Maktabi</b>ning rasmiy boti.\n\n"
        f"O'quvchi: <b>{escape(data['student']['full_name'])}</b> ({escape(data['student']['class_name'])})\n\n"
        "U maktabga kelmasa yoki kechiksa, sizga shu yerda xabar beramiz. Siz unga kim bo'lasiz?",
        reply_markup=_relation_kb(),
    )


@router.message(StateFilter(Link), _is_command)
async def other_command(message: Message, state: FSMContext) -> None:
    """Boshqa buyruq — ulanish to'xtaydi, buyruq odatdagidek bajariladi."""
    await state.clear()
    raise SkipHandler


@router.message(Command("stop"))
async def cmd_stop(message: Message) -> None:
    try:
        count = await platform.disconnect(message.from_user.id)
    except platform.PlatformError as e:
        log.warning("Xabarlarni o'chirib bo'lmadi: %s", e)
        await message.answer("Hozir bajarib bo'lmadi. Birozdan keyin qayta urinib ko'ring.")
        return
    await message.answer(
        "🔕 Uzildingiz: davomat xabarlari kelmaydi, baholar ham ko'rinmaydi. Qayta ulanish uchun maktab bergan "
        "QR-kodni skanerlang." if count else "Siz farzandingizga ulanmagansiz.",
        reply_markup=ReplyKeyboardRemove(),
    )


@router.callback_query(F.data.startswith("l:"))
async def choose_relation(cb: CallbackQuery, state: FSMContext) -> None:
    await cb.answer()
    relation = cb.data[2:]
    if await state.get_state() != Link.relation.state or relation not in RELATIONS:
        await cb.message.answer("Iltimos, QR-kodni qayta skanerlang.")
        return
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest:
        pass
    data = await state.update_data(relation=relation)
    if data["known"]:
        await _connect(cb.message, state, cb.from_user)
        return
    # Qoidalarni tasdiqlashda ism va raqamini bergan bo'lsa — qayta so'ramaymiz
    parent = await consents.get_parent(cb.from_user.id)
    if parent and parent.full_name and parent.phone and parent.phone_verified:
        await state.update_data(full_name=parent.full_name, phone=parent.phone)
        await _connect(cb.message, state, cb.from_user)
        return
    await state.set_state(Link.name)
    await cb.message.answer("Familiya va ismingizni yozing.\nMasalan: <i>Aliyev Ulug'bek</i>")


@router.message(Link.relation, _not_command)
async def need_button(message: Message) -> None:
    await message.answer("Yuqoridagi tugmalardan birini bosing.", reply_markup=_relation_kb())


@router.message(Link.name, _not_command)
async def got_name(message: Message, state: FSMContext) -> None:
    name = valid_name(message.text or "")
    if not name:
        await message.answer("Familiya va ismingizni to'liq yozing. Masalan: <i>Aliyev Ulug'bek</i>")
        return
    await state.update_data(full_name=name)
    await state.set_state(Link.phone)
    await message.answer("Endi pastdagi tugma bilan telefon raqamingizni yuboring 👇", reply_markup=PHONE_KB)


@router.message(Link.phone, _not_command)
async def got_phone(message: Message, state: FSMContext) -> None:
    contact = message.contact
    if not contact or contact.user_id != message.from_user.id:
        await message.answer("Pastdagi «📱 Raqamimni yuborish» tugmasini bosing. Raqam o'zingizniki bo'lishi kerak.",
                             reply_markup=PHONE_KB)
        return
    await state.update_data(phone=normalize_phone(contact.phone_number) or contact.phone_number)
    await _connect(message, state, message.from_user)


async def _connect(message: Message, state: FSMContext, user) -> None:
    data = await state.get_data()
    await state.clear()
    try:
        result = await platform.connect({
            "code": data["code"], "telegram_id": user.id, "relation": data["relation"],
            "telegram_name": f"@{user.username}" if user.username else user.full_name[:150],
            "full_name": data.get("full_name", ""), "phone": data.get("phone", ""),
        })
    except platform.PlatformError as e:
        log.warning("Ota-onani ulab bo'lmadi: %s", e)
        await message.answer(FAILED, reply_markup=ReplyKeyboardRemove())
        return
    if not result["ok"]:
        await message.answer(escape(result["message"]), reply_markup=ReplyKeyboardRemove())
        return
    student = result["student"]
    text = (f"✅ Ulandingiz: <b>{escape(student['full_name'])}</b> ({escape(student['class_name'])}).\n\n"
            "Farzandingiz maktabga kelmasa yoki kechiksa, shu yerga xabar keladi. Boshqa farzandingiz ham bo'lsa, "
            "uning QR-kodini skanerlang.\n\n📊 Baholar va davomatni istalgan paytda ko'rish: /baholar\nUzilish: /stop")
    last = await consents.last_consent(user.id)
    if last is None or last.status != "confirmed":
        text += "\nMaktab qoidalari bilan tanishib, tasdiqlash: /start"
    await message.answer(text, reply_markup=PARENT_MENU)
