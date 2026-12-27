"""Ishga tushirish: python -m bot.main  (polling rejimi, VPS uchun)"""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
)

from bot import cards, daily, platform
from bot.config import settings
from bot.db import init_db
from bot.state import load_test_mode
from bot.handlers import router

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("itline_bot")
log.setLevel(logging.INFO)


async def _set_commands(bot: Bot) -> None:
    # Ota-onalar menyuda faqat shularni ko'radi
    await bot.set_my_commands(
        [BotCommand(command="start", description="Boshlash"),
         BotCommand(command="baholar", description="Farzandim baholari va davomati"),
         BotCommand(command="stop", description="Farzandimdan uzilish")],
        scope=BotCommandScopeAllPrivateChats(),
    )
    # Admin buyruqlari faqat adminlarning o'z chatida ko'rinadi
    admin_commands = [
        BotCommand(command="groups", description="Guruhlar ro'yxati"),
        BotCommand(command="history", description="Oxirgi e'lonlar"),
        BotCommand(command="stats", description="Ota-onalar tasdig'i statistikasi"),
        BotCommand(command="pending", description="Telefon orqali kutilayotganlar"),
        BotCommand(command="topilmadi", description="Platformada topilmagan tasdiqlar"),
        BotCommand(command="export", description="Excel hisobot"),
        BotCommand(command="setrules", description="Qoidalarni yuklash"),
        BotCommand(command="otaona", description="Ota-ona sifatida sinash"),
        BotCommand(command="cancel", description="Bekor qilish"),
        BotCommand(command="help", description="Yordam"),
    ]
    for admin_id in settings.admin_ids:
        try:
            await bot.set_my_commands(admin_commands, scope=BotCommandScopeChat(chat_id=admin_id))
        except Exception:
            # Admin botga hali /start bosmagan bo'lsa Telegram rad etadi
            log.warning("Admin %s uchun buyruqlar menyusini o'rnatib bo'lmadi", admin_id)
    await bot.set_my_commands(
        [BotCommand(command="register", description="Guruhni ro'yxatga olish (adminlar)")],
        scope=BotCommandScopeAllGroupChats(),
    )


async def _notify_cancelled(bot: Bot, items) -> None:
    from bot.handlers.consent_admin import notify_cancelled

    for consent, reason in items:
        await notify_cancelled(bot, consent.parent_id, reason)


async def main() -> None:
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    await init_db()
    await load_test_mode()
    try:
        await _set_commands(bot)
    except Exception:
        log.exception("Buyruqlar menyusini o'rnatib bo'lmadi")

    await bot.delete_webhook(drop_pending_updates=False)
    log.info("Bot ishga tushdi, adminlar soni: %d", len(settings.admin_ids))
    log.info("Platforma: %s", settings.platform_url if platform.enabled() else "ulanmagan")
    # Platforma bog'lay olmagan tasdiq — adminlarga darhol «qaytarish» tugmasi bilan ogohlantirish
    platform.on_not_found = lambda items: cards.alert_not_found(bot, items)
    platform.on_cancelled = lambda items: _notify_cancelled(bot, items)
    # Fon vazifasi: yuborilmagan tasdiqlarni platformaga qayta yuborish va kunlik hisobot
    background = asyncio.create_task(daily.run(bot))
    try:
        # my_chat_member yangilanishlari aniq so'ralishi kerak (guruhga qo'shilish/admin qilinish)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        background.cancel()


if __name__ == "__main__":
    asyncio.run(main())
