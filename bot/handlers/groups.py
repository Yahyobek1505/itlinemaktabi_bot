"""Bot guruhga qo'shilishi, admin qilinishi, chiqarilishi va /register."""
import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus
from aiogram.filters import Command
from aiogram.types import ChatMemberUpdated, Message

from bot import groups
from bot.config import is_admin, settings

log = logging.getLogger(__name__)

GROUP_TYPES = {"group", "supergroup"}

router = Router(name="groups")
router.my_chat_member.filter(F.chat.type.in_(GROUP_TYPES))
router.message.filter(F.chat.type.in_(GROUP_TYPES))


async def _notify_admins(bot: Bot, text: str) -> None:
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(admin_id, text)
        except Exception:
            # Admin botga hali /start bosmagan bo'lishi mumkin
            pass


@router.my_chat_member()
async def on_bot_status(event: ChatMemberUpdated, bot: Bot) -> None:
    status = event.new_chat_member.status
    title = escape(event.chat.title or str(event.chat.id))

    if status in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED):
        await groups.deactivate(event.chat.id)
        await _notify_admins(bot, f"➖ Bot <b>{title}</b> guruhidan chiqarildi.")
        return

    became_admin = status == ChatMemberStatus.ADMINISTRATOR
    await groups.upsert(event.chat.id, event.chat.title or "", became_admin)
    if became_admin:
        await _notify_admins(bot, f"✅ <b>{title}</b> — bot admin. E'lonlar shu guruhga ham boradi.")
    else:
        await _notify_admins(
            bot,
            f"⚠️ Bot <b>{title}</b> guruhiga qo'shildi, lekin admin emas.\n"
            "E'lonlar bu guruhga borishi uchun botni admin qiling.",
        )


async def _is_group_admin(message: Message, bot: Bot) -> bool:
    # Anonim admin guruh nomidan yozadi
    if message.sender_chat and message.sender_chat.id == message.chat.id:
        return True
    user = message.from_user
    if user is None:
        return False
    if is_admin(user.id):
        return True
    member = await bot.get_chat_member(message.chat.id, user.id)
    return member.status in (ChatMemberStatus.CREATOR, ChatMemberStatus.ADMINISTRATOR)


@router.message(Command("register"))
async def register(message: Message, bot: Bot) -> None:
    """Bot qo'shilganidan oldin turgan guruhni qo'lda ro'yxatga olish."""
    if not await _is_group_admin(message, bot):
        return
    me = await bot.get_chat_member(message.chat.id, bot.id)
    bot_is_admin = me.status == ChatMemberStatus.ADMINISTRATOR
    await groups.upsert(message.chat.id, message.chat.title or "", bot_is_admin)
    if bot_is_admin:
        await message.reply("✅ Guruh ro'yxatga olindi. E'lonlar shu yerga ham keladi.")
    else:
        await message.reply(
            "⚠️ Guruh ro'yxatga olindi, lekin bot admin emas. "
            "E'lonlar kelishi uchun botni admin qiling."
        )


@router.message(F.migrate_to_chat_id)
async def on_migrate(message: Message) -> None:
    await groups.migrate(message.chat.id, message.migrate_to_chat_id)


@router.message(F.new_chat_title)
async def on_title(message: Message) -> None:
    await groups.set_title(message.chat.id, message.new_chat_title)
