"""Vercel (serverless) uchun kirish nuqtasi: Telegram webhook, cron va bir martalik sozlash.

Manzillar (Vercel hammasini asl yo'li bilan api/index.py orqali shu ilovaga uzatadi, rewrite yo'q):
  POST /api/webhook   — Telegram yangilanishlari. Sarlavha: X-Telegram-Bot-Api-Secret-Token = WEBHOOK_SECRET
  GET  /api/cron/report — kunlik hisobot (Vercel Cron, kuniga bir marta, 15:00 UTC = 20:00 Toshkent)
  GET  /api/cron/sync   — platformani so'rash (ixtiyoriy tashqi taymer, masalan har 10 daqiqada)
  GET  /api/setup     — jadvallarni yaratish, buyruqlar menyusi va webhook'ni o'rnatish (deploydan keyin bir marta)
  GET  /api/release   — shu token bilan o'rnatilgan buyruqlar menyusini olib tashlash (webhook'ga tegmaydi)
  GET  /api/health    — tekshiruv
Cron va setup: Authorization: Bearer <CRON_SECRET> (Vercel Cron shu sarlavhani o'zi qo'shadi).

Polling rejimi (VPS, lokal) avvalgidek: python -m bot.main
"""
import asyncio
import hmac
import json
import logging
from urllib.parse import parse_qs

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import Update

from bot import cards, daily, platform
from bot.config import settings
from bot.db import init_db
from bot.handlers import router
from bot.state import DbStorage, load_test_mode

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("itline_bot")
log.setLevel(logging.INFO)

dp = Dispatcher(storage=DbStorage())
dp.include_router(router)


@dp.update.outer_middleware()
async def _load_state(handler, event, data):
    # Ota-ona rejimidagi adminlar ro'yxati bazadan (xotira so'rovlar orasida saqlanmaydi)
    await load_test_mode()
    return await handler(event, data)


_db_ready = False
_db_lock = asyncio.Lock()


async def _ensure_db() -> None:
    global _db_ready
    if _db_ready:
        return
    async with _db_lock:
        if not _db_ready:
            await init_db()
            _db_ready = True


def _new_bot() -> Bot:
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

    async def notify_cancelled(items):
        from bot.handlers.consent_admin import notify_cancelled as notify

        for consent, reason in items:
            await notify(bot, consent.parent_id, reason)

    platform.on_not_found = lambda items: cards.alert_not_found(bot, items)
    platform.on_cancelled = notify_cancelled
    return bot


def _secret_ok(given: str | None, expected: str) -> bool:
    return bool(expected) and given is not None and hmac.compare_digest(given, expected)


async def handle_update(body: bytes) -> None:
    await _ensure_db()
    bot = _new_bot()
    try:
        update = Update.model_validate(json.loads(body), context={"bot": bot})
        kind = update.event_type
        user = getattr(update.event, "from_user", None)
        log.info("Telegram: %s #%s, foydalanuvchi %s", kind, update.update_id, user.id if user else "-")
        await dp.feed_update(bot, update)
        # Tasdiq platformaga javobdan oldin yuboriladi (serverless'da fon vazifasi to'xtatilishi mumkin)
        if not await platform.run_requested_sync():
            await daily.poll_if_due()
    finally:
        await bot.session.close()


async def handle_cron(job: str) -> dict:
    await _ensure_db()
    bot = _new_bot()
    try:
        if job == "report":
            return {"report_sent": await daily.report_if_due(bot), "polled": await daily.poll_if_due(force=True)}
        if job == "sync":
            return {"polled": await daily.poll_if_due()}
        return {"error": "job=report yoki job=sync"}
    finally:
        await bot.session.close()


async def handle_setup(base_url: str) -> dict:
    from bot.main import _set_commands

    await init_db()
    bot = _new_bot()
    try:
        url = f"{base_url}/api/webhook"
        await bot.set_webhook(url, secret_token=settings.webhook_secret,
                              allowed_updates=dp.resolve_used_update_types(), drop_pending_updates=False)
        try:
            await _set_commands(bot)
        except Exception:
            log.exception("Buyruqlar menyusini o'rnatib bo'lmadi")
        info = await bot.get_webhook_info()
        me = await bot.get_me()
        return {"ok": True, "bot": f"@{me.username}", "webhook": info.url,
                "pending_updates": info.pending_update_count, "last_error": info.last_error_message}
    finally:
        await bot.session.close()


async def handle_release() -> dict:
    """Shu token bilan o'rnatilgan buyruqlar menyusini (set_my_commands) olib tashlaydi.
    Webhook'ga tegmaydi — token boshqa botniki bo'lib chiqsa, o'sha botni qaytarishda ishlatiladi."""
    from aiogram.types import BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats, BotCommandScopeChat

    bot = _new_bot()
    try:
        scopes = [BotCommandScopeAllPrivateChats(), BotCommandScopeAllGroupChats()]
        scopes += [BotCommandScopeChat(chat_id=a) for a in sorted(settings.admin_ids)]
        removed = 0
        for scope in scopes:
            try:
                await bot.delete_my_commands(scope=scope)
                removed += 1
            except Exception:
                log.warning("Buyruqlarni o'chirib bo'lmadi: %s", scope)
        me = await bot.get_me()
        return {"ok": True, "bot": f"@{me.username}", "scopes_cleared": removed}
    finally:
        await bot.session.close()


# --- minimal ASGI ilova (Vercel Python runtime `app` ni topadi)

async def _read_body(receive) -> bytes:
    body = b""
    while True:
        msg = await receive()
        body += msg.get("body", b"")
        if not msg.get("more_body"):
            return body


async def _send_json(send, status: int, payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json; charset=utf-8")]})
    await send({"type": "http.response.body", "body": data})


async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        while True:
            msg = await receive()
            if msg["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif msg["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return
    if scope["type"] != "http":
        return
    path = scope.get("path", "").rstrip("/")
    method = scope.get("method", "GET")
    if path != "/api/webhook":
        log.info("So'rov: %s %s", method, path)
    headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
    query = {k: v[0] for k, v in parse_qs(scope.get("query_string", b"").decode()).items()}
    bearer = headers.get("authorization", "").removeprefix("Bearer ").strip() or None

    try:
        if path == "/api/webhook" and method == "POST":
            if not _secret_ok(headers.get("x-telegram-bot-api-secret-token"), settings.webhook_secret):
                return await _send_json(send, 403, {"error": "forbidden"})
            body = await _read_body(receive)
            try:
                await handle_update(body)
            except Exception:
                # 200 qaytaramiz: aks holda Telegram bir xil yangilanishni qayta-qayta yuboradi
                log.exception("Yangilanishni qayta ishlashda xato")
            return await _send_json(send, 200, {"ok": True})

        if path == "/api/cron" or path.startswith("/api/cron/"):
            if not _secret_ok(bearer, settings.cron_secret):
                return await _send_json(send, 403, {"error": "forbidden"})
            job = path.removeprefix("/api/cron").strip("/") or query.get("job", "sync")
            return await _send_json(send, 200, await handle_cron(job))

        if path == "/api/setup":
            if not _secret_ok(bearer or query.get("key"), settings.cron_secret):
                return await _send_json(send, 403, {"error": "forbidden"})
            if not settings.webhook_secret:
                return await _send_json(send, 500, {"error": "WEBHOOK_SECRET o'rnatilmagan"})
            host = headers.get("x-forwarded-host") or headers.get("host", "")
            result = await handle_setup(f"https://{host}")
            log.info("Webhook o'rnatildi: %s -> %s", result.get("bot"), result.get("webhook"))
            return await _send_json(send, 200, result)

        if path == "/api/release":
            if not _secret_ok(bearer or query.get("key"), settings.cron_secret):
                return await _send_json(send, 403, {"error": "forbidden"})
            result = await handle_release()
            log.info("Buyruqlar menyusi tozalandi: %s", result.get("bot"))
            return await _send_json(send, 200, result)

        if path in ("/api/health", ""):
            return await _send_json(send, 200, {"ok": True, "serverless": settings.serverless})

        log.warning("Noma'lum manzil: %s %s", method, path)
        return await _send_json(send, 404, {"error": "not found", "path": path})
    except Exception as e:
        log.exception("So'rovni bajarib bo'lmadi: %s", path)
        return await _send_json(send, 500, {"error": type(e).__name__})
