"""Botni ishga tushirish.

WEBHOOK_HOST to'ldirilgan bo'lsa — webhook (serverda, nginx orqasida).
Bo'sh bo'lsa — polling (lokal sinov uchun).
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, BotCommandScopeAllPrivateChats
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

from bot.config import Config, load_config
from bot.db.database import Database
from bot.handlers import admin, groups

log = logging.getLogger("bot")


def build_dispatcher(config: Config, db: Database) -> Dispatcher:
    dp = Dispatcher()
    dp["config"] = config
    dp["db"] = db
    # Tartib muhim: admin routeri "public"dan oldin turishi kerak
    dp.include_routers(groups.router, groups.group_msgs, admin.router, admin.public)
    return dp


async def _set_commands(bot: Bot) -> None:
    await bot.set_my_commands(
        [
            BotCommand(command="groups", description="E'lon boradigan guruhlar"),
            BotCommand(command="cancel", description="E'lonni bekor qilish"),
            BotCommand(command="help", description="Yordam"),
        ],
        scope=BotCommandScopeAllPrivateChats(),
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = load_config()
    db = Database(config.db_path)
    bot = Bot(config.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher(config, db)

    async def on_startup() -> None:
        await db.connect()
        await _set_commands(bot)
        if config.use_webhook:
            await bot.set_webhook(
                config.webhook_url,
                secret_token=config.webhook_secret,
                allowed_updates=dp.resolve_used_update_types(),
            )
            log.info("Webhook o'rnatildi: %s", config.webhook_url)

    async def on_shutdown() -> None:
        await db.close()

    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    if config.use_webhook:
        app = web.Application()
        SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=config.webhook_secret).register(
            app, path=config.webhook_path
        )
        app.router.add_get("/health", lambda _: web.Response(text="ok"))
        setup_application(app, dp, bot=bot)
        web.run_app(app, host=config.web_host, port=config.web_port)
    else:
        log.info("Polling rejimida ishga tushmoqda")

        async def run_polling() -> None:
            await bot.delete_webhook(drop_pending_updates=False)
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

        asyncio.run(run_polling())


if __name__ == "__main__":
    main()
