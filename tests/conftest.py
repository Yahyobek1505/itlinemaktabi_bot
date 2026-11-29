from __future__ import annotations

import itertools
from datetime import datetime

import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import (
    CopyMessage,
    EditMessageReplyMarkup,
    EditMessageText,
    GetChatMember,
    SendMediaGroup,
    SendMessage,
)
from aiogram.types import Chat, ChatMemberAdministrator, Message, MessageId, User

from bot.config import Config
from bot.db.database import Database

ADMIN_ID = 111
BOT_ID = 999


class FakeSession(BaseSession):
    """Telegram API o'rniga: so'rovlarni yozib boradi va oddiy javob qaytaradi."""

    def __init__(self) -> None:
        super().__init__()
        self.requests: list = []
        self.forbidden_chats: set[int] = set()
        self._ids = itertools.count(1000)

    def _msg(self, chat_id: int, text: str | None = None) -> Message:
        return Message(
            message_id=next(self._ids),
            date=datetime.now(),
            chat=Chat(id=chat_id, type="private" if chat_id > 0 else "supergroup"),
            text=text,
        )

    async def make_request(self, bot, method, timeout=None):
        self.requests.append(method)
        chat_id = getattr(method, "chat_id", None)
        if chat_id in self.forbidden_chats:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was kicked")
        if isinstance(method, SendMessage):
            return self._msg(method.chat_id, method.text)
        if isinstance(method, CopyMessage):
            return MessageId(message_id=next(self._ids))
        if isinstance(method, SendMediaGroup):
            return [self._msg(method.chat_id) for _ in method.media]
        if isinstance(method, (EditMessageText, EditMessageReplyMarkup)):
            return True
        if isinstance(method, GetChatMember):
            return ChatMemberAdministrator(
                user=User(id=BOT_ID, is_bot=True, first_name="bot"),
                can_be_edited=False, is_anonymous=False, can_manage_chat=True,
                can_delete_messages=True, can_manage_video_chats=True, can_restrict_members=True,
                can_promote_members=False, can_change_info=True, can_invite_users=True,
                can_post_stories=False, can_edit_stories=False, can_delete_stories=False,
                can_pin_messages=True,
            )
        return True

    async def close(self) -> None:
        pass

    async def stream_content(self, *a, **kw):  # pragma: no cover
        yield b""

    def sent_to(self, chat_id: int) -> list:
        return [r for r in self.requests if getattr(r, "chat_id", None) == chat_id]


@pytest.fixture
def config() -> Config:
    return Config(bot_token="1:x", admin_ids=frozenset({ADMIN_ID}), admin_names={ADMIN_ID: "Ali Valiyev"})


@pytest.fixture
def session() -> FakeSession:
    return FakeSession()


@pytest.fixture
def bot(session: FakeSession) -> Bot:
    return Bot("999:TEST", session=session)


@pytest_asyncio.fixture
async def db():
    d = Database(":memory:")
    await d.connect()
    yield d
    await d.close()
