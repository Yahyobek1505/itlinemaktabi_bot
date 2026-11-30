from aiogram.filters import Filter

from bot.config import in_admin_mode, is_admin


class AdminMode(Filter):
    """Admin, va hozir ota-ona rejimini sinab ko'rmayapti."""

    async def __call__(self, event) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and in_admin_mode(user.id)


class ParentMode(Filter):
    """Oddiy foydalanuvchi (ota-ona) yoki ota-ona rejimidagi admin."""

    async def __call__(self, event) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and not in_admin_mode(user.id)


class IsAdmin(Filter):
    async def __call__(self, event) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and is_admin(user.id)
