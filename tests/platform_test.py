"""Bot ↔ ITLINE platformasi: haqiqiy platforma serveriga qarshi tekshiruv (Telegram soxta).

Ishga tushirish (platforma lokal serverda, BOT_INTEGRATION_KEY bilan):
    PLATFORM_URL=http://127.0.0.1:8099 PLATFORM_KEY=... TEST_PHONE=+998907194416 python -m tests.platform_test

TEST_PHONE — platformada bir nechta farzandi bog'langan ota-ona raqami.
"""
import asyncio
import os
import tempfile

_url = os.environ.get("PLATFORM_URL", "")
if not _url.startswith(("http://127.0.0.1", "http://localhost")):
    # .env dagi haqiqiy platformaga test tasdiqlari yuborilmasin
    raise SystemExit("PLATFORM_URL lokal server bo'lishi kerak (masalan http://127.0.0.1:8099)")

_tmp = tempfile.mkdtemp()
os.environ.update({
    "BOT_TOKEN": "123456:TEST-token",
    "ADMIN_IDS": "1",
    "DATABASE_URL": f"sqlite+aiosqlite:///{_tmp}/test.db",
    "SEND_DELAY": "0",
    "CONSENT_CHAT_ID": "-500",
    "VOICE_DIR": f"{_tmp}/voices",
    "CLASSES": "1-A",
})

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
from aiogram.types import Contact, Document  # noqa: E402
from aiogram.methods import SendMessage  # noqa: E402

from bot import consents, daily, platform  # noqa: E402
from bot.db import init_db  # noqa: E402
from bot.handlers import router  # noqa: E402
from tests.parents_test import Session2, last_text, say  # noqa: E402
from tests.smoke_test import ADMIN, User, check, press  # noqa: E402

PHONE = os.environ.get("TEST_PHONE", "+998907194416")
P1 = User(id=70, is_bot=False, first_name="Ota")
P2 = User(id=71, is_bot=False, first_name="Begona")


async def main() -> None:
    check(platform.enabled(), "PLATFORM_URL va PLATFORM_KEY berilgan")
    await init_db()
    session = Session2()
    bot = Bot("123456:TEST-token", session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    await platform.refresh_classes()
    names = platform.cached_classes()
    check("10-A" in names and "1-A" in names and len(names) > 1, f"sinflar platformadan olindi: {', '.join(names)}")

    await say(dp, bot, ADMIN, text="/setrules")
    await say(dp, bot, ADMIN, document=Document(file_id="rules-docx", file_unique_id="d", file_name="Q.docx"))

    # --- Kontakt ulashgan ota-ona: farzandlari platformadan topiladi
    await say(dp, bot, P1, text="/start")
    await dp.feed_update(bot, press("p:read", P1))
    await say(dp, bot, P1, text="Aliyev Ulug'bek Rustamovich")
    await say(dp, bot, P1, contact=Contact(phone_number=PHONE.lstrip("+"), first_name="X", user_id=70))
    kids_msg = last_text(session, 70)
    print("   ", kids_msg.replace("\n", " | "))
    check("To'g'rimi" in kids_msg and kids_msg.count("•") >= 2, "platformadagi farzandlar ko'rsatildi")
    await dp.feed_update(bot, press("p:kids:ok", P1))
    await dp.feed_update(bot, press("p:m:text", P1))
    await say(dp, bot, P1, text="Roziman, Aliyev Ulug'bek")
    check("qabul qilindi" in last_text(session, 70), "yozma tasdiq qabul qilindi")
    await asyncio.sleep(1.5)  # sync_soon fon vazifasi
    check(await platform.pending_count() == 0, "tasdiq platformaga darhol yuborildi")
    s = await platform.summary()
    check(s and s["confirmed"] >= kids_msg.count("•"), f"platformada belgilandi: {s and s['confirmed']} / {s and s['total']}")

    # --- Qo'lda yozilgan raqam bilan boshqa oilaning farzandlari ko'rinmaydi
    await say(dp, bot, P2, text="/start")
    await dp.feed_update(bot, press("p:read", P2))
    await say(dp, bot, P2, text="Begona Odam Aliyevich")
    await say(dp, bot, P2, text=PHONE)
    check("Farzandingizning" in last_text(session, 71), "qo'lda yozilgan raqam bo'yicha qidirilmaydi")
    await say(dp, bot, P2, text="Noma'lum Bola")
    kb = next(c for c in reversed(session.of(SendMessage)) if c.chat_id == 71).reply_markup
    check(kb and any(b.text == "10-A" for row in kb.keyboard for b in row), "sinf tugmalari platformadagi sinflardan")
    await say(dp, bot, P2, text="10-A")
    await dp.feed_update(bot, press("p:next", P2))
    await dp.feed_update(bot, press("p:m:text", P2))
    await say(dp, bot, P2, text="Roziman Begona Odam")
    await platform.sync()
    s2 = await platform.summary()
    check(s2["needs_review"] >= 1, "topilmagan farzand — platformada «ko'rib chiqish kerak»")

    # --- Admin tasdiqni rad etsa — platformadan olib tashlanadi
    cid = (await consents.last_consent(70)).id
    await dp.feed_update(bot, press(f"c:no:{cid}", ADMIN))
    await asyncio.sleep(1.5)
    s3 = await platform.summary()
    check(s3["confirmed"] == s["confirmed"] - kids_msg.count("•"), "rad etilgan tasdiq platformada bekor qilindi")

    # --- Kunlik hisobot
    from datetime import datetime
    text = await daily.report_text(datetime.now(daily.TASHKENT))
    print("   ", text.replace("\n", " | ")[:400])
    check("Bugun tasdiqladi" in text and "Platformada" in text, "kunlik hisobot matni")

    await bot.session.close()
    print("\nHammasi joyida.")


if __name__ == "__main__":
    asyncio.run(main())
