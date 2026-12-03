"""Ota-onalar tasdig'i jarayonining Telegram'siz tekshiruvi: python -m tests.parents_test"""
import asyncio
import io
import os
import tempfile
import zipfile

_tmp = tempfile.mkdtemp()
os.environ.update({
    "BOT_TOKEN": "123456:TEST-token",
    "ADMIN_IDS": "1",
    "SIGNATURE": "📢 Ma'muriyat",
    "DATABASE_URL": f"sqlite+aiosqlite:///{_tmp}/test.db",
    # .env dagi haqiqiy platforma manzili testlarga hech qachon tushmasin
    "PLATFORM_URL": "",
    "PLATFORM_KEY": "",
    "SEND_DELAY": "0",
    "ADMIN_PHONE": "+998 90 111 22 33",
    "CONSENT_CHAT_ID": "-500",
    "VOICE_DIR": f"{_tmp}/voices",
    "CLASSES": "",
})

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
from aiogram.methods import (  # noqa: E402
    EditMessageCaption,
    EditMessageText,
    GetFile,
    SendDocument,
    SendMessage,
    SendVoice,
)
from aiogram.types import (  # noqa: E402
    Contact,
    Document,
    File,
    PhotoSize,
    Voice,
)
from openpyxl import load_workbook  # noqa: E402

from bot import cards, consents, groups  # noqa: E402
from bot.db import Session, init_db  # noqa: E402
from bot.models import Consent, PlatformSync  # noqa: E402
from sqlalchemy import delete as sa_delete  # noqa: E402
from bot.handlers import router  # noqa: E402
from tests.smoke_test import (  # noqa: E402
    ADMIN,
    BOT_USER,
    MockSession,
    User,
    admin_rights,
    bot_status,
    check,
    press,
    private_msg,
)

PARENT = User(id=50, is_bot=False, first_name="Ota", username="ota_ona")
PARENT2 = User(id=51, is_bot=False, first_name="Ona")
PARENT3 = User(id=52, is_bot=False, first_name="Boshqa")
PARENT4 = User(id=53, is_bot=False, first_name="Oila")

DOCX_XML = (
    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
    '<w:p><w:r><w:t>ITLINE MAKTABI</w:t></w:r></w:p>'
    '<w:p><w:r><w:t>INTIZOM QOIDALARI</w:t></w:r></w:p>'
    '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>1. Tamoyillar</w:t></w:r></w:p>'
    '<w:p><w:pPr><w:numPr/></w:pPr><w:r><w:t>Adolatli chora</w:t></w:r></w:p>'
    '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Qoidabuzarlik</w:t></w:r></w:p></w:tc>'
    '<w:tc><w:p><w:r><w:t>Chora</w:t></w:r></w:p></w:tc></w:tr>'
    '<w:tr><w:tc><w:p><w:r><w:t>Kechikish</w:t></w:r></w:p></w:tc>'
    '<w:tc><w:p><w:r><w:t>Ogohlantirish</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
    '<w:p><w:r><w:t>TANISHDIM VA ROZIMAN</w:t></w:r></w:p>'
    '<w:p><w:r><w:t>Imzo uchun joy</w:t></w:r></w:p>'
    '</w:body></w:document>'
)


def make_docx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", DOCX_XML)
    return buf.getvalue()


class Session2(MockSession):
    """Fayl yuklab olishni ham qo'llab-quvvatlaydigan soxta sessiya."""

    def __init__(self) -> None:
        super().__init__()
        self.files = {"rules-docx": make_docx(), "voice-1": b"OggS-fake"}

    async def make_request(self, bot, method, timeout=None):
        if isinstance(method, GetFile):
            self.calls.append(method)
            return File(file_id=method.file_id, file_unique_id="u", file_path=method.file_id)
        if isinstance(method, (SendDocument, SendVoice)):
            self.calls.append(method)
            return self._msg(method.chat_id)
        if isinstance(method, EditMessageCaption):
            self.calls.append(method)
            return self._msg(1)
        return await super().make_request(bot, method, timeout)

    async def stream_content(self, url, headers=None, timeout=30, chunk_size=65536, raise_for_status=True):
        yield self.files[url.rsplit("/", 1)[-1]]


def texts_to(session, chat_id) -> list[str]:
    return [c.text for c in session.of(SendMessage) if c.chat_id == chat_id]


def last_text(session, chat_id) -> str:
    return texts_to(session, chat_id)[-1]


async def say(dp, bot, user, **kwargs):
    await dp.feed_update(bot, private_msg(user, **kwargs))


async def main() -> None:
    await init_db()
    session = Session2()
    bot = Bot("123456:TEST-token", session=session,
              default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    # --- Qoidalar yuklanmagan
    await say(dp, bot, PARENT, text="/start")
    check("yuklanmagan" in last_text(session, 50), "qoidalar bo'lmasa ota-onaga kutish xabari")

    # --- Admin qoidalarni yuklaydi
    await say(dp, bot, ADMIN, text="/setrules")
    await say(dp, bot, ADMIN, document=Document(file_id="rules-docx", file_unique_id="d",
                                                file_name="Qoidalar.docx"))
    out = "\n".join(texts_to(session, 1))
    check("versiya 1" in out, "admin docx yukladi, versiya 1")
    check("<b>1. Tamoyillar</b>" in out and "1. Adolatli chora" in out and "Kechikish" in out,
          "docx matni sarlavha, ro'yxat va jadval bilan chiqarildi")
    check("Imzo uchun joy" not in out, "qog'oz imzo qismi botga kiritilmadi")
    check(not any(c.chat_id < 0 for c in session.of(SendMessage)), "qoidalar fayli e'lon sifatida yuborilmadi")

    # --- Ota-ona: tanishish
    session.calls.clear()
    await say(dp, bot, PARENT, text="/start")
    check(any(c.chat_id == 50 and c.document == "rules-docx" for c in session.of(SendDocument)),
          "ota-onaga qoidalar fayli yuborildi")
    await dp.feed_update(bot, press("p:text", PARENT))
    check("Kechikish" in last_text(session, 50), "qoidalarni Telegram'da matn sifatida o'qish")
    await say(dp, bot, PARENT, text="Ali")
    check("Tanishib chiqdim" in last_text(session, 50), "o'qimasdan yozsa, tugmani bosishni eslatadi")
    await dp.feed_update(bot, press("p:read", PARENT))
    check("familiyasi, ismi" in last_text(session, 50), "o'qigach F.I.Sh. so'raladi")

    # --- Ma'lumotlar
    await say(dp, bot, PARENT, text="Ali")
    check("to'liq yozing" in last_text(session, 50), "bitta so'zli ism qabul qilinmaydi")
    await say(dp, bot, PARENT, text="Valiyev Ali Karimovich")
    check("Telefon" in last_text(session, 50), "keyin telefon so'raladi")
    await say(dp, bot, PARENT, contact=Contact(phone_number="998901234567", first_name="X", user_id=999))
    check("o'zingizning" in last_text(session, 50), "begona kontakt qabul qilinmaydi")
    await say(dp, bot, PARENT, contact=Contact(phone_number="998901234567", first_name="X", user_id=50))
    check("Farzandingizning" in last_text(session, 50), "o'z kontakti qabul qilindi")
    await say(dp, bot, PARENT, text="Valiyev Sardor")
    await say(dp, bot, PARENT, text="5a")
    check("5-A" in last_text(session, 50), "sinf 5a → 5-A ko'rinishiga keltirildi")
    await dp.feed_update(bot, press("p:more", PARENT))
    await say(dp, bot, PARENT, text="Valiyeva Malika")
    await say(dp, bot, PARENT, text="2-B")
    await dp.feed_update(bot, press("p:next", PARENT))
    stmt = last_text(session, 50)
    check("Valiyev Ali Karimovich" in stmt and "Valiyev Sardor (5-A)" in stmt and "Valiyeva Malika (2-B)" in stmt,
          "tasdiq matnida ota-ona va ikkala farzand bor")

    # --- Yozma tasdiq
    await dp.feed_update(bot, press("p:m:text", PARENT))
    await say(dp, bot, PARENT, text="Roziman")
    check("qabul qilinmadi" in last_text(session, 50), "ismsiz «Roziman» qabul qilinmaydi")
    session.calls.clear()
    await say(dp, bot, PARENT, text="Roziman, Valiyev Ali")
    check("qabul qilindi" in last_text(session, 50), "«Roziman, Valiyev Ali» qabul qilindi")
    card = [c for c in session.of(SendMessage) if c.chat_id == -500]
    check(len(card) == 1 and "Yozma" in card[0].text and "+998901234567" in card[0].text,
          "Tasdiqlar guruhiga kartochka tushdi")
    await say(dp, bot, PARENT, text="/start")
    check("tasdiqlagansiz" in last_text(session, 50), "qayta /start — allaqachon tasdiqlagan")

    # --- Ikkinchi ota-ona: ovozli → qisqa → to'g'ri
    for step in (dict(text="/start"),):
        await say(dp, bot, PARENT2, **step)
    await dp.feed_update(bot, press("p:read", PARENT2))
    for text in ("Karimova Nodira", "+998 93 555 44 33", "Karimov Aziz", "7-V"):
        await say(dp, bot, PARENT2, text=text)
    await dp.feed_update(bot, press("p:next", PARENT2))
    await dp.feed_update(bot, press("p:m:voice", PARENT2))
    await say(dp, bot, PARENT2, voice=Voice(file_id="voice-1", file_unique_id="v", duration=2))
    check("juda qisqa" in last_text(session, 51), "2 soniyalik ovozli xabar rad etildi")
    session.calls.clear()
    await say(dp, bot, PARENT2, voice=Voice(file_id="voice-1", file_unique_id="v", duration=14))
    check("qabul qilindi" in last_text(session, 51), "14 soniyalik ovozli xabar qabul qilindi")
    voice_card = [c for c in session.of(SendVoice) if c.chat_id == -500]
    check(len(voice_card) == 1 and "Ovozli" in voice_card[0].caption, "ovozli kartochka guruhga tushdi")
    saved = os.listdir(f"{_tmp}/voices")
    check(len(saved) == 1 and open(f"{_tmp}/voices/{saved[0]}", "rb").read() == b"OggS-fake",
          "ovozli xabar serverga saqlandi")

    # --- Admin ovozli tasdiqni bekor qiladi (eski kartochkadagi «c:no» ham) → ota-ona boshidan ro'yxatdan o'tadi
    consent_id = (await consents.last_consent(51)).id
    session.calls.clear()
    await dp.feed_update(bot, press(f"c:no:{consent_id}", ADMIN))
    edited = [c.caption for c in session.of(EditMessageCaption)] + [c.text for c in session.of(EditMessageText)]
    check(any("Rad etilgan" in t for t in edited), "kartochka «rad etilgan» bo'ldi")
    sent = texts_to(session, 51)
    check(any("Tasdig'ingiz bekor qilindi" in t for t in sent), "ota-onaga bekor qilingani aytildi")
    check("familiyasi, ismi" in sent[-1], "darhol ism-familiya so'raldi")
    session.calls.clear()
    await say(dp, bot, PARENT2, text="/start")
    check("familiyasi, ismi" in last_text(session, 51) and not any("Davom etamiz" in t for t in texts_to(session, 51)),
          "/start — «davom etamiz» emas, ro'yxatdan o'tish boshi")
    for text in ("Karimova Nodira", "+998 93 555 44 33", "Karimov Aziz", "7-V"):
        await say(dp, bot, PARENT2, text=text)
    await dp.feed_update(bot, press("p:next", PARENT2))

    # --- Endi telefon usuli
    await dp.feed_update(bot, press("p:m:phone", PARENT2))
    check("+998 90 111 22 33" in last_text(session, 51), "telefon usulida admin raqami ko'rsatildi")
    check(len(await consents.pending_consents()) == 1, "telefon tasdig'i kutilmoqda holatida")
    await say(dp, bot, PARENT2, text="/start")
    check("qo'ng'iroq qiling" in last_text(session, 51), "kutayotgan ota-ona /start da holatni ko'radi")

    # --- Begona odam kartochka tugmasini bosa olmaydi
    pending_id = (await consents.pending_consents())[0].id
    session.calls.clear()
    await dp.feed_update(bot, press(f"c:ok:{pending_id}", PARENT))
    check(len(await consents.pending_consents()) == 1, "admin bo'lmagan odam tasdiqlay olmaydi")

    # --- Admin /pending va tasdiqlash
    await say(dp, bot, ADMIN, text="/pending")
    check(any("Telefon orqali" in t for t in texts_to(session, 1)), "/pending kartochkani ko'rsatdi")
    await dp.feed_update(bot, press(f"c:ok:{pending_id}", ADMIN))
    check(any("Tasdiqlangan" in c.text and "Ko'rib chiqdi" in c.text for c in session.of(EditMessageText)),
          "kartochkada kim tasdiqlagani yozildi")
    check("Administrator tasdig'ingizni qabul qildi" in last_text(session, 51), "ota-onaga tasdiq xabari bordi")
    await dp.feed_update(bot, press(f"c:ok:{pending_id}", ADMIN))
    check(len([c for c in (await consents.pending_consents())]) == 0, "qayta bosish hech narsani buzmaydi")

    # --- Statistika va Excel
    session.calls.clear()
    await say(dp, bot, ADMIN, text="/stats")
    stats = last_text(session, 1)
    check("Tasdiqlagan: <b>2</b>" in stats and "5-A: 1" in stats and "7-V: 1" in stats, "/stats to'g'ri")
    await say(dp, bot, ADMIN, text="/export")
    docs = [c for c in session.of(SendDocument) if c.chat_id == 1]
    check(len(docs) == 1, "/export Excel fayl yubordi")
    wb = load_workbook(io.BytesIO(docs[0].document.data))
    by_class = list(wb["Sinflar bo'yicha"].iter_rows(values_only=True))[1:]
    check([r[0] for r in by_class] == ["2-B", "5-A", "7-V"], "Excel: sinflar bo'yicha 3 ta farzand")

    # --- Ma'lumot maktab ro'yxatiga mos emas: admin bekor qiladi → ota-ona boshidan ro'yxatdan o'tadi
    await say(dp, bot, PARENT3, text="/start")
    await dp.feed_update(bot, press("p:read", PARENT3))
    for text in ("Noma'lum Odam", "+998 97 000 00 01", "Yo'q Bola", "9-A"):
        await say(dp, bot, PARENT3, text=text)
    await dp.feed_update(bot, press("p:next", PARENT3))
    await dp.feed_update(bot, press("p:m:text", PARENT3))
    await say(dp, bot, PARENT3, text="Roziman, Noma'lum Odam")
    wrong = await consents.last_consent(52)
    check(wrong.status == "confirmed", "uchinchi ota-ona yozma tasdiqladi")
    kb = cards.card_kb(wrong)
    check(any(b.callback_data == f"c:re:{wrong.id}" for row in kb.inline_keyboard for b in row),
          "kartochkada «qayta ro'yxatdan o'tsin» tugmasi bor")

    # Platforma uni o'quvchiga bog'lay olmadi → /topilmadi ro'yxatida chiqadi
    async with Session() as s:
        s.add(PlatformSync(consent_id=wrong.id, sent_status="confirmed", matched=0, needs_review=True))
        await s.commit()
    session.calls.clear()
    await say(dp, bot, ADMIN, text="/stats")
    check("bog'lanmagan" not in last_text(session, 1), "platforma o'chiq — /stats da qator yo'q")
    await say(dp, bot, ADMIN, text="/topilmadi")
    check(any("Odam" in t and "Tasdiq #" in t for t in texts_to(session, 1)), "/topilmadi kartochkani ko'rsatdi")

    session.calls.clear()
    await dp.feed_update(bot, press(f"c:re:{wrong.id}", PARENT))
    check((await consents.last_consent(52)).status == "confirmed", "admin bo'lmagan odam bekor qila olmaydi")
    await dp.feed_update(bot, press(f"c:re:{wrong.id}", ADMIN))
    after = await consents.last_consent(52)
    parent3 = await consents.get_parent(52)
    check(after.status == "rejected" and "qayta ro'yxatdan" in (after.reviewed_by or ""), "tasdiq bekor qilindi")
    check(parent3.step == "name" and parent3.full_name is None and parent3.phone is None
          and not parent3.children, "ota-ona ma'lumotlari tozalandi, ro'yxatdan o'tish boshiga qaytdi")
    sent = texts_to(session, 52)
    check(any("mos kelmadi" in t for t in sent) and "familiyasi, ismi" in sent[-1],
          "ota-onaga sabab aytildi va ism-familiya so'raldi")
    check(not await consents.not_found_on_platform(), "/topilmadi ro'yxatidan chiqdi")
    await dp.feed_update(bot, press(f"c:re:{wrong.id}", ADMIN))
    check((await consents.get_parent(52)).step == "name", "qayta bosish hech narsani buzmaydi")

    # /start — holat emas, ro'yxatdan o'tish savoli
    session.calls.clear()
    await say(dp, bot, PARENT3, text="/start")
    check("familiyasi, ismi" in last_text(session, 52), "/start ism-familiyani so'raydi")
    for text in ("Aliyeva Malika", "+998 97 000 00 01", "Aliyev Jasur", "9-A"):
        await say(dp, bot, PARENT3, text=text)
    await dp.feed_update(bot, press("p:next", PARENT3))
    await dp.feed_update(bot, press("p:m:text", PARENT3))
    await say(dp, bot, PARENT3, text="Roziman, Aliyeva Malika")
    redo = await consents.last_consent(52)
    check(redo.id != wrong.id and redo.status == "confirmed" and redo.children_text == "Aliyev Jasur (9-A)",
          "qayta ro'yxatdan o'tib, yangi tasdiq berdi (eski farzand qolmadi)")

    # --- Platforma yangi tasdiqni bog'lay olmadi → adminlarga darhol «qaytarish» tugmasi bilan xabar
    from bot import platform

    cancelled_on_platform = []

    async def fake_request(method, path, **kwargs):
        if path == "cancelled/":
            return {"items": list(cancelled_on_platform)}
        items = kwargs["json"]["consents"]
        return {"results": [{"external_id": c["external_id"], "status": "created",
                             "matched": 0 if c["external_id"] == f"bot:{redo.id}" else 1,
                             "needs_review": c["external_id"] == f"bot:{redo.id}"} for c in items]}

    real_request, real_enabled = platform._request, platform.enabled
    platform.enabled = lambda: True
    platform._request = fake_request
    platform.on_not_found = lambda items: cards.alert_not_found(bot, items)
    try:
        session.calls.clear()
        await platform.sync()
        alerts = [c for c in session.of(SendMessage) if c.chat_id == -500 and "Platformada topilmadi" in c.text]
        check(len(alerts) == 1 and "Aliyeva Malika" in alerts[0].text, "faqat topilmagan tasdiq haqida ogohlantirish")
        buttons = [b.callback_data for row in alerts[0].reply_markup.inline_keyboard for b in row]
        check(f"c:re:{redo.id}" in buttons, "ogohlantirishda «qaytarish» tugmasi bor")
        session.calls.clear()
        await platform.sync()
        check(not [c for c in session.of(SendMessage) if "Platformada topilmadi" in (c.text or "")],
              "ikkinchi marta ogohlantirmaydi")
        session.calls.clear()
        await say(dp, bot, ADMIN, text="/stats")
        check("bog'lanmagan: <b>1</b>" in last_text(session, 1), "/stats topilmaganlar sonini ko'rsatadi")

        # Tasdiq botda o'chirildi (/reset kabi) → platformada bekor qilinadi, sinxron yozuvi tozalanadi
        posted = []

        async def recording_request(method, path, **kwargs):
            if "json" in kwargs:
                posted.extend(kwargs["json"]["consents"])
            return await fake_request(method, path, **kwargs)

        platform._request = recording_request
        async with Session() as s:
            await s.execute(sa_delete(Consent).where(Consent.id == redo.id))
            await s.commit()
        await platform.sync()
        check([(p["external_id"], p["status"]) for p in posted] == [(f"bot:{redo.id}", "revoked")],
              "o'chirilgan tasdiq platformada bekor qilindi")
        async with Session() as s:
            check(await s.get(PlatformSync, redo.id) is None, "eski sinxron yozuv o'chirildi (raqam qayta ishlatilsa ham yuboriladi)")
        posted.clear()
        await platform.sync()
        check(not posted, "qayta sinxronda hech narsa yuborilmaydi")

        # Administrator platformada bekor qildi → bot ota-onaga yozadi va ro'yxatdan o'tish boshiga qaytaradi
        from bot.main import _notify_cancelled
        platform.on_cancelled = lambda items: _notify_cancelled(bot, items)
        first = await consents.last_consent(50)
        check(first.status == "confirmed", "birinchi ota-ona tasdiqlagan holatda")
        cancelled_on_platform.append({"external_id": f"bot:{first.id}", "reason": "Farzand ro'yxatda topilmadi"})
        session.calls.clear()
        posted.clear()
        await platform.sync()
        sent = texts_to(session, 50)
        check(any("Tasdig'ingiz bekor qilindi" in t and "Farzand ro'yxatda topilmadi" in t for t in sent),
              "ota-onaga platformadagi sabab bilan bekor qilingani aytildi")
        check("familiyasi, ismi" in sent[-1], "ota-ona ism-familiya savoliga o'tdi")
        p50 = await consents.get_parent(50)
        check((await consents.last_consent(50)).status == "rejected" and p50.step == "name"
              and not p50.children, "botda ham bekor qilindi, ma'lumotlar tozalandi")
        check(not posted, "platformaga qayta «bekor» yuborilmaydi")
        session.calls.clear()
        await platform.sync()
        check(not texts_to(session, 50), "ikkinchi marta xabar yuborilmaydi")
    finally:
        platform._request, platform.enabled = real_request, real_enabled
        platform.on_not_found = None
        platform.on_cancelled = None

    # --- Oila avtomatik topiladi: ota-ona ismini yozib, raqamni tugma bilan yuboradi
    from bot import platform as plat
    real_enabled, real_lookup = plat.enabled, plat.lookup
    looked_up = []

    async def fake_lookup(phone):
        looked_up.append(phone)
        return [{"id": 1, "full_name": "Rahimov Ali", "class_name": "3-A"},
                {"id": 2, "full_name": "Rahimova Laylo", "class_name": "5-B"},
                {"id": 3, "full_name": "Begona Bola", "class_name": "9-A"}]

    plat.enabled, plat.lookup = (lambda: True), fake_lookup
    try:
        await say(dp, bot, PARENT4, text="/start")
        await dp.feed_update(bot, press("p:read", PARENT4))
        await say(dp, bot, PARENT4, text="Rahimov Jasur")
        check("o'zim topib beraman" in last_text(session, 53), "telefon savolida avtomatik topish aytildi")

        # Qo'lda yozilgan raqam bilan qidirilmaydi — tugma taklif qilinadi
        session.calls.clear()
        await say(dp, bot, PARENT4, text="+998 99 111 22 33")
        sent = texts_to(session, 53)
        check(not looked_up and any("avtomatik topishim" in t for t in sent)
              and (await consents.get_parent(53)).step == "phone", "yozilgan raqamda tugma taklif qilindi")

        session.calls.clear()
        await say(dp, bot, PARENT4, contact=Contact(phone_number="998991112233", first_name="R", user_id=53))
        view = last_text(session, 53)
        check(looked_up == ["+998991112233"] and "Rahimova Laylo" in view and "Begona Bola" in view,
              "raqam tugma bilan kelganda hamma farzandlar ko'rsatildi")
        kb = [c for c in session.of(SendMessage) if c.chat_id == 53][-1].reply_markup
        rm = [b.callback_data for row in kb.inline_keyboard for b in row if "Begona" in b.text]
        check(len(rm) == 1 and rm[0].startswith("p:kids:rm:"), "har bir farzand yonida «farzandim emas» tugmasi")

        session.calls.clear()
        await dp.feed_update(bot, press(rm[0], PARENT4))
        edited = [c.text for c in session.of(EditMessageText)]
        check(edited and "Begona" not in edited[-1] and "Rahimov Ali" in edited[-1], "olib tashlangan farzand ro'yxatdan chiqdi")
        await dp.feed_update(bot, press(rm[0], PARENT4))  # qayta bosish hech narsani buzmaydi
        check(len((await consents.get_parent(53)).children) == 2, "ikki farzand qoldi")

        await dp.feed_update(bot, press("p:kids:ok", PARENT4))
        await dp.feed_update(bot, press("p:m:text", PARENT4))
        await say(dp, bot, PARENT4, text="Roziman, Rahimov Jasur")
        c4 = await consents.last_consent(53)
        check(c4.status == "confirmed" and c4.children_confirmed
              and c4.children_text == "Rahimov Ali (3-A); Rahimova Laylo (5-B)",
              "tasdiqda faqat ota-ona tasdiqlagan farzandlar, «tasdiqlangan ro'yxat» belgisi bilan")
        check(plat.payload(c4, "confirmed")["children_confirmed"] is True, "platformaga belgi yuboriladi")
    finally:
        plat.enabled, plat.lookup = real_enabled, real_lookup

    # --- Admin ota-ona rejimida sinaydi va qaytadi
    await say(dp, bot, ADMIN, text="/otaona")
    await say(dp, bot, ADMIN, text="/start")
    check(any(c.chat_id == 1 and c.document == "rules-docx" for c in session.of(SendDocument)),
          "admin ota-ona rejimida qoidalarni oladi")
    await say(dp, bot, ADMIN, text="/admin")
    session.calls.clear()
    await say(dp, bot, ADMIN, text="/groups")
    check("guruhlar" in last_text(session, 1).lower(), "/admin dan keyin admin buyruqlari ishlaydi")

    # --- Tasdiqlar guruhiga e'lon yuborilmaydi
    await dp.feed_update(bot, bot_status(-500, "Tasdiqlar", admin_rights(BOT_USER)))
    await dp.feed_update(bot, bot_status(-1001, "5-A sinf", admin_rights(BOT_USER)))
    check([g.chat_id for g in await groups.target_groups()] == [-1001], "Tasdiqlar guruhi e'lonlar ro'yxatida yo'q")

    _ = PhotoSize  # noqa
    print("\nHammasi joyida.")


if __name__ == "__main__":
    asyncio.run(main())
