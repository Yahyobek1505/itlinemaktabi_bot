"""Bot qo'shilgan guruhlarni avtomatik ro'yxatga olish.

Telegram botga "qaysi guruhlardasan" ro'yxatini bermaydi, shuning uchun bot holati
o'zgarganda (qo'shildi / admin qilindi / chiqarildi) buni bazaga yozib boramiz.

Xavfsizlik: e'lonlar faqat **tasdiqlangan** guruhlarga ketadi. Guruhni ADMIN_IDS dagi
odam qo'shsa yoki admin qilsa — avtomatik tasdiqlanadi. Boshqa odam qo'shsa, adminlarga
tasdiqlash tugmasi bilan xabar boradi.
"""
from __future__ import annotations

import html
import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus, ChatType
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    CallbackQuery,
    ChatMemberAdministrator,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from bot.config import Config
from bot.db.database import Database
from bot.filters import IsAdmin

log = logging.getLogger(__name__)

router = Router(name="groups")
router.my_chat_member.filter(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))

ADMIN_STATUSES = {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}
MEMBER_STATUSES = {ChatMemberStatus.MEMBER, ChatMemberStatus.RESTRICTED}
GONE_STATUSES = {ChatMemberStatus.LEFT, ChatMemberStatus.KICKED}


class GroupAction(CallbackData, prefix="grp"):
    action: str  # approve | reject
    chat_id: int


def _can_pin(member) -> bool:
    if isinstance(member, ChatMemberAdministrator):
        return bool(member.can_pin_messages) if member.can_pin_messages is not None else True
    return member.status == ChatMemberStatus.CREATOR


async def _notify_admins(bot: Bot, config: Config, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    for admin_id in config.admin_ids:
        try:
            await bot.send_message(admin_id, text, reply_markup=markup)
        except Exception as e:  # noqa: BLE001 — admin botni hali /start qilmagan bo'lishi mumkin
            log.info("Admin %s ga xabar yuborilmadi: %s", admin_id, e)


def _approve_kb(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Tasdiqlash", callback_data=GroupAction(action="approve", chat_id=chat_id).pack()
                ),
                InlineKeyboardButton(
                    text="🚫 Rad etish (bot chiqadi)",
                    callback_data=GroupAction(action="reject", chat_id=chat_id).pack(),
                ),
            ]
        ]
    )


@router.my_chat_member()
async def on_bot_status_changed(event: ChatMemberUpdated, bot: Bot, db: Database, config: Config) -> None:
    chat = event.chat
    new = event.new_chat_member
    old_status = event.old_chat_member.status
    title = chat.title or str(chat.id)
    actor_is_admin = bool(event.from_user and event.from_user.id in config.admin_ids)
    safe_title = html.escape(title)

    if new.status in GONE_STATUSES:
        await db.deactivate_group(chat.id)
        log.info("Bot guruhdan chiqarildi: %s (%s)", title, chat.id)
        await _notify_admins(bot, config, f"ℹ️ Bot guruhdan chiqarildi: <b>{safe_title}</b>")
        return

    is_admin = new.status in ADMIN_STATUSES
    existing = await db.get_group(chat.id)
    # Maktab admini qo'shsa/admin qilsa — tasdiqlangan; aks holda avvalgi holat saqlanadi
    approved = True if actor_is_admin else None
    await db.upsert_group(
        chat.id, title, chat.type, is_admin=is_admin, can_pin=_can_pin(new), active=True, approved=approved
    )
    log.info("Guruh holati: %s (%s) admin=%s actor_admin=%s", title, chat.id, is_admin, actor_is_admin)

    now_approved = actor_is_admin or bool(existing and existing.approved)
    was_admin = old_status in ADMIN_STATUSES

    if not now_approved:
        who = html.escape(event.from_user.full_name) if event.from_user else "noma'lum"
        await _notify_admins(
            bot,
            config,
            f"⚠️ Botni <b>{safe_title}</b> guruhiga <b>{who}</b> qo'shdi.\n"
            "Bu guruhga ham e'lonlar yuborilsinmi?",
            _approve_kb(chat.id),
        )
    elif is_admin and not was_admin:
        await _notify_admins(bot, config, f"✅ <b>{safe_title}</b> guruhi e'lonlar ro'yxatiga qo'shildi.")
    elif not is_admin:
        await _notify_admins(
            bot,
            config,
            f"ℹ️ Bot <b>{safe_title}</b> guruhida bor, lekin admin emas. "
            "E'lon yuborish uchun botni guruhda admin qiling.",
        )


@router.callback_query(GroupAction.filter(), IsAdmin())
async def on_group_action(query: CallbackQuery, callback_data: GroupAction, bot: Bot, db: Database) -> None:
    group = await db.get_group(callback_data.chat_id)
    title = html.escape(group.title) if group else str(callback_data.chat_id)
    if callback_data.action == "approve":
        await db.set_approved(callback_data.chat_id, True)
        text = f"✅ <b>{title}</b> tasdiqlandi."
        if group and not group.is_admin:
            text += " E'lon yuborish uchun botni u yerda admin qiling."
    else:
        await db.set_approved(callback_data.chat_id, False)
        try:
            await bot.leave_chat(callback_data.chat_id)
        except Exception as e:  # noqa: BLE001
            log.info("Guruhdan chiqib bo'lmadi: %s", e)
        await db.deactivate_group(callback_data.chat_id)
        text = f"🚫 <b>{title}</b> rad etildi, bot guruhdan chiqdi."
    if query.message:
        await query.message.edit_text(text)
    await query.answer()


# ---------- guruh ichidagi xabarlar ----------

group_msgs = Router(name="group_messages")
group_msgs.message.filter(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))


@group_msgs.message(Command("register"))
async def cmd_register(message: Message, bot: Bot, db: Database, config: Config) -> None:
    """Bot ishga tushishidan oldin qo'shilgan guruhlarni ro'yxatga olish uchun."""
    if not message.from_user or message.from_user.id not in config.admin_ids:
        if message.sender_chat and message.sender_chat.id == message.chat.id:
            await message.reply(
                "Siz anonim admin sifatida yozdingiz. /register ni o'z nomingizdan yozing "
                "(guruh sozlamalarida 'Anonim qolish'ni vaqtincha o'chiring)."
            )
        return  # begona odamlarga javob bermaymiz

    member = await bot.get_chat_member(message.chat.id, bot.id)
    is_admin = member.status in ADMIN_STATUSES
    await db.upsert_group(
        message.chat.id,
        message.chat.title or str(message.chat.id),
        message.chat.type,
        is_admin=is_admin,
        can_pin=_can_pin(member),
        active=True,
        approved=True,
    )
    if is_admin:
        await message.reply("✅ Guruh e'lonlar ro'yxatiga qo'shildi.")
    else:
        await message.reply("⚠️ Guruh ro'yxatga olindi, lekin bot admin emas. Botni admin qiling.")


@group_msgs.message(F.migrate_to_chat_id)
async def on_migrate(message: Message, db: Database) -> None:
    await db.migrate_group(message.chat.id, message.migrate_to_chat_id)


@group_msgs.message(F.new_chat_title)
async def on_title(message: Message, db: Database) -> None:
    await db.set_title(message.chat.id, message.new_chat_title)
