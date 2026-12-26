"""QR-kod orqali ulanish, Telegram'siz va platformasiz: python -m tests.links_test"""
import asyncio

from tests.parents_test import Session2, last_text, say  # muhit o'zgaruvchilarini ham o'rnatadi

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Contact

from bot import consents, platform
from bot.db import init_db
from bot.handlers import router
from tests.smoke_test import ADMIN, User, check, press

P1 = User(id=80, is_bot=False, first_name="Ota", username="ota80")
P2 = User(id=81, is_bot=False, first_name="Ona")
P3 = User(id=82, is_bot=False, first_name="Tanish")
KID = {"full_name": "Aliyev <Aziz>", "class_name": "5-A"}


async def main() -> None:
    sent, known, down = [], set(), False

    async def fake(method, path, **kw):
        if down:
            raise platform.PlatformError("ulanmadi")
        if path == "parents/invite/":
            if kw["params"]["code"] != "yaxshi-kod_1":
                return {"ok": False, "message": "Bu QR-kod eskirgan"}
            return {"ok": True, "student": KID, "known": int(kw["params"]["telegram_id"]) in known}
        if path == "parents/connect/":
            sent.append(kw["json"])
            known.add(kw["json"]["telegram_id"])
            return {"ok": True, "created": True, "student": KID}
        if path == "parents/disconnect/":
            return {"ok": True, "count": int(kw["json"]["telegram_id"] in known)}
        raise AssertionError(path)

    platform._request, platform.enabled = fake, lambda: True
    await init_db()
    s = Session2()
    bot = Bot("123456:TEST-token", session=s, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    await say(dp, bot, P1, text="/start o_eski")
    check("eskirgan" in last_text(s, 80), "eskirgan kod — tushuntirish")

    await say(dp, bot, P1, text="/start o_yaxshi-kod_1")
    check("&lt;Aziz&gt;" in last_text(s, 80), "o'quvchi ko'rsatildi (HTML ekranlangan)")
    await dp.feed_update(bot, press("l:father", P1))
    check("Familiya" in last_text(s, 80), "ism so'raldi")
    await say(dp, bot, P1, text="Ali")
    check("to'liq" in last_text(s, 80), "to'liq bo'lmagan ism qabul qilinmadi")
    await say(dp, bot, P1, text="Aliyev Ulug'bek")
    await say(dp, bot, P1, text="+998901112233")
    check(not sent, "qo'lda yozilgan raqam qabul qilinmadi")
    await say(dp, bot, P1, contact=Contact(phone_number="998907778899", first_name="X", user_id=999))
    check(not sent, "birovning kontakti qabul qilinmadi")
    await say(dp, bot, P1, contact=Contact(phone_number="998901112233", first_name="X", user_id=80))
    check(sent[-1] == {"code": "yaxshi-kod_1", "telegram_id": 80, "relation": "father", "telegram_name": "@ota80",
                       "full_name": "Aliyev Ulug'bek", "phone": "+998901112233"}, "platformaga to'g'ri ma'lumot ketdi")
    check("Ulandingiz" in last_text(s, 80), "ulandi")

    await say(dp, bot, P1, text="/start o_yaxshi-kod_1")
    await dp.feed_update(bot, press("l:father", P1))
    check(len(sent) == 2 and sent[-1]["phone"] == "", "ikkinchi farzandda ism va raqam qayta so'ralmadi")
    await dp.feed_update(bot, press("l:father", P1))
    check(len(sent) == 2 and "qayta skanerlang" in last_text(s, 80), "eski tugma qayta ulamaydi")

    # Qoidalar jarayonida raqamini bergan ota-ona
    await consents.get_or_create(82, None)
    await consents.update(82, full_name="Karimov Akmal", phone="+998935554433", phone_verified=True)
    await say(dp, bot, P3, text="/start o_yaxshi-kod_1")
    await dp.feed_update(bot, press("l:guardian", P3))
    check(sent[-1]["phone"] == "+998935554433" and sent[-1]["full_name"] == "Karimov Akmal", "botdagi tasdiqlangan raqam ishlatildi")

    # Yarim yo'lda boshqa buyruq
    await say(dp, bot, P2, text="/start o_yaxshi-kod_1")
    await dp.feed_update(bot, press("l:mother", P2))
    await say(dp, bot, P2, text="/start")
    check("Assalomu alaykum" in last_text(s, 81), "oddiy /start odatdagidek ishlaydi")
    n = len(sent)
    await say(dp, bot, P2, text="Aliyeva Nodira")
    check("telefon raqamingizni yuboring" not in last_text(s, 81) and len(sent) == n, "ulanish jarayoni to'xtagan")

    # Admin rejimidagi admin ham ulana oladi, ismi e'lon bo'lib ketmaydi
    await say(dp, bot, ADMIN, text="/start o_yaxshi-kod_1")
    await dp.feed_update(bot, press("l:father", ADMIN))
    await say(dp, bot, ADMIN, text="Admin Adminov")
    check("raqamingizni yuboring" in last_text(s, 1), "admin ham ulanadi")
    await say(dp, bot, ADMIN, contact=Contact(phone_number="998900000001", first_name="A", user_id=1))
    check(sent[-1]["telegram_id"] == 1, "admin ulandi")

    await say(dp, bot, P1, text="/stop")
    check("o'chirildi" in last_text(s, 80), "/stop")
    await say(dp, bot, P2, text="/stop")
    check("ulanmagansiz" in last_text(s, 81), "/stop — ulanmagan odam")
    down = True
    await say(dp, bot, P1, text="/start o_yaxshi-kod_1")
    check("Birozdan keyin" in last_text(s, 80), "platforma ishlamasa — tushuntirish")
    await bot.session.close()
    print("\nHammasi joyida.")


if __name__ == "__main__":
    asyncio.run(main())
