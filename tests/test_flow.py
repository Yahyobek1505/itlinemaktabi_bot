"""Butun oqim: guruh qo'shilishi -> admin e'lon yuboradi -> tasdiqlaydi -> guruhlarga ketadi."""
from datetime import datetime

import pytest
from aiogram.methods import CopyMessage, EditMessageText, SendMessage
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatMemberAdministrator,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberUpdated,
    Message,
    PhotoSize,
    Update,
    User,
)

from bot.handlers import admin as admin_handlers
from bot.handlers import groups as group_handlers
from bot.main import build_dispatcher
from bot.services import broadcast as broadcast_mod
from tests.conftest import ADMIN_ID, BOT_ID

ADMIN = User(id=ADMIN_ID, is_bot=False, first_name="Ali", last_name="V")
STRANGER = User(id=222, is_bot=False, first_name="Begona")
BOT_USER = User(id=BOT_ID, is_bot=True, first_name="IT Line")
_uid = iter(range(1, 10_000))


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(broadcast_mod, "DELAY_PER_MESSAGE", 0)
    admin_handlers._pending.clear()
    # routerlar modul darajasida — har bir testda yangi Dispatcher'ga ulash uchun uzamiz
    for r in (group_handlers.router, group_handlers.group_msgs, admin_handlers.router, admin_handlers.public):
        r._parent_router = None


def admin_member():
    return ChatMemberAdministrator(
        user=BOT_USER, can_be_edited=False, is_anonymous=False, can_manage_chat=True,
        can_delete_messages=True, can_manage_video_chats=True, can_restrict_members=True,
        can_promote_members=False, can_change_info=True, can_invite_users=True,
        can_post_stories=False, can_edit_stories=False, can_delete_stories=False, can_pin_messages=True,
    )


def status_update(chat_id, title, new, actor=ADMIN, old=None):
    return Update(
        update_id=next(_uid),
        my_chat_member=ChatMemberUpdated(
            chat=Chat(id=chat_id, type="supergroup", title=title),
            from_user=actor,
            date=datetime.now(),
            old_chat_member=old or ChatMemberLeft(user=BOT_USER),
            new_chat_member=new,
        ),
    )


def private(user, **kw):
    return Update(
        update_id=next(_uid),
        message=Message(
            message_id=next(_uid), date=datetime.now(), chat=Chat(id=user.id, type="private"), from_user=user, **kw
        ),
    )


def press(data):
    return Update(
        update_id=next(_uid),
        callback_query=CallbackQuery(
            id="q", from_user=ADMIN, chat_instance="c", data=data,
            message=Message(message_id=5, date=datetime.now(), chat=Chat(id=ADMIN_ID, type="private"), text="?"),
        ),
    )


def last_keyboard_data(session, idx=0):
    for r in reversed(session.requests):
        if isinstance(r, SendMessage) and r.reply_markup:
            return r.reply_markup.inline_keyboard[idx][0].callback_data
    raise AssertionError("klaviatura topilmadi")


async def test_full_broadcast(bot, session, db, config):
    dp = build_dispatcher(config, db)
    await dp.feed_update(bot, status_update(-1001, "5-A sinf", admin_member()))
    await dp.feed_update(bot, status_update(-1002, "6-B sinf", admin_member()))
    await dp.feed_update(bot, status_update(-1003, "Bot admin emas", ChatMemberMember(user=BOT_USER)))
    assert len(await db.list_groups(only_targets=True)) == 2

    await dp.feed_update(bot, private(ADMIN, text="Ertaga dars yo'q"))
    # preview adminning o'ziga imzo bilan keldi
    preview = [r for r in session.sent_to(ADMIN_ID) if isinstance(r, SendMessage) and "Ertaga" in r.text]
    assert preview and preview[0].text.endswith("— Administrator: Ali Valiyev")
    assert not session.sent_to(-1001)  # tasdiqlashdan oldin hech narsa ketmaydi

    await dp.feed_update(bot, press(last_keyboard_data(session)))
    for chat_id in (-1001, -1002):
        sent = [r for r in session.sent_to(chat_id) if isinstance(r, SendMessage)]
        assert len(sent) == 1 and sent[0].text.startswith("Ertaga dars yo'q")
    assert not session.sent_to(-1003)
    report = [r for r in session.requests if isinstance(r, EditMessageText)][-1]
    assert "2 / 2" in report.text


async def test_double_click_sends_once(bot, session, db, config):
    dp = build_dispatcher(config, db)
    await dp.feed_update(bot, status_update(-1001, "5-A", admin_member()))
    await dp.feed_update(bot, private(ADMIN, text="Salom"))
    data = last_keyboard_data(session)
    await dp.feed_update(bot, press(data))
    await dp.feed_update(bot, press(data))
    assert len([r for r in session.sent_to(-1001) if isinstance(r, SendMessage)]) == 1


async def test_cancel(bot, session, db, config):
    dp = build_dispatcher(config, db)
    await dp.feed_update(bot, status_update(-1001, "5-A", admin_member()))
    await dp.feed_update(bot, private(ADMIN, text="Salom"))
    await dp.feed_update(bot, press(last_keyboard_data(session, idx=1)))
    assert not session.sent_to(-1001)


async def test_photo_is_copied_with_signature(bot, session, db, config):
    dp = build_dispatcher(config, db)
    await dp.feed_update(bot, status_update(-1001, "5-A", admin_member()))
    ph = [PhotoSize(file_id="f", file_unique_id="f", width=1, height=1)]
    await dp.feed_update(bot, private(ADMIN, photo=ph, caption="To'lov eslatmasi"))
    await dp.feed_update(bot, press(last_keyboard_data(session)))
    copies = [r for r in session.sent_to(-1001) if isinstance(r, CopyMessage)]
    assert len(copies) == 1 and copies[0].caption.endswith("— Administrator: Ali Valiyev")


async def test_group_added_by_stranger_needs_approval(bot, session, db, config):
    dp = build_dispatcher(config, db)
    await dp.feed_update(bot, status_update(-1009, "Begona guruh", admin_member(), actor=STRANGER))
    assert await db.list_groups(only_targets=True) == []
    # adminga tasdiqlash tugmasi bordi
    await dp.feed_update(bot, press(last_keyboard_data(session)))
    assert [g.chat_id for g in await db.list_groups(only_targets=True)] == [-1009]


async def test_kicked_group_is_deactivated(bot, session, db, config):
    dp = build_dispatcher(config, db)
    await dp.feed_update(bot, status_update(-1001, "5-A", admin_member()))
    await dp.feed_update(bot, status_update(-1002, "6-B", admin_member()))
    session.forbidden_chats.add(-1002)
    await dp.feed_update(bot, private(ADMIN, text="Salom"))
    await dp.feed_update(bot, press(last_keyboard_data(session)))
    report = [r for r in session.requests if isinstance(r, EditMessageText)][-1]
    assert "1 / 2" in report.text and "chiqarilgan" in report.text
    assert [g.chat_id for g in await db.list_groups(only_targets=True)] == [-1001]


async def test_bot_removed(bot, session, db, config):
    dp = build_dispatcher(config, db)
    await dp.feed_update(bot, status_update(-1001, "5-A", admin_member()))
    await dp.feed_update(bot, status_update(-1001, "5-A", ChatMemberLeft(user=BOT_USER), old=admin_member()))
    assert await db.list_groups() == []


async def test_stranger_in_private_gets_id_only(bot, session, db, config):
    dp = build_dispatcher(config, db)
    await dp.feed_update(bot, status_update(-1001, "5-A", admin_member()))
    await dp.feed_update(bot, private(STRANGER, text="hammaga salom"))
    assert not session.sent_to(-1001)
    reply = session.sent_to(STRANGER.id)[0]
    assert "222" in reply.text


async def test_register_command_in_group(bot, session, db, config):
    dp = build_dispatcher(config, db)
    upd = Update(
        update_id=next(_uid),
        message=Message(
            message_id=1, date=datetime.now(), chat=Chat(id=-1005, type="supergroup", title="Eski guruh"),
            from_user=ADMIN, text="/register",
        ),
    )
    await dp.feed_update(bot, upd)
    assert [g.title for g in await db.list_groups(only_targets=True)] == ["Eski guruh"]


async def test_album_is_collected_and_sent_as_one(bot, session, db, config, monkeypatch):
    import asyncio

    from aiogram.methods import SendMediaGroup

    monkeypatch.setattr(admin_handlers, "ALBUM_WAIT_SECONDS", 0.05)
    dp = build_dispatcher(config, db)
    await dp.feed_update(bot, status_update(-1001, "5-A", admin_member()))
    parts = [
        private(ADMIN, photo=[PhotoSize(file_id=f"f{i}", file_unique_id=f"f{i}", width=1, height=1)],
                media_group_id="alb", caption="Bayram" if i == 0 else None)
        for i in range(3)
    ]
    await asyncio.gather(*(dp.feed_update(bot, u) for u in parts))
    await dp.feed_update(bot, press(last_keyboard_data(session)))
    groups_sent = [r for r in session.sent_to(-1001) if isinstance(r, SendMediaGroup)]
    assert len(groups_sent) == 1 and len(groups_sent[0].media) == 3
    assert groups_sent[0].media[0].caption.endswith("— Administrator: Ali Valiyev")
