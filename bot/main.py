"""Ishga tushirish: python -m bot.main  (polling rejimi, VPS uchun)"""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats

from bot.config import settings
from bot.db import init_db
from bot.handlers import router

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("itline_bot")
log.setLevel(logging.INFO)


async def _set_commands(bot: Bot) -> None:
    await bot.set_my_commands(
        [
            BotCommand(command="groups", description="Guruhlar ro'yxati"),
            BotCommand(command="history", description="Oxirgi e'lonlar"),
            BotCommand(command="cancel", description="E'lonni bekor qilish"),
            BotCommand(command="help", description="Yordam"),
        ],
        scope=BotCommandScopeAllPrivateChats(),
    )
    await bot.set_my_commands(
        [BotCommand(command="register", description="Guruhni ro'yxatga olish (adminlar)")],
        scope=BotCommandScopeAllGroupChats(),
    )


async def main() -> None:
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    await init_db()
    try:
        await _set_commands(bot)
    except Exception:
        log.exception("Buyruqlar menyusini o'rnatib bo'lmadi")

    await bot.delete_webhook(drop_pending_updates=False)
    log.info("Bot ishga tushdi, adminlar soni: %d", len(settings.admin_ids))
    # my_chat_member yangilanishlari aniq so'ralishi kerak (guruhga qo'shilish/admin qilinish)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
