"""Vercel (serverless) rejimi tekshiruvi: python -m tests.serverless_test

Telegram yangilanishlari ASGI ilovaga (bot/webhook.py) HTTP so'rov sifatida beriladi. Har so'rovda yangi Bot
yaratiladi, holat (e'lon tasdig'i, albom qismlari, ota-ona rejimi) faqat bazada saqlanadi.
DATABASE_URL berilsa (masalan, Postgres) — o'sha bazada, aks holda vaqtinchalik SQLite'da.
"""
import asyncio
import itertools
import json
import os
import tempfile
from datetime import datetime, timezone

_tmp = tempfile.mkdtemp()
os.environ.update({
    "BOT_TOKEN": "123456:TEST-token",
    "ADMIN_IDS": "1",
    "SIGNATURE": "📢 Ma'muriyat",
    "PLATFORM_URL": "",
    "PLATFORM_KEY": "",
    "SEND_DELAY": "0",
    "SERVERLESS": "1",
    "WEBHOOK_SECRET": "hook-secret",
    "CRON_SECRET": "cron-secret",
})
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_tmp}/test.db")

from aiogram import Bot  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.methods import (  # noqa: E402
    AnswerCallbackQuery, CopyMessage, EditMessageReplyMarkup, EditMessageText, SendMediaGroup, SendMessage,
)
from aiogram.types import Chat, Message, MessageId  # noqa: E402

from bot import webhook  # noqa: E402
from bot.config import parent_test_mode  # noqa: E402
from bot.db import init_db  # noqa: E402

NOW = int(datetime.now(timezone.utc).timestamp())
_ids = itertools.count(1000)
SENT: list = []


class FakeSession(BaseSession):
    async def make_request(self, bot, method, timeout=None):
        SENT.append(method)
        if isinstance(method, SendMessage):
            return Message(message_id=next(_ids), date=datetime.now(timezone.utc),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text)
        if isinstance(method, CopyMessage):
            return MessageId(message_id=next(_ids))
        if isinstance(method, SendMediaGroup):
            return [Message(message_id=next(_ids), date=datetime.now(timezone.utc),
                            chat=Chat(id=method.chat_id, type="supergroup")) for _ in method.media]
        if isinstance(method, (EditMessageText, EditMessageReplyMarkup, AnswerCallbackQuery)):
            return True
        return True

    async def close(self):
        pass

    async def stream_content(self, *a, **kw):  # pragma: no cover
        yield b""


_real_new_bot = webhook._new_bot


def _fake_bot():
    bot = _real_new_bot()
    return Bot(bot.token, session=FakeSession(), default=DefaultBotProperties(parse_mode=ParseMode.HTML))


webhook._new_bot = _fake_bot


async def call(method, path, body=None, headers=None):
    scope = {"type": "http", "method": method, "path": path, "query_string": b"",
             "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]}
    sent_body = json.dumps(body).encode() if body is not None else b""
    done = False

    async def receive():
        nonlocal done
        if done:
            await asyncio.sleep(3600)
        done = True
        return {"type": "http.request", "body": sent_body, "more_body": False}

    out = {}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
        else:
            out["body"] = json.loads(msg["body"])

    await webhook.app(scope, receive, send)
    return out["status"], out["body"]


def hook(update):
    return call("POST", "/api/webhook", update, {"X-Telegram-Bot-Api-Secret-Token": "hook-secret"})


_upd = itertools.count(1)
_msg = itertools.count(1)


def private(user_id, **kw):
    return {"update_id": next(_upd), "message": {
        "message_id": next(_msg), "date": NOW, "chat": {"id": user_id, "type": "private"},
        "from": {"id": user_id, "is_bot": False, "first_name": "Ali"}, **kw}}


def press(user_id, data):
    return {"update_id": next(_upd), "callback_query": {
        "id": "q", "chat_instance": "c", "data": data,
        "from": {"id": user_id, "is_bot": False, "first_name": "Ali"},
        "message": {"message_id": 5, "date": NOW, "chat": {"id": user_id, "type": "private"}, "text": "?"}}}


def bot_added(chat_id, title):
    member = {"status": "administrator", "user": {"id": 123456, "is_bot": True, "first_name": "bot"},
              "can_be_edited": False, "is_anonymous": False, "can_manage_chat": True, "can_delete_messages": True,
              "can_manage_video_chats": True, "can_restrict_members": True, "can_promote_members": False,
              "can_change_info": True, "can_invite_users": True, "can_post_stories": False,
              "can_edit_stories": False, "can_delete_stories": False, "can_send_welcome_messages": False}
    return {"update_id": next(_upd), "my_chat_member": {
        "chat": {"id": chat_id, "type": "supergroup", "title": title},
        "from": {"id": 1, "is_bot": False, "first_name": "Ali"}, "date": NOW,
        "old_chat_member": {"status": "left", "user": member["user"]}, "new_chat_member": member}}


def last_keyboard(chat_id):
    for m in reversed(SENT):
        if isinstance(m, SendMessage) and m.chat_id == chat_id and m.reply_markup:
            return m.reply_markup.inline_keyboard
    raise AssertionError("klaviatura yo'q")


def to(chat_id, kind):
    return [m for m in SENT if isinstance(m, kind) and getattr(m, "chat_id", None) == chat_id]


async def main():
    await init_db()

    # Himoya: noto'g'ri sir — 403, cron kalitsiz — 403
    assert (await call("POST", "/api/webhook", {}, {"X-Telegram-Bot-Api-Secret-Token": "x"}))[0] == 403
    assert (await call("GET", "/api/cron/report"))[0] == 403
    assert (await call("GET", "/api/health"))[1]["serverless"] is True

    # Guruh qo'shildi, admin e'lon yuboradi -> preview; tasdiq tugmasi BOSHQA so'rovda (holat bazada)
    assert (await hook(bot_added(-100500, "5-A sinf")))[0] == 200
    await hook(private(1, text="Ertaga dars yo'q"))
    kb = last_keyboard(1)
    assert not to(-100500, SendMessage), "tasdiqsiz yuborilmasligi kerak"
    await hook(press(1, kb[0][0].callback_data))
    sent = to(-100500, SendMessage)
    assert len(sent) == 1 and "Ertaga dars yo'q" in sent[0].text, sent
    # Ikkinchi bosish — eskirgan, qayta yuborilmaydi
    await hook(press(1, kb[0][0].callback_data))
    assert len(to(-100500, SendMessage)) == 1

    # Albom: qismlar parallel, alohida so'rovlarda keladi -> bitta media group
    photo = lambda fid: [{"file_id": fid, "file_unique_id": fid, "width": 1, "height": 1}]  # noqa: E731
    parts = [private(1, media_group_id="alb1", photo=photo(f"p{i}"), **({"caption": "Bayram"} if i == 0 else {}))
             for i in range(3)]
    await asyncio.gather(*(hook(p) for p in parts))
    previews = to(1, SendMediaGroup)
    assert len(previews) == 1 and len(previews[0].media) == 3, previews
    await hook(press(1, last_keyboard(1)[0][0].callback_data))
    groups_albums = to(-100500, SendMediaGroup)
    assert len(groups_albums) == 1 and len(groups_albums[0].media) == 3

    # Ota-ona rejimi (/otaona) bazada saqlanadi: keyingi so'rovda xotira tozalangan bo'lsa ham ishlaydi
    await hook(private(1, text="/otaona"))
    parent_test_mode.clear()
    before = len(SENT)
    await hook(private(1, text="/start"))
    replies = [m for m in SENT[before:] if isinstance(m, SendMessage) and m.chat_id == 1]
    assert replies and "Yuborish" not in (replies[-1].text or ""), replies
    await hook(private(1, text="/admin"))

    # Begona foydalanuvchi — ota-ona sifatida qabul qilinadi (javob oladi)
    before = len(SENT)
    await hook(private(77, text="/start"))
    assert any(isinstance(m, SendMessage) and m.chat_id == 77 for m in SENT[before:])

    # Cron: kunlik hisobot bir kunda bir marta
    auth = {"Authorization": "Bearer cron-secret"}
    status, body = await call("GET", "/api/cron/report", headers=auth)
    assert status == 200 and body["report_sent"] is True, body
    status, body = await call("GET", "/api/cron/report", headers=auth)
    assert body["report_sent"] is False, body

    print("\nServerless rejimi: hammasi joyida.")


if __name__ == "__main__":
    asyncio.run(main())
