from __future__ import annotations

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message

from bot.config import Config


class IsAdmin(BaseFilter):
    """Foydalanuvchi .env dagi ADMIN_IDS ro'yxatida bo'lsa o'tkazadi."""

    async def __call__(self, event: Message | CallbackQuery, config: Config) -> bool:
        user = event.from_user
        return bool(user and user.id in config.admin_ids)
