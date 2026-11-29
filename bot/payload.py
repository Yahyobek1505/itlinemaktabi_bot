"""Admin xabaridan guruhlarga yuboriladigan "payload" tayyorlash va uni yuborish.

Payload — oddiy dict (FSM'da saqlanadi):
  {"kind": "text",  "html": ...}
  {"kind": "copy",  "from_chat_id": ..., "message_id": ..., "caption": ...}  # rasm, video, fayl...
  {"kind": "album", "items": [{"type": "photo", "file_id": ...}, ...], "caption": ...}
"""
from html import escape

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.types import (
    InputMediaAudio,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
)

from bot.config import settings

TEXT_LIMIT = 4096
CAPTION_LIMIT = 1024

# Imzo (caption) qo'shib nusxalash mumkin bo'lgan turlar
COPY_TYPES = {"photo", "video", "document", "audio", "voice", "animation"}
ALBUM_TYPES = {"photo": InputMediaPhoto, "video": InputMediaVideo,
               "document": InputMediaDocument, "audio": InputMediaAudio}


class PayloadError(Exception):
    pass


def signature(admin_name: str) -> str:
    """Imzoning oddiy matni (bo'sh bo'lishi mumkin)."""
    return settings.signature.replace("{name}", admin_name).strip()


def _join_html(body_html: str, sign: str) -> str:
    if not sign:
        return body_html
    sign_html = escape(sign, quote=False)
    return f"{body_html}\n\n{sign_html}" if body_html else sign_html


def _visible_len(body: str, sign: str) -> int:
    if not sign:
        return len(body)
    return len(body) + 2 + len(sign) if body else len(sign)


def _file_id(message: Message) -> str:
    if message.photo:
        return message.photo[-1].file_id
    media = getattr(message, message.content_type)
    return media.file_id


def preview_text(payload: dict, limit: int = 80) -> str:
    """Tarix ro'yxati uchun qisqa matn."""
    raw = payload.get("plain") or {"copy": "[media]", "album": "[albom]"}.get(payload["kind"], "")
    raw = " ".join(raw.split())
    return raw if len(raw) <= limit else raw[: limit - 1] + "…"


def build_single(message: Message, admin_name: str) -> dict:
    sign = signature(admin_name)

    if message.text is not None:
        if _visible_len(message.text, sign) > TEXT_LIMIT:
            raise PayloadError(
                f"Matn juda uzun: imzo bilan {TEXT_LIMIT} belgidan oshmasligi kerak."
            )
        return {"kind": "text", "html": _join_html(message.html_text, sign),
                "plain": message.text}

    if message.content_type in COPY_TYPES:
        caption = message.caption or ""
        if _visible_len(caption, sign) > CAPTION_LIMIT:
            raise PayloadError(
                f"Izoh (caption) juda uzun: imzo bilan {CAPTION_LIMIT} belgidan oshmasligi kerak."
            )
        return {
            "kind": "copy",
            "from_chat_id": message.chat.id,
            "message_id": message.message_id,
            "caption": _join_html(message.html_text if caption else "", sign),
            "plain": caption,
        }

    raise PayloadError(
        "Bu turdagi xabar qo'llab-quvvatlanmaydi. Matn, rasm, video, fayl, audio, "
        "ovozli xabar, GIF yoki albom yuboring."
    )


def build_album(messages: list[Message], admin_name: str) -> dict:
    sign = signature(admin_name)
    messages = sorted(messages, key=lambda m: m.message_id)

    items = []
    for m in messages:
        if m.content_type not in ALBUM_TYPES:
            raise PayloadError("Albomda faqat rasm, video, fayl yoki audio bo'lishi mumkin.")
        items.append({"type": m.content_type, "file_id": _file_id(m)})

    # Albom izohi birinchi elementga qo'yiladi
    with_caption = next((m for m in messages if m.caption), None)
    caption = with_caption.caption if with_caption else ""
    if _visible_len(caption, sign) > CAPTION_LIMIT:
        raise PayloadError(
            f"Izoh (caption) juda uzun: imzo bilan {CAPTION_LIMIT} belgidan oshmasligi kerak."
        )
    caption_html = _join_html(with_caption.html_text if with_caption else "", sign)
    return {"kind": "album", "items": items, "caption": caption_html, "plain": caption}


async def send_payload(bot: Bot, chat_id: int, payload: dict) -> list[int]:
    """Payload'ni bitta chatga yuboradi va yuborilgan message_id'larni qaytaradi."""
    kind = payload["kind"]

    if kind == "text":
        msg = await bot.send_message(chat_id, payload["html"], parse_mode=ParseMode.HTML)
        return [msg.message_id]

    if kind == "copy":
        result = await bot.copy_message(
            chat_id,
            payload["from_chat_id"],
            payload["message_id"],
            caption=payload["caption"] or None,
            parse_mode=ParseMode.HTML,
        )
        return [result.message_id]

    if kind == "album":
        media = []
        for i, item in enumerate(payload["items"]):
            cls = ALBUM_TYPES[item["type"]]
            if i == 0 and payload["caption"]:
                media.append(cls(media=item["file_id"], caption=payload["caption"],
                                 parse_mode=ParseMode.HTML))
            else:
                media.append(cls(media=item["file_id"]))
        msgs = await bot.send_media_group(chat_id, media)
        return [m.message_id for m in msgs]

    raise ValueError(f"Noma'lum payload turi: {kind}")
