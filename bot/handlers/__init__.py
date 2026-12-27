from aiogram import Router

from bot.handlers import admin, consent_admin, grades, groups, links, parents

router = Router(name="root")
router.include_router(groups.router)
# QR-kod orqali ulanish: adminlar uchun ham ishlashi kerak, shuning uchun admin.py dan oldin
router.include_router(links.router)
router.include_router(grades.router)
# Admin buyruqlari va kartochka tugmalari (admin.py'dagi umumiy "e'lon" handleridan oldin)
router.include_router(consent_admin.router)
router.include_router(admin.router)
# Oxirida: ota-onalar (va ota-ona rejimidagi adminlar)
router.include_router(parents.router)
