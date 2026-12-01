"""Telegram'siz to'liq tekshiruv: python -m tests.smoke_test

Haqiqiy Dispatcher va handlerlar ishlaydi, faqat Telegram API soxta sessiya bilan almashtirilgan.
"""
import asyncio
import os
import tempfile
from datetime import datetime, timezone

_tmp = tempfile.mkdtemp()
os.environ.update({
    "BOT_TOKEN": "123456:TEST-token",
    "ADMIN_IDS": "1, 2",
    "SIGNATURE": "📢 Ma'muriyat ({name})",
    "DATABASE_URL": f"sqlite+aiosqlite:///{_tmp}/test.db",
    # .env dagi haqiqiy platforma manzili testlarga hech qachon tushmasin
    "PLATFORM_URL": "",
    "PLATFORM_KEY": "",
    "SEND_DELAY": "0",
})

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
from aiogram.methods import (  # noqa: E402
    AnswerCallbackQuery,
    CopyMessage,
    EditMessageReplyMarkup,
    EditMessageText,
    SendMediaGroup,
    SendMessage,
)
from aiogram.types import (  # noqa: E402
    CallbackQuery,
    Chat,
    ChatMemberAdministrator,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberUpdated,
    Message,
    MessageEntity,
    MessageId,
    PhotoSize,
    Update,
    User,
)

from bot import groups  # noqa: E402
from bot.db import init_db  # noqa: E402
from bot.handlers import admin as admin_handlers  # noqa: E402
from bot.handlers import router  # noqa: E402

NOW = datetime.now(timezone.utc)
BOT_USER = User(id=123456, is_bot=True, first_name="ITLine bot")
ADMIN = User(id=1, is_bot=False, first_name="Ali", last_name="Valiyev")
STRANGER = User(id=99, is_bot=False, first_name="Begona")
PRIVATE = Chat(id=1, type="private")


class MockSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list = []
        self.kicked: set[int] = set()
        self.retry_once: set[int] = set()
        self._next_id = 1000

    def _msg(self, chat_id: int) -> Message:
        self._next_id += 1
        return Message(message_id=self._next_id, date=NOW, chat=Chat(id=chat_id, type="supergroup"))

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        chat_id = getattr(method, "chat_id", None)
        if chat_id in self.kicked:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was kicked")
        if chat_id in self.retry_once:
            self.retry_once.discard(chat_id)
            raise TelegramRetryAfter(method=method, message="Too Many Requests", retry_after=0)
        if isinstance(method, SendMessage):
            return self._msg(chat_id)
        if isinstance(method, CopyMessage):
            self._next_id += 1
            return MessageId(message_id=self._next_id)
        if isinstance(method, SendMediaGroup):
            return [self._msg(chat_id) for _ in method.media]
        if isinstance(method, (EditMessageText, EditMessageReplyMarkup)):
            return self._msg(1)
        return True

    async def close(self) -> None:
        pass

    async def stream_content(self, *args, **kwargs):
        yield b""

    def of(self, cls) -> list:
        return [c for c in self.calls if isinstance(c, cls)]


def admin_rights(user: User) -> ChatMemberAdministrator:
    # Majburiy can_* maydonlari aiogram versiyasiga qarab o'zgaradi — hammasini to'ldiramiz
    rights = {
        name: False
        for name, f in ChatMemberAdministrator.model_fields.items()
        if f.is_required() and name != "user"
    }
    return ChatMemberAdministrator(user=user, **rights)


_update_id = 0


def upd(**kwargs) -> Update:
    global _update_id
    _update_id += 1
    return Update(update_id=_update_id, **kwargs)


def bot_status(chat_id: int, title: str, member) -> Update:
    return upd(my_chat_member=ChatMemberUpdated(
        chat=Chat(id=chat_id, type="supergroup", title=title), from_user=ADMIN, date=NOW,
        old_chat_member=ChatMemberLeft(user=BOT_USER), new_chat_member=member,
    ))


_msg_id = 0


def private_msg(user: User = ADMIN, **kwargs) -> Update:
    global _msg_id
    _msg_id += 1
    return upd(message=Message(
        message_id=_msg_id, date=NOW, chat=Chat(id=user.id, type="private"), from_user=user, **kwargs
    ))


def press(data: str, user: User = ADMIN) -> Update:
    return upd(callback_query=CallbackQuery(
        id=str(_update_id), from_user=user, chat_instance="x", data=data,
        message=Message(message_id=500, date=NOW, chat=Chat(id=user.id, type="private")),
    ))


def last_token(session: MockSession) -> str:
    sends = [c for c in session.of(SendMessage) if c.reply_markup is not None]
    return sends[-1].reply_markup.inline_keyboard[0][0].callback_data.rsplit(":", 1)[-1]


def check(cond: bool, label: str) -> None:
    print(("OK   " if cond else "XATO ") + label)
    if not cond:
        raise SystemExit(1)


async def main() -> None:
    admin_handlers.ALBUM_WAIT = 0.2
    await init_db()
    session = MockSession()
    bot = Bot("123456:TEST-token", session=session,
              default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    # --- Guruhlar
    await dp.feed_update(bot, bot_status(-1001, "5-A sinf", admin_rights(BOT_USER)))
    await dp.feed_update(bot, bot_status(-1002, "6-B sinf", admin_rights(BOT_USER)))
    await dp.feed_update(bot, bot_status(-1003, "7-V sinf", ChatMemberMember(user=BOT_USER)))
    targets = await groups.target_groups()
    check([g.chat_id for g in targets] == [-1001, -1002], "faqat bot admin bo'lgan guruhlar tanlanadi")
    check(len(await groups.not_admin_groups()) == 1, "admin bo'lmagan guruh alohida ko'rinadi")

    # --- Begona foydalanuvchi e'lon yubora olmaydi
    session.calls.clear()
    await dp.feed_update(bot, private_msg(STRANGER, text="Hammaga salom"))
    check(not any(c.chat_id < 0 for c in session.of(SendMessage)), "begona odam guruhlarga yoza olmaydi")
    await dp.feed_update(bot, private_msg(STRANGER, text="/id"))
    check("99" in session.of(SendMessage)[-1].text, "/id foydalanuvchi ID'sini ko'rsatadi")

    # --- Matnli e'lon: ko'rinish → tasdiq → yuborish
    session.calls.clear()
    await dp.feed_update(bot, private_msg(
        text="Ertaga dars yo'q", entities=[MessageEntity(type="bold", offset=0, length=6)]
    ))
    preview = [c for c in session.of(SendMessage) if c.chat_id == 1]
    check(any("<b>Ertaga</b>" in c.text and "Ma'muriyat (Ali Valiyev)" in c.text for c in preview),
          "ko'rinish formatlash va imzo bilan adminga keladi")
    check(not any(c.chat_id < 0 for c in session.of(SendMessage)), "tasdiqdan oldin guruhlarga hech narsa ketmaydi")
    token = last_token(session)

    session.calls.clear()
    session.retry_once.add(-1002)
    await dp.feed_update(bot, press(f"bc:send:{token}"))
    group_sends = [c for c in session.of(SendMessage) if c.chat_id < 0]
    check(sorted(c.chat_id for c in group_sends) == [-1002, -1002, -1001], "ikkala guruhga yuborildi (RetryAfter'dan keyin qayta urinish)")
    check(all("<b>Ertaga</b>" in c.text and "Ma'muriyat" in c.text for c in group_sends), "guruhdagi xabarda imzo bor")
    report = session.of(EditMessageText)[-1].text
    check("Yuborildi: 2" in report, "hisobot: 2 ta yuborildi")

    # --- Shu tugmani qayta bosish ikkinchi marta yubormaydi
    session.calls.clear()
    await dp.feed_update(bot, press(f"bc:send:{token}"))
    check(not any(getattr(c, "chat_id", 0) < 0 for c in session.calls), "qayta bosish ikkinchi marta yubormaydi")

    # --- Rasm + bot chiqarilgan guruh
    session.calls.clear()
    session.kicked.add(-1001)
    await dp.feed_update(bot, private_msg(
        photo=[PhotoSize(file_id="ph1", file_unique_id="u1", width=10, height=10)],
        caption="To'lov eslatmasi",
    ))
    token = last_token(session)
    await dp.feed_update(bot, press(f"bc:send:{token}"))
    copies = [c for c in session.of(CopyMessage) if c.chat_id < 0]
    check([c.chat_id for c in copies] == [-1001, -1002], "rasm nusxa sifatida yuborildi")
    check("To'lov eslatmasi" in copies[-1].caption and "Ma'muriyat" in copies[-1].caption, "rasm izohiga imzo qo'shildi")
    report = session.of(EditMessageText)[-1].text
    check("Yuborilmadi: 1" in report and "5-A sinf" in report, "hisobotda xato guruh ko'rsatildi")
    check([g.chat_id for g in await groups.target_groups()] == [-1002], "chiqarilgan guruh ro'yxatdan olindi")

    # --- Albom
    session.calls.clear()
    album = [
        private_msg(media_group_id="alb", caption="Tadbir rasmlari" if i == 0 else None,
                    photo=[PhotoSize(file_id=f"a{i}", file_unique_id=f"au{i}", width=1, height=1)])
        for i in range(3)
    ]
    await asyncio.gather(*(dp.feed_update(bot, u) for u in album))
    token = last_token(session)
    await dp.feed_update(bot, press(f"bc:send:{token}"))
    groups_media = [c for c in session.of(SendMediaGroup) if c.chat_id < 0]
    check(len(groups_media) == 1 and len(groups_media[0].media) == 3, "albom bitta guruhga 3 ta rasm bilan ketdi")
    check("Tadbir rasmlari" in groups_media[0].media[0].caption, "albom izohi saqlandi")

    # --- Bekor qilish
    session.calls.clear()
    await dp.feed_update(bot, private_msg(text="Bekor qilinadigan xabar"))
    token = last_token(session)
    await dp.feed_update(bot, press(f"bc:cancel:{token}"))
    await dp.feed_update(bot, press(f"bc:send:{token}"))
    check(not any(getattr(c, "chat_id", 0) < 0 for c in session.calls), "bekor qilingan e'lon yuborilmaydi")

    # --- Qo'llab-quvvatlanmaydigan tur va /history
    session.calls.clear()
    await dp.feed_update(bot, private_msg(text="/history"))
    check("#3" in session.of(SendMessage)[-1].text, "/history oxirgi e'lonlarni ko'rsatadi")

    print("\nHammasi joyida.")


if __name__ == "__main__":
    asyncio.run(main())
