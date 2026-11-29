"""Administrator bo'lmagan foydalanuvchilar uchun."""
from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import Message

router = Router(name="public")
router.message.filter(F.chat.type == "private")


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    # ID ko'rsatiladi: yangi adminni .env dagi ADMIN_IDS ga qo'shish uchun kerak
    await message.answer(
        "Bu bot IT Line Maktabi ma'muriyatining e'lonlari uchun.\n"
        f"Sizning Telegram ID'ingiz: <code>{message.from_user.id}</code>"
    )
