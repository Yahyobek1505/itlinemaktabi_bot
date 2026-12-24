"""Admin tomoni: qoidalarni yuklash, tasdiq kartochkalari, statistika va Excel hisobot."""
import io
import logging
from datetime import datetime
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from openpyxl import Workbook
from openpyxl.styles import Font

from bot import cards, consents, platform
from bot import rules as rules_mod
from bot.cards import METHODS, STATUSES, card_kb, card_text, fmt_time
from bot.config import parent_test_mode
from bot.state import save_test_mode
from bot.filters import AdminMode, IsAdmin
from bot.handlers.parents import prompt

log = logging.getLogger(__name__)

router = Router(name="consent_admin")
# Kartochka tugmalari Tasdiqlar guruhida ham ishlaydi
router.callback_query.filter(IsAdmin())

private = Router(name="consent_admin_private")
private.message.filter(F.chat.type == "private", AdminMode())
router.include_router(private)


class SetRules(StatesGroup):
    file = State()


# --- Qoidalarni yuklash


@private.message(Command("setrules"))
async def cmd_setrules(message: Message, state: FSMContext) -> None:
    await state.set_state(SetRules.file)
    await message.answer(
        "📎 Qoidalar faylini yuboring: <b>.docx</b> (tavsiya etiladi — bot matnini ham chiqarib, "
        "ota-onalar Telegram'ning o'zida o'qiy oladi) yoki <b>.pdf</b>.\n"
        "Bekor qilish: /cancel"
    )


@private.message(StateFilter(SetRules.file), F.document)
async def on_rules_file(message: Message, state: FSMContext, bot: Bot) -> None:
    doc = message.document
    name = doc.file_name or "qoidalar"
    lower = name.lower()
    if not lower.endswith((".docx", ".pdf")):
        await message.answer("Faqat .docx yoki .pdf fayl qabul qilinadi.")
        return

    text = None
    if lower.endswith(".docx"):
        try:
            data = await bot.download(doc)
            text = rules_mod.docx_to_html(data.read())
        except Exception:
            log.exception("docx'ni o'qib bo'lmadi")
            await message.answer("Faylni o'qib bo'lmadi. Word'da qayta saqlab, yana yuboring.")
            return

    rules = await rules_mod.save(doc.file_id, name, text, message.from_user.id)
    await state.clear()
    info = f"✅ Qoidalar yuklandi (versiya {rules.version}): {escape(name)}"
    if text:
        parts = rules_mod.split_parts(text)
        info += f"\nTelegram matni: {len(text)} belgi, {len(parts)} ta xabar. Birinchi qismi 👇"
        await message.answer(info)
        await message.answer(parts[0])
    else:
        await message.answer(info + "\nPDF uchun ota-onalar faqat faylni ochib o'qiydi.")
    await message.answer("Ota-ona sifatida sinab ko'rish: /otaona")


@private.message(StateFilter(SetRules.file))
async def on_rules_wrong(message: Message, state: FSMContext) -> None:
    if message.text and message.text.startswith("/cancel"):
        await state.clear()
        await message.answer("Bekor qilindi.")
        return
    await message.answer("Qoidalar faylini (.docx yoki .pdf) yuboring yoki /cancel bosing.")


# --- Sinov rejimi


@private.message(Command("otaona"))
async def cmd_parent_mode(message: Message, state: FSMContext) -> None:
    await state.clear()
    parent_test_mode.add(message.from_user.id)
    await save_test_mode()
    await message.answer(
        "👨‍👩‍👧 Ota-ona rejimi yoqildi — bot sizga ota-onaga qanday ko'rinsa, shunday ishlaydi.\n"
        "Boshlash: /start\n"
        "Ma'lumotlaringizni o'chirib, qaytadan sinash: /reset\n"
        "Admin rejimiga qaytish: /admin"
    )


# --- Statistika, kutilayotganlar, Excel


@private.message(Command("stats"))
async def cmd_stats(message: Message) -> None:
    s = await consents.stats()
    lines = [
        "<b>📊 Ota-onalar tasdig'i</b>",
        f"✅ Tasdiqlagan: <b>{s['confirmed']}</b>",
    ]
    for method, count in s["by_method"].items():
        lines.append(f"   {METHODS.get(method, method)}: {count}")
    lines += [
        f"⏳ Telefon orqali kutilmoqda: <b>{s['pending']}</b> (/pending)",
        f"🕓 Boshlab, tugatmaganlar: <b>{s['unfinished']}</b>",
    ]
    if s["by_class"]:
        lines.append("\n<b>Sinflar bo'yicha (tasdiqlangan farzandlar):</b>")
        lines += [f"{escape(name)}: {count}" for name, count in s["by_class"]]
    if platform.enabled():
        left = await platform.pending_count()
        lines.append("\n🔗 Platforma: " + (f"{left} ta tasdiq hali yuborilmagan (avtomatik qayta yuboriladi)"
                                         if left else "hammasi yuborilgan ✅"))
        missing = len(await consents.not_found_on_platform())
        if missing:
            lines.append(f"🔍 Platformada o'quvchiga bog'lanmagan: <b>{missing}</b> (/topilmadi)")
    lines.append("\nTo'liq ro'yxat: /export")
    await message.answer("\n".join(lines))


@private.message(Command("pending"))
async def cmd_pending(message: Message, bot: Bot) -> None:
    items = await consents.pending_consents()
    if not items:
        await message.answer("Telefon orqali tasdiq kutayotgan ota-ona yo'q ✅")
        return
    await message.answer(f"⏳ Kutilmoqda: {len(items)} ta. Qo'ng'iroqdan keyin tugmani bosing 👇")
    for consent in items[:30]:
        await cards.send_card(bot, consent, [message.chat.id])
    if len(items) > 30:
        await message.answer(f"…va yana {len(items) - 30} ta. To'liq ro'yxat: /export")


def _sheet(wb: Workbook, title: str, header: list[str], rows: list[list], first: bool = False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append(row)
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
    ws.freeze_panes = "A2"


@private.message(Command("export"))
async def cmd_export(message: Message) -> None:
    items, unfinished = await consents.export_rows()
    wb = Workbook()
    _sheet(wb, "Tasdiqlar", [
        "№", "Tasdiq ID", "Sana", "Ota-ona F.I.Sh.", "Telefon", "Farzand(lar)", "Usul", "Holat",
        "Ko'rib chiqdi", "Yozgani", "Ovozli xabar (soniya)", "Qoidalar versiyasi",
    ], [
        [i, c.id, fmt_time(c.created_at), c.parent_name, c.phone, c.children_text,
         METHODS.get(c.method, c.method), STATUSES.get(c.status, c.status),
         f"{c.reviewed_by or ''} {fmt_time(c.reviewed_at)}".strip(), c.text_value or "",
         c.voice_duration or "", c.rules_version]
        for i, c in enumerate(items, 1)
    ], first=True)

    # Sinflar bo'yicha: har bir farzand alohida qator
    by_class = []
    seen = set()
    for c in sorted(items, key=lambda c: (c.status != "confirmed", -c.id)):
        if c.parent_id in seen:
            continue
        seen.add(c.parent_id)
        for child in c.parent.children:
            by_class.append([child.class_name, child.full_name, c.parent_name, c.phone,
                             STATUSES.get(c.status, c.status)])
    by_class.sort(key=lambda r: (r[0], r[1]))
    _sheet(wb, "Sinflar bo'yicha", ["Sinf", "Farzand", "Ota-ona", "Telefon", "Holat"], by_class)

    _sheet(wb, "Tugallanmagan", ["Ota-ona", "Telefon", "Telegram", "Qadam", "Boshlagan"], [
        [p.full_name or "", p.phone or "", f"@{p.username}" if p.username else str(p.user_id),
         p.step, fmt_time(p.created_at)]
        for p in unfinished
    ])

    buf = io.BytesIO()
    wb.save(buf)
    name = f"tasdiqlar-{datetime.now():%Y-%m-%d}.xlsx"
    await message.answer_document(
        BufferedInputFile(buf.getvalue(), filename=name),
        caption=f"Tasdiqlar: {len(items)} ta, tugallanmagan: {len(unfinished)} ta.\n"
                "⚠️ Faylda shaxsiy ma'lumotlar bor — tashqariga tarqatmang.",
    )


# --- Kartochka tugmalari


CANCELLED_TEXT = (
    "❌ <b>Tasdig'ingiz bekor qilindi.</b>\n"
    "{reason}"
    "Iltimos, qaytadan ro'yxatdan o'ting: o'zingizning va farzandingizning "
    "<b>familiya va ismini maktabga topshirilgan hujjatlardagidek</b> to'liq yozing, so'ng "
    "roziligingizni qayta tasdiqlang. Telefon raqamingizni «📱 Raqamimni yuborish» tugmasi orqali "
    "yuborsangiz, bot farzandlaringizni maktab ro'yxatidan o'zi topadi."
)
DEFAULT_REASON = (
    "Sabab: ism-familiyalar maktab ro'yxatiga mos kelmadi yoki tasdiq talab qilinganidek berilmadi.\n\n"
)


async def notify_cancelled(bot: Bot, parent_id: int, reason: str = "") -> None:
    """Tasdig'i bekor qilingan ota-onaga xabar va ro'yxatdan o'tishning birinchi savoli (ism-familiya)."""
    reason_text = f"Sabab: {escape(reason, quote=False)}\n\n" if reason else DEFAULT_REASON
    try:
        await bot.send_message(parent_id, CANCELLED_TEXT.format(reason=reason_text))
        parent = await consents.get_parent(parent_id)
        await prompt(bot, parent_id, parent)
    except Exception:
        log.warning("Ota-onaga xabar yuborib bo'lmadi: %s", parent_id)


async def _refresh_card(cb: CallbackQuery, consent) -> None:
    try:
        if cb.message.voice:
            await cb.message.edit_caption(caption=card_text(consent), reply_markup=card_kb(consent))
        else:
            await cb.message.edit_text(card_text(consent), reply_markup=card_kb(consent))
    except TelegramBadRequest:
        pass


async def _already_reviewed(cb: CallbackQuery) -> None:
    await cb.answer("Bu tasdiq allaqachon ko'rib chiqilgan.", show_alert=True)
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest:
        pass


# «c:no» — eski kartochkalardagi «Rad etish» / «Bog'lanib bo'lmadi» tugmalari: endi ular ham to'liq bekor qiladi
@router.callback_query(F.data.startswith("c:re:") | F.data.startswith("c:no:"))
async def on_cancel(cb: CallbackQuery, bot: Bot) -> None:
    consent = await consents.reregister(int(cb.data.split(":")[2]), cb.from_user.full_name)
    if consent is None:
        await _already_reviewed(cb)
        return
    await cb.answer("Bekor qilindi: ota-ona qaytadan ro'yxatdan o'tadi")
    platform.sync_soon()  # platformada ham bekor qilinadi
    await _refresh_card(cb, consent)
    await notify_cancelled(bot, consent.parent_id)


@private.message(Command("topilmadi"))
async def cmd_not_found(message: Message, bot: Bot) -> None:
    items = await consents.not_found_on_platform()
    if not items:
        await message.answer("Platformada topilmagan tasdiq yo'q ✅")
        return
    await message.answer(
        f"🔍 Platformada o'quvchiga bog'lanmagan tasdiqlar: {len(items)} ta.\n"
        "Ma'lumot noto'g'ri bo'lsa — «❌ Tasdiqni bekor qilish» tugmasini bosing. "
        "To'g'ri bo'lsa, platformada «Ko'rib chiqish kerak» bo'limida o'quvchiga bog'lang."
    )
    for consent in items[:30]:
        await cards.send_card(bot, consent, [message.chat.id])
    if len(items) > 30:
        await message.answer(f"…va yana {len(items) - 30} ta.")


@router.callback_query(F.data.startswith("c:ok:"))
async def on_confirm(cb: CallbackQuery, bot: Bot) -> None:
    consent = await consents.review(int(cb.data.split(":")[2]), "confirmed", cb.from_user.full_name)
    if consent is None:
        await _already_reviewed(cb)
        return
    await cb.answer("Saqlandi")
    platform.sync_soon()  # platformadagi checklist yangilanadi
    await _refresh_card(cb, consent)
    try:
        await bot.send_message(
            consent.parent_id,
            "✅ Administrator tasdig'ingizni qabul qildi. Rahmat!\n"
            "Maktab e'lonlari va xabarlari shu bot orqali keladi.",
        )
    except Exception:
        log.warning("Ota-onaga xabar yuborib bo'lmadi: %s", consent.parent_id)
