from aiogram import Router

from bot.handlers import admin, groups, public

router = Router(name="root")
router.include_router(groups.router)
router.include_router(admin.router)
# Oxirida: admin bo'lmaganlar uchun
router.include_router(public.router)
