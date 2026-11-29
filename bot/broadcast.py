"""Payload'ni barcha guruhlarga yuborish."""
import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramMigrateToChat,
    TelegramRetryAfter,
)

from bot import groups
from bot.config import settings
from bot.db import Session
from bot.models import Broadcast, Delivery, utcnow
from bot.payload import preview_text, send_payload

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
GONE_MARKERS = ("chat not found", "group chat was deactivated", "bot was kicked")


@dataclass
class Result:
    broadcast_id: int
    total: int
    sent: int = 0
    failures: list[tuple[str, str]] = field(default_factory=list)  # (guruh nomi, sabab)


async def deliver(bot: Bot, chat_id: int, payload: dict) -> tuple[int, list[int], str | None]:
    """Bitta guruhga yuboradi. Qaytaradi: (yakuniy chat_id, message_id'lar, xato yoki None)."""
    for _ in range(MAX_ATTEMPTS):
        try:
            return chat_id, await send_payload(bot, chat_id, payload), None
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramMigrateToChat as e:
            await groups.migrate(chat_id, e.migrate_to_chat_id)
            chat_id = e.migrate_to_chat_id
        except TelegramForbiddenError:
            await groups.deactivate(chat_id)
            return chat_id, [], "bot guruhdan chiqarilgan"
        except TelegramBadRequest as e:
            text = e.message.lower()
            if any(marker in text for marker in GONE_MARKERS):
                await groups.deactivate(chat_id)
                return chat_id, [], "guruh topilmadi"
            if "not enough rights" in text or "have no rights" in text:
                return chat_id, [], "botda xabar yozish huquqi yo'q"
            return chat_id, [], e.message[:200]
        except TelegramAPIError as e:
            return chat_id, [], e.message[:200]
    return chat_id, [], "Telegram juda ko'p kutishni so'radi"


async def broadcast(
    bot: Bot,
    payload: dict,
    admin_id: int,
    admin_name: str,
    on_progress: Callable[[int, int], Awaitable[None]] | None = None,
) -> Result:
    targets = await groups.target_groups()

    async with Session() as session:
        record = Broadcast(
            admin_id=admin_id,
            admin_name=admin_name[:255],
            kind=payload["kind"],
            preview=preview_text(payload, 200),
            total=len(targets),
        )
        session.add(record)
        await session.commit()
        broadcast_id = record.id

    result = Result(broadcast_id=broadcast_id, total=len(targets))
    deliveries = []
    for i, group in enumerate(targets, start=1):
        chat_id, message_ids, error = await deliver(bot, group.chat_id, payload)
        deliveries.append(Delivery(
            broadcast_id=broadcast_id,
            chat_id=chat_id,
            message_ids=",".join(map(str, message_ids)),
            ok=error is None,
            error=error,
        ))
        if error is None:
            result.sent += 1
        else:
            result.failures.append((group.title or str(group.chat_id), error))
            log.warning("Guruhga yuborilmadi %s: %s", group.chat_id, error)
        if on_progress is not None:
            await on_progress(i, len(targets))
        if i < len(targets):
            await asyncio.sleep(settings.send_delay)

    async with Session() as session:
        record = await session.get(Broadcast, broadcast_id)
        record.sent = result.sent
        record.failed = len(result.failures)
        record.finished_at = utcnow()
        session.add_all(deliveries)
        await session.commit()

    return result
