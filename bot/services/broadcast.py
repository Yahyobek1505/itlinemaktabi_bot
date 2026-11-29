"""E'lonni barcha guruhlarga yuborish: Telegram limitlari, qayta urinish va hisobot."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramMigrateToChat,
    TelegramNetworkError,
    TelegramRetryAfter,
)

from bot.db.database import Database, Group
from bot.services.content import Payload, send_payload

log = logging.getLogger(__name__)

# Telegram: umumiy ~30 xabar/soniya. Ehtiyot uchun ~20 xabar/soniya tezlikda yuboramiz.
DELAY_PER_MESSAGE = 0.05
MAX_ATTEMPTS = 4

ProgressCallback = Callable[[int, int], Awaitable[None]]


@dataclass
class Failure:
    chat_id: int
    title: str
    reason: str


@dataclass
class BroadcastResult:
    broadcast_id: int
    total: int
    sent: int = 0
    failures: list[Failure] = field(default_factory=list)


def _humanize(err: Exception) -> str:
    text = str(err).lower()
    if isinstance(err, TelegramForbiddenError):
        return "bot guruhdan chiqarilgan"
    if "chat not found" in text:
        return "guruh topilmadi"
    if "not enough rights" in text or "have no rights" in text or "chat_write_forbidden" in text:
        return "botda xabar yozish huquqi yo'q"
    if "topic" in text and "closed" in text:
        return "guruh mavzusi (topic) yopiq"
    return str(err)[:200]


async def _send_with_retry(bot: Bot, db: Database, group: Group, payload: Payload) -> tuple[int, list[int]]:
    """(yakuniy chat_id, xabar ID'lari). Xato bo'lsa exception tashlaydi."""
    chat_id = group.chat_id
    attempt = 0
    while True:
        attempt += 1
        try:
            return chat_id, await send_payload(bot, chat_id, payload)
        except TelegramRetryAfter as e:
            if attempt >= MAX_ATTEMPTS:
                raise
            log.warning("Flood limit: %s soniya kutamiz (chat %s)", e.retry_after, chat_id)
            await asyncio.sleep(e.retry_after + 1)
        except TelegramMigrateToChat as e:
            if attempt >= MAX_ATTEMPTS:
                raise
            log.info("Guruh %s -> %s ga ko'chgan", chat_id, e.migrate_to_chat_id)
            await db.migrate_group(chat_id, e.migrate_to_chat_id)
            chat_id = e.migrate_to_chat_id
        except TelegramNetworkError:
            if attempt >= MAX_ATTEMPTS:
                raise
            await asyncio.sleep(2 * attempt)


async def run_broadcast(
    bot: Bot,
    db: Database,
    payload: Payload,
    admin_id: int,
    groups: list[Group],
    progress: ProgressCallback | None = None,
    progress_every: int = 10,
) -> BroadcastResult:
    broadcast_id = await db.create_broadcast(admin_id, len(groups))
    result = BroadcastResult(broadcast_id=broadcast_id, total=len(groups))

    for i, group in enumerate(groups, start=1):
        try:
            chat_id, message_ids = await _send_with_retry(bot, db, group, payload)
            result.sent += 1
            await db.add_broadcast_result(broadcast_id, chat_id, message_ids, None)
        except Exception as e:  # noqa: BLE001 — bitta guruhdagi xato qolganlarini to'xtatmasin
            reason = _humanize(e)
            log.warning("Guruh %s (%s) ga yuborilmadi: %s", group.chat_id, group.title, e)
            result.failures.append(Failure(group.chat_id, group.title, reason))
            await db.add_broadcast_result(broadcast_id, group.chat_id, [], reason)
            if isinstance(e, TelegramForbiddenError) or (
                isinstance(e, TelegramBadRequest) and "chat not found" in str(e).lower()
            ):
                await db.deactivate_group(group.chat_id)

        if progress and (i % progress_every == 0) and i < len(groups):
            try:
                await progress(i, len(groups))
            except Exception:  # noqa: BLE001
                pass
        await asyncio.sleep(DELAY_PER_MESSAGE * payload.message_count)

    await db.finish_broadcast(broadcast_id, result.sent, len(result.failures))
    return result
