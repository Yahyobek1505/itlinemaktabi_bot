"""Baholarni ko'rish, Telegram'siz va platformasiz: python -m tests.grades_test"""
import asyncio

from tests.parents_test import Session2, last_text, say  # muhit o'zgaruvchilarini ham o'rnatadi

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage

from bot import platform
from bot.db import init_db
from bot.handlers import router
from tests.smoke_test import ADMIN, User, check, press

P1 = User(id=90, is_bot=False, first_name="Bitta")
P2 = User(id=91, is_bot=False, first_name="Ikkita")
P3 = User(id=92, is_bot=False, first_name="Begona")
KIDS = [{"id": 7, "name": "Aziz <Aliyev>", "class_name": "5-A"}, {"id": 8, "name": "Vali Aliyev", "class_name": ""}]


async def main() -> None:
    asked, down = [], False

    async def fake(method, path, **kw):
        if down:
            raise platform.PlatformError("ulanmadi")
        assert (method, path) == ("GET", "parents/child/"), path
        q = kw["params"]
        asked.append(q)
        tg, sid = q["telegram_id"], q.get("student")
        if tg == "92":
            return {"ok": False, "message": "Siz hali ulanmagansiz <QR>"}
        kids = KIDS if tg == "91" else KIDS[:1]
        if not sid and len(kids) > 1:
            return {"ok": True, "student": None, "children": kids}
        view = q.get("view", "week")
        return {"ok": True, "student": int(sid or 7), "children": kids, "view": view, "next": None,
                "prev": "2026-12-14" if view == "week" and not q.get("week") else None, "text": f"<b>matn</b> {view} {q.get('week', '')}"}

    platform._request, platform.enabled = fake, lambda: True
    await init_db()
    s = Session2()
    bot = Bot("123456:TEST-token", session=s, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    def buttons(method):
        return [b.callback_data for row in s.of(method)[-1].reply_markup.inline_keyboard for b in row]

    await say(dp, bot, P1, text="/baholar")
    check("week" in last_text(s, 90), "bitta farzand — darhol haftalik baholar")
    check(buttons(SendMessage) == ["g:7:week:2026-12-14", "g:7:week", "g:7:term", "g:7:attendance"], "tugmalar to'g'ri")
    check(max(len(b.encode()) for b in buttons(SendMessage)) <= 64, "tugma ma'lumoti Telegram chegarasida")
    await dp.feed_update(bot, press("g:7:week:2026-12-14", P1))
    check(s.of(EditMessageText)[-1].text.endswith("week 2026-12-14"), "oldingi hafta — xabar joyida yangilandi")
    await dp.feed_update(bot, press("g:7:term", P1))
    check(asked[-1] == {"telegram_id": "90", "student": "7", "view": "term"}, "chorak so'raldi")

    await say(dp, bot, P2, text="📊 Baholar")
    check("tanlang" in last_text(s, 91) and buttons(SendMessage) == ["g:7:week", "g:8:week"], "bir nechta farzand — tanlash")
    await dp.feed_update(bot, press("g:8:attendance", P2))
    check(buttons(EditMessageText)[-1] == "g:pick", "boshqa farzandga o'tish tugmasi")
    await dp.feed_update(bot, press("g:pick", P2))
    check("tanlang" in s.of(EditMessageText)[-1].text, "ro'yxatga qaytdi")

    await say(dp, bot, P3, text="/baholar")
    check("&lt;QR&gt;" in last_text(s, 92), "ulanmagan odam — tushuntirish")
    await say(dp, bot, ADMIN, text="📊 Baholar")
    check("matn" in last_text(s, 1), "admin ham ko'radi, e'lon bo'lib ketmaydi")

    down = True
    await say(dp, bot, P1, text="/baholar")
    check("Birozdan keyin" in last_text(s, 90), "platforma ishlamasa — tushuntirish")
    await dp.feed_update(bot, press("g:7:term", P1))
    check(s.of(AnswerCallbackQuery)[-1].show_alert, "tugmada ham")
    await bot.session.close()
    print("\nHammasi joyida.")


if __name__ == "__main__":
    asyncio.run(main())
