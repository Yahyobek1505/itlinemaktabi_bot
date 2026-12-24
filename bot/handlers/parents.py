"""Ota-ona jarayoni: qoidalar bilan tanishish → ma'lumotlar → tasdiq (yozma / ovozli / telefon).

Joriy qadam bazada (Parent.step) saqlanadi, bot qayta ishga tushsa ham ota-ona to'xtagan joyidan
davom etadi.
"""
import logging
import re
from html import escape
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from sqlalchemy import delete

from bot import cards, consents, platform
from bot import rules as rules_mod
from bot.config import is_admin, parent_test_mode, settings
from bot.state import save_test_mode
from bot.db import Session
from bot.filters import ParentMode
from bot.models import Child, Consent, Parent

log = logging.getLogger(__name__)

MIN_VOICE_SECONDS = 5

router = Router(name="parents")
router.message.filter(F.chat.type == "private", ParentMode())
router.callback_query.filter(ParentMode())

INTRO = (
    "Assalomu alaykum! 👋\n"
    "Bu — <b>ITLINE Maktabi</b>ning rasmiy boti.\n\n"
    "Farzandingiz maktabimizda o'qiyotgani uchun maktabning ichki tartib-intizom qoidalari "
    "bilan tanishib, roziligingizni bildirishingiz kerak. Bu 3–5 daqiqa vaqt oladi:\n\n"
    "1️⃣ Qoidalarni o'qing\n"
    "2️⃣ Ma'lumotlaringizni kiriting\n"
    "3️⃣ Roziligingizni tasdiqlang"
)


def _kb(*rows: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=data) for text, data in row] for row in rows
    ])


def _read_kb(has_text: bool) -> InlineKeyboardMarkup:
    rows = []
    if has_text:
        rows.append([("📄 Qoidalarni shu yerda o'qish", "p:text")])
    rows.append([("✅ Tanishib chiqdim", "p:read")])
    return _kb(*rows)


PHONE_KB = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📱 Raqamimni yuborish", request_contact=True)]],
    resize_keyboard=True,
    one_time_keyboard=True,
)


def _classes_kb() -> ReplyKeyboardMarkup | None:
    names = platform.cached_classes()  # platformadan (bo'lmasa .env dagi CLASSES)
    if not names:
        return None
    rows, row = [], []
    for name in names:
        row.append(KeyboardButton(text=name))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, one_time_keyboard=True)


# --- Tekshiruvlar

NAME_RE = re.compile(r"^[^\d@#$%&*+=<>/\\|{}\[\]~^_]+$")


def valid_name(text: str) -> str | None:
    text = " ".join(text.split())
    words = text.split()
    if not (2 <= len(words) <= 6) or not (5 <= len(text) <= 100) or not NAME_RE.match(text):
        return None
    return text


CLASS_RE = re.compile(r"^(\d{1,2})\s*[-–\s]?\s*([A-Za-zА-Яа-яЁёʻʼ'‘’]{0,3})$")


def valid_class(text: str) -> str | None:
    text = text.strip()
    names = platform.cached_classes()
    if names:
        for name in names:
            if name.lower() == text.lower():
                return name
    m = CLASS_RE.match(text)
    if m:
        number, letter = m.groups()
        return f"{number}-{letter.upper()}" if letter else number
    return text if 1 <= len(text) <= 16 else None


def normalize_phone(raw: str) -> str | None:
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 9:
        digits = "998" + digits
    if not (11 <= len(digits) <= 15):
        return None
    return "+" + digits


# --- Har bir qadam uchun savol


async def send_rules(bot: Bot, chat_id: int, rules) -> None:
    await bot.send_message(chat_id, INTRO)
    await bot.send_document(
        chat_id, rules.file_id,
        caption="📎 Maktabning ichki tartib-intizom qoidalari",
    )
    await bot.send_message(
        chat_id,
        "Qoidalarni diqqat bilan o'qib chiqing, so'ng «✅ Tanishib chiqdim» tugmasini bosing.",
        reply_markup=_read_kb(bool(rules.text)),
    )


def _children_list(parent: Parent) -> str:
    return "\n".join(
        f"• {escape(c.full_name, quote=False)} — {escape(c.class_name, quote=False)}" for c in parent.children
    )


def kids_view(parent: Parent) -> tuple[str, InlineKeyboardMarkup]:
    """Platforma topgan farzandlar: ota-ona tasdiqlaydi yoki «farzandim emas» deb birma-bir olib tashlaydi."""
    text = (
        "👨‍👩‍👧 Maktab ro'yxatida sizga biriktirilgan farzandlar:\n"
        f"{_children_list(parent)}\n\n"
        "Shular sizning farzandlaringizmi?\n"
        "Farzandingiz bo'lmaganini «✖️» tugmasi bilan ro'yxatdan olib tashlang."
    )
    rows = [[(f"✖️ {c.full_name} ({c.class_name}) — farzandim emas", f"p:kids:rm:{c.id}")] for c in parent.children]
    rows += [[("✅ Ha, hammasi to'g'ri", "p:kids:ok")], [("➕ Yana farzandim bor", "p:kids:more")]]
    return text, _kb(*rows)


async def method_prompt(bot: Bot, chat_id: int, parent: Parent) -> None:
    await bot.send_message(
        chat_id,
        "Oxirgi qadam — roziligingizni tasdiqlash. Tasdiq matni:\n\n"
        f"<i>«{escape(consents.statement(parent))}»</i>\n\n"
        "Qaysi usulda tasdiqlaysiz?",
        reply_markup=_kb(
            [("✍️ Yozma: ism-familiyamni yozaman", "p:m:text")],
            [("🎙 Ovozli xabar yuboraman", "p:m:voice")],
            [("📞 Administratorga qo'ng'iroq qilaman", "p:m:phone")],
        ),
    )


async def prompt(bot: Bot, chat_id: int, parent: Parent) -> None:
    """Ota-onaga joriy qadamdagi savolni (qayta) beradi."""
    step = parent.step
    if step == "read":
        rules = await rules_mod.current()
        await bot.send_message(
            chat_id, "Qoidalarni o'qib chiqqach, «✅ Tanishib chiqdim» tugmasini bosing.",
            reply_markup=_read_kb(bool(rules and rules.text)),
        )
    elif step == "name":
        await bot.send_message(
            chat_id,
            "Ota-ona (qonuniy vakil) <b>familiyasi, ismi va otasining ismini</b> yozing.\n"
            "Masalan: <i>Valiyev Ali Karimovich</i>",
            reply_markup=ReplyKeyboardRemove(),
        )
    elif step == "phone":
        if platform.enabled():
            text = ("Pastdagi «📱 Raqamimni yuborish» tugmasini bosing — maktab ro'yxatidan sizga "
                    "biriktirilgan farzandlaringizni o'zim topib beraman.")
        else:
            text = ("Telefon raqamingizni yuboring — pastdagi «📱 Raqamimni yuborish» tugmasini bosing "
                    "yoki raqamni yozing (masalan: +998 90 123 45 67).")
        await bot.send_message(chat_id, text, reply_markup=PHONE_KB)
    elif step == "child_name":
        await bot.send_message(
            chat_id,
            "Farzandingizning <b>familiyasi va ismini</b> yozing.\nMasalan: <i>Valiyev Sardor</i>",
            reply_markup=ReplyKeyboardRemove(),
        )
    elif step == "kids":
        text, kb = kids_view(parent)
        await bot.send_message(chat_id, text, reply_markup=kb)
    elif step == "child_class":
        await platform.classes()  # eskirgan bo'lsa platformadan yangilanadi
        kb = _classes_kb()
        text = (f"<b>{escape(parent.pending_child or '')}</b> qaysi sinfda o'qiydi?")
        text += " Pastdan tanlang." if kb else "\nMasalan: <i>5-A</i>"
        await bot.send_message(chat_id, text, reply_markup=kb or ReplyKeyboardRemove())
    elif step == "more":
        await bot.send_message(
            chat_id,
            f"Farzand(lar)ingiz:\n{_children_list(parent)}\n\n"
            "Maktabimizda yana farzandingiz o'qiydimi?",
            reply_markup=_kb([("➕ Yana farzand qo'shish", "p:more")],
                             [("➡️ Davom etish", "p:next")]),
        )
    elif step == "method":
        await method_prompt(bot, chat_id, parent)
    elif step == "text":
        await bot.send_message(
            chat_id,
            "Tasdiqlash uchun «Roziman» so'zi va familiya-ismingizni yozib yuboring.\n"
            f"Masalan: <i>Roziman, {escape(parent.full_name or '')}</i>",
            reply_markup=_kb([("↩️ Boshqa usul", "p:change")]),
        )
    elif step == "voice":
        await bot.send_message(
            chat_id,
            "🎙 Quyidagi matnni o'z ovozingiz bilan o'qib, <b>ovozli xabar</b> yuboring "
            "(mikrofon tugmasini bosib turing):\n\n"
            f"<i>«{escape(consents.statement(parent))}»</i>",
            reply_markup=_kb([("↩️ Boshqa usul", "p:change")]),
        )
    elif step in ("phone_wait", "done"):
        await show_status(bot, chat_id, parent.user_id)


async def show_status(bot: Bot, chat_id: int, user_id: int) -> bool:
    """Tasdiq bor bo'lsa holatini ko'rsatadi va True qaytaradi."""
    last = await consents.last_consent(user_id)
    if last is None or last.status == "rejected":
        return False
    if last.status == "confirmed":
        await bot.send_message(
            chat_id,
            f"✅ Siz qoidalarga roziligingizni {cards.fmt_time(last.created_at)} da tasdiqlagansiz "
            f"({cards.METHODS.get(last.method, last.method).split(' ', 1)[-1].lower()}).\n"
            "Rahmat! Maktab e'lonlari shu bot orqali keladi.",
            reply_markup=ReplyKeyboardRemove(),
        )
    else:
        await bot.send_message(chat_id, _phone_wait_text(), reply_markup=_kb(
            [("↩️ Boshqa usulni tanlash", "p:change")]))
    return True


def _phone_wait_text() -> str:
    phone = escape(settings.admin_phone) if settings.admin_phone else "maktab administratori"
    return (
        f"📞 Iltimos, administratorga qo'ng'iroq qiling: <b>{phone}</b>\n\n"
        "Suhbatda qoidalar bilan tanishib chiqqaningizni va intizomiy choralarga roziligingizni "
        "ayting. Administrator tasdig'ingizni tizimga kiritgach, sizga shu yerda xabar keladi."
    )


# --- Buyruqlar


@router.message(Command("id"))
async def cmd_id(message: Message) -> None:
    await message.answer(f"Sizning Telegram ID'ingiz: <code>{message.from_user.id}</code>")


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    uid = message.from_user.id
    if uid in parent_test_mode:
        parent_test_mode.discard(uid)
        await save_test_mode()
        await message.answer("🛠 Admin rejimiga qaytdingiz.", reply_markup=ReplyKeyboardRemove())


@router.message(Command("reset"))
async def cmd_reset(message: Message) -> None:
    """Faqat sinov rejimidagi admin uchun: o'z ota-ona ma'lumotlarini o'chiradi."""
    uid = message.from_user.id
    if uid not in parent_test_mode:
        return
    async with Session() as session:
        await session.execute(delete(Consent).where(Consent.parent_id == uid))
        await session.execute(delete(Child).where(Child.parent_id == uid))
        await session.execute(delete(Parent).where(Parent.user_id == uid))
        await session.commit()
    platform.sync_soon()  # platformaga yuborilgan sinov tasdiqlari u yerda ham bekor qilinadi
    await message.answer("🧹 Sinov ma'lumotlaringiz o'chirildi. /start bilan qaytadan boshlang.")


@router.message(CommandStart())
async def cmd_start(message: Message, bot: Bot) -> None:
    user = message.from_user
    parent = await consents.get_or_create(user.id, user.username)
    if await show_status(bot, message.chat.id, user.id):
        return
    rules = await rules_mod.current()
    if rules is None:
        await message.answer(
            "Assalomu alaykum! Bu ITLINE Maktabining rasmiy boti.\n"
            "Hozircha qoidalar hujjati yuklanmagan, iltimos keyinroq qayta urinib ko'ring."
        )
        if is_admin(user.id):
            await message.answer("ℹ️ Admin: avval /admin bilan qaytib, /setrules orqali qoidalarni yuklang.")
        return
    if parent.step == "name":
        # Ro'yxatdan o'tishning boshi (qoidalar o'qilgan yoki tasdig'i bekor qilingan) — ism-familiya
        await prompt(bot, message.chat.id, parent)
        return
    if parent.step not in ("read", "done", "phone_wait"):
        # Yarim yo'lda qolgan — davom ettiramiz
        await message.answer("Davom etamiz 👇")
        await prompt(bot, message.chat.id, parent)
        return
    await consents.update(user.id, step="read")
    await send_rules(bot, message.chat.id, rules)


# --- Tugmalar


@router.callback_query(F.data == "p:text")
async def cb_read_text(cb: CallbackQuery, bot: Bot) -> None:
    await cb.answer()
    rules = await rules_mod.current()
    if not rules or not rules.text:
        return
    parts = rules_mod.split_parts(rules.text)
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        await bot.send_message(cb.from_user.id, part,
                               reply_markup=_read_kb(False) if last else None)


@router.callback_query(F.data == "p:read")
async def cb_read_done(cb: CallbackQuery, bot: Bot) -> None:
    parent = await consents.get_parent(cb.from_user.id)
    if parent is None or parent.step != "read":
        await cb.answer()
        if parent is not None:
            await prompt(bot, cb.from_user.id, parent)
        return
    await cb.answer("Rahmat!")
    await consents.reset_children(parent.user_id)
    parent = await consents.update(parent.user_id, step="name")
    await prompt(bot, cb.from_user.id, parent)


@router.callback_query(F.data.in_({"p:more", "p:next"}))
async def cb_more(cb: CallbackQuery, bot: Bot) -> None:
    await cb.answer()
    parent = await consents.get_parent(cb.from_user.id)
    if parent is None or parent.step != "more":
        if parent is not None:
            await prompt(bot, cb.from_user.id, parent)
        return
    step = "child_name" if cb.data == "p:more" else "method"
    parent = await consents.update(parent.user_id, step=step)
    await prompt(bot, cb.from_user.id, parent)


@router.callback_query(F.data.startswith("p:kids:"))
async def cb_kids(cb: CallbackQuery, bot: Bot) -> None:
    """Platformadan topilgan farzandlar ro'yxatiga javob."""
    await cb.answer()
    parent = await consents.get_parent(cb.from_user.id)
    if parent is None or parent.step != "kids":
        if parent is not None:
            await prompt(bot, cb.from_user.id, parent)
        return
    parts = cb.data.split(":")  # p:kids:ok | p:kids:more | p:kids:no | p:kids:rm:<child_id>
    answer = parts[2]
    if answer == "rm" and len(parts) == 4 and parts[3].isdigit():
        parent = await consents.remove_child(parent.user_id, int(parts[3]))
        if parent.children:
            text, kb = kids_view(parent)
            try:
                await cb.message.edit_text(text, reply_markup=kb)
            except TelegramBadRequest:
                await bot.send_message(cb.from_user.id, text, reply_markup=kb)
            return
        await consents.reset_children(parent.user_id)
        parent = await consents.update(parent.user_id, step="child_name")
        await bot.send_message(cb.from_user.id, "Ro'yxat bo'shadi. Farzandingiz ma'lumotlarini o'zingiz kiriting.")
    elif answer == "ok":
        parent = await consents.update(parent.user_id, step="method")
    elif answer == "more":
        parent = await consents.update(parent.user_id, step="child_name")
    else:  # eski xabardagi «Noto'g'ri, o'zim yozaman»
        await consents.reset_children(parent.user_id)
        parent = await consents.update(parent.user_id, step="child_name")
    try:
        await cb.message.edit_reply_markup(reply_markup=None)  # eski tugmalar qayta bosilmasin
    except TelegramBadRequest:
        pass
    await prompt(bot, cb.from_user.id, parent)


@router.callback_query(F.data == "p:manual")
async def cb_manual(cb: CallbackQuery, bot: Bot) -> None:
    """Raqamini qo'lda yozgan ota-ona tugmani bosmay, farzandlarini o'zi kiritishni tanladi."""
    await cb.answer()
    parent = await consents.get_parent(cb.from_user.id)
    if parent is None or parent.step != "phone" or not parent.phone:
        if parent is not None:
            await prompt(bot, cb.from_user.id, parent)
        return
    parent = await consents.update(parent.user_id, step="child_name")
    await bot.send_message(cb.from_user.id, "Rahmat! ✅", reply_markup=ReplyKeyboardRemove())
    await prompt(bot, cb.from_user.id, parent)


@router.callback_query(F.data.startswith("p:m:"))
async def cb_method(cb: CallbackQuery, bot: Bot) -> None:
    await cb.answer()
    parent = await consents.get_parent(cb.from_user.id)
    if parent is None or parent.step not in ("method", "text", "voice"):
        if parent is not None:
            await prompt(bot, cb.from_user.id, parent)
        return
    method = cb.data.rsplit(":", 1)[-1]
    if method == "phone":
        rules = await rules_mod.current()
        consent = await consents.create_consent(parent, rules.version if rules else 0, "phone", "pending")
        await bot.send_message(cb.from_user.id, _phone_wait_text(),
                               reply_markup=_kb([("↩️ Boshqa usulni tanlash", "p:change")]))
        await cards.send_card(bot, consent)
        return
    parent = await consents.update(parent.user_id, step=method)
    await prompt(bot, cb.from_user.id, parent)


@router.callback_query(F.data == "p:change")
async def cb_change(cb: CallbackQuery, bot: Bot) -> None:
    await cb.answer()
    parent = await consents.get_parent(cb.from_user.id)
    if parent is None:
        return
    last = await consents.last_consent(parent.user_id)
    if last and last.status == "confirmed":
        await show_status(bot, cb.from_user.id, parent.user_id)
        return
    await consents.cancel_pending(parent.user_id)
    parent = await consents.get_parent(parent.user_id)
    await prompt(bot, cb.from_user.id, parent)


# --- Xabarlar


@router.message(F.contact)
async def on_contact(message: Message, bot: Bot) -> None:
    parent = await consents.get_parent(message.from_user.id)
    if parent is None or parent.step != "phone":
        return await _reprompt(message, bot, parent)
    if message.contact.user_id and message.contact.user_id != message.from_user.id:
        await message.answer("Iltimos, o'zingizning raqamingizni yuboring.", reply_markup=PHONE_KB)
        return
    phone = normalize_phone(message.contact.phone_number) or message.contact.phone_number
    await message.answer("Rahmat! ✅", reply_markup=ReplyKeyboardRemove())
    # Farzandlarni maktab ro'yxatidan faqat Telegram tasdiqlagan o'z raqami bo'yicha qidiramiz:
    # qo'lda yozilgan raqam bilan boshqa oilaning farzandlari ko'rinib qolmasligi uchun.
    kids = await platform.lookup(phone) if message.contact.user_id == message.from_user.id else []
    if kids:
        await consents.set_children(parent.user_id, [(k["full_name"], k["class_name"]) for k in kids], step="kids")
        parent = await consents.update(parent.user_id, phone=phone, phone_verified=True, kids_from_platform=True)
    else:
        parent = await consents.update(parent.user_id, phone=phone, step="child_name",
                                       phone_verified=message.contact.user_id == message.from_user.id)
        if platform.enabled():
            await message.answer("Raqamingizga biriktirilgan farzand maktab ro'yxatida topilmadi. "
                                 "Farzandingiz ma'lumotlarini o'zingiz kiriting.")
    await prompt(bot, message.chat.id, parent)


@router.message(F.voice)
async def on_voice(message: Message, bot: Bot) -> None:
    parent = await consents.get_parent(message.from_user.id)
    if parent is None or parent.step != "voice":
        return await _reprompt(message, bot, parent)
    voice = message.voice
    if voice.duration < MIN_VOICE_SECONDS:
        await message.answer(
            f"Ovozli xabar juda qisqa ({voice.duration} soniya). "
            "Iltimos, tasdiq matnini to'liq o'qib, qaytadan yuboring."
        )
        return
    rules = await rules_mod.current()
    consent = await consents.create_consent(
        parent, rules.version if rules else 0, "voice", "confirmed",
        voice_file_id=voice.file_id, voice_duration=voice.duration,
    )
    # Dalil sifatida serverga ham saqlaymiz (Telegram'dagi nusxaga bog'liq bo'lmaslik uchun).
    # Serverless (Vercel) rejimida doimiy disk yo'q: ovoz Telegram'da file_id bo'yicha saqlanadi
    # va tasdiq kartochkasi bilan adminlarga ham yuboriladi.
    if not settings.serverless:
        try:
            folder = Path(settings.voice_dir)
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"tasdiq-{consent.id}-{parent.user_id}.ogg"
            await bot.download(voice, destination=path)
            await consents.set_voice_path(consent.id, str(path))
        except Exception:
            log.exception("Ovozli xabarni saqlab bo'lmadi (tasdiq #%s)", consent.id)
    await _confirmed(message, bot, consent)


@router.message(F.text)
async def on_text(message: Message, bot: Bot) -> None:
    uid = message.from_user.id
    parent = await consents.get_parent(uid)
    text = message.text.strip()
    if parent is None or text.startswith("/"):
        return await _reprompt(message, bot, parent)

    if parent.step == "name":
        name = valid_name(text)
        if name is None:
            await message.answer(
                "Iltimos, familiya, ism va otangizning ismini to'liq yozing.\n"
                "Masalan: <i>Valiyev Ali Karimovich</i>"
            )
            return
        parent = await consents.update(uid, full_name=name, step="phone")
        await prompt(bot, message.chat.id, parent)

    elif parent.step == "phone":
        phone = normalize_phone(text)
        if phone is None:
            await message.answer("Raqam noto'g'ri. Masalan: +998 90 123 45 67", reply_markup=PHONE_KB)
            return
        if platform.enabled():
            # Yozilgan raqamga ishonib farzand qidirilmaydi — tugma orqali yuborishni taklif qilamiz
            await consents.update(uid, phone=phone, phone_verified=False)
            await message.answer(
                "Farzandlaringizni maktab ro'yxatidan avtomatik topishim uchun raqamni pastdagi "
                "«📱 Raqamimni yuborish» tugmasi bilan yuboring.",
                reply_markup=PHONE_KB,
            )
            await message.answer("Yoki farzandlaringizni o'zingiz kiriting:",
                                 reply_markup=_kb([("✍️ Farzandlarimni o'zim yozaman", "p:manual")]))
            return
        parent = await consents.update(uid, phone=phone, step="child_name", phone_verified=False)
        await message.answer("Rahmat! ✅", reply_markup=ReplyKeyboardRemove())
        await prompt(bot, message.chat.id, parent)

    elif parent.step == "child_name":
        name = valid_name(text)
        if name is None:
            await message.answer("Iltimos, farzandingizning familiyasi va ismini yozing.\n"
                                 "Masalan: <i>Valiyev Sardor</i>")
            return
        parent = await consents.update(uid, pending_child=name, step="child_class")
        await prompt(bot, message.chat.id, parent)

    elif parent.step == "child_class":
        class_name = valid_class(text)
        if class_name is None:
            await message.answer("Sinfni to'g'ri yozing. Masalan: <i>5-A</i>")
            return
        parent = await consents.add_child(uid, parent.pending_child or "", class_name)
        await message.answer("Qo'shildi ✅", reply_markup=ReplyKeyboardRemove())
        await prompt(bot, message.chat.id, parent)

    elif parent.step == "text":
        if not consents.text_confirms(parent, text):
            await message.answer(
                "Tasdiq qabul qilinmadi: xabarda «Roziman» so'zi va ro'yxatdan o'tgan "
                f"ismingiz (<b>{escape(parent.full_name or '')}</b>) bo'lishi kerak.\n"
                f"Masalan: <i>Roziman, {escape(parent.full_name or '')}</i>"
            )
            return
        rules = await rules_mod.current()
        consent = await consents.create_consent(
            parent, rules.version if rules else 0, "text", "confirmed", text_value=text[:1000],
        )
        await _confirmed(message, bot, consent)

    else:
        await _reprompt(message, bot, parent)


@router.message()
async def on_other(message: Message, bot: Bot) -> None:
    parent = await consents.get_parent(message.from_user.id)
    await _reprompt(message, bot, parent)


async def _reprompt(message: Message, bot: Bot, parent: Parent | None) -> None:
    if parent is None:
        await message.answer("Boshlash uchun /start bosing.")
        return
    await prompt(bot, message.chat.id, parent)


async def _confirmed(message: Message, bot: Bot, consent: Consent) -> None:
    await message.answer(
        "✅ Rahmat! Roziligingiz qabul qilindi.\n"
        "Maktab e'lonlari va xabarlari shu bot orqali keladi.",
        reply_markup=ReplyKeyboardRemove(),
    )
    await cards.send_card(bot, consent)
    platform.sync_soon()
