"""Admin yuborgan xabar(lar)ni istalgan guruhga qayta yuboriladigan "Payload"ga aylantirish.

- Matn: HTML ko'rinishida qayta yuboriladi, oxiriga imzo qo'shiladi.
- Bitta media (rasm, video, fayl, audio, ovozli xabar, GIF): copy_message + imzoli caption.
- Albom: send_media_group, imzo caption'ga qo'shiladi.
- Caption qo'yib bo'lmaydigan xabarlar (stiker, video-xabar, joylashuv, kontakt, so'rovnoma):
  imzosiz copy_message.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Literal

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.types import (
    InputMediaAudio,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
    LinkPreviewOptions,
    Message,
)

TEXT_LIMIT = 4096
CAPTION_LIMIT = 1024

CAPTION_TYPES = ("photo", "video", "document", "audio", "voice", "animation")


class ContentError(Exception):
    """Admin'ga ko'rsatiladigan tushunarli xato."""


def utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def render_signature(template: str, name: str) -> str:
    return template.replace("{name}", name)


@dataclass
class AlbumItem:
    kind: Literal["photo", "video", "document", "audio"]
    file_id: str
    caption_html: str | None
    has_spoiler: bool = False


@dataclass
class Payload:
    kind: Literal["text", "copy", "album"]
    from_chat_id: int
    message_id: int | None = None
    # text uchun to'liq matn, copy uchun yangi caption (None — asl caption saqlanadi)
    html: str | None = None
    album: list[AlbumItem] = field(default_factory=list)
    link_preview_options: LinkPreviewOptions | None = None
    show_caption_above_media: bool | None = None
    has_signature: bool = False

    @property
    def message_count(self) -> int:
        return len(self.album) if self.kind == "album" else 1


def _content_type(message: Message) -> str:
    for kind in ("text", *CAPTION_TYPES):
        if getattr(message, kind, None):
            return kind
    return "other"


def _append(html_body: str | None, signature: str | None) -> str | None:
    if not signature:
        return html_body
    sig = html.escape(signature)
    return f"{html_body}\n\n{sig}" if html_body else sig


def _plain(message: Message) -> str:
    return message.text or message.caption or ""


def build_payload(message: Message, signature: str | None) -> Payload:
    kind = _content_type(message)

    if kind == "text":
        if signature and utf16_len(message.text) + 2 + utf16_len(signature) > TEXT_LIMIT:
            raise ContentError(
                "Matn juda uzun: imzo bilan birga 4096 belgidan oshib ketadi. Matnni biroz qisqartiring."
            )
        return Payload(
            kind="text",
            from_chat_id=message.chat.id,
            message_id=message.message_id,
            html=_append(message.html_text, signature),
            link_preview_options=message.link_preview_options,
            has_signature=bool(signature),
        )

    if kind in CAPTION_TYPES:
        if not signature:
            return Payload(kind="copy", from_chat_id=message.chat.id, message_id=message.message_id)
        if utf16_len(_plain(message)) + 2 + utf16_len(signature) > CAPTION_LIMIT:
            raise ContentError(
                "Izoh (caption) juda uzun: imzo bilan birga 1024 belgidan oshib ketadi. "
                "Izohni qisqartiring yoki matnni alohida xabar qilib yuboring."
            )
        return Payload(
            kind="copy",
            from_chat_id=message.chat.id,
            message_id=message.message_id,
            html=_append(message.html_text if message.caption else None, signature),
            show_caption_above_media=message.show_caption_above_media,
            has_signature=True,
        )

    # stiker, video-xabar, joylashuv va h.k. — imzo qo'yib bo'lmaydi
    return Payload(kind="copy", from_chat_id=message.chat.id, message_id=message.message_id)


def build_album_payload(messages: list[Message], signature: str | None) -> Payload:
    messages = sorted(messages, key=lambda m: m.message_id)
    items: list[AlbumItem] = []
    for m in messages:
        caption = m.html_text if m.caption else None
        if m.photo:
            items.append(AlbumItem("photo", m.photo[-1].file_id, caption, bool(m.has_media_spoiler)))
        elif m.video:
            items.append(AlbumItem("video", m.video.file_id, caption, bool(m.has_media_spoiler)))
        elif m.document:
            items.append(AlbumItem("document", m.document.file_id, caption))
        elif m.audio:
            items.append(AlbumItem("audio", m.audio.file_id, caption))
        else:
            raise ContentError("Albomda qo'llab-quvvatlanmaydigan fayl bor.")

    if signature:
        # imzoni izohi bor birinchi elementga, bo'lmasa birinchi elementga qo'shamiz
        idx = next((i for i, it in enumerate(items) if it.caption_html), 0)
        plain = _plain(messages[idx])
        if utf16_len(plain) + 2 + utf16_len(signature) > CAPTION_LIMIT:
            raise ContentError("Albom izohi juda uzun: imzo bilan birga 1024 belgidan oshadi.")
        items[idx].caption_html = _append(items[idx].caption_html, signature)

    return Payload(
        kind="album",
        from_chat_id=messages[0].chat.id,
        album=items,
        has_signature=bool(signature),
    )


def _input_media(item: AlbumItem):
    common = {"media": item.file_id, "caption": item.caption_html, "parse_mode": ParseMode.HTML}
    if item.kind == "photo":
        return InputMediaPhoto(**common, has_spoiler=item.has_spoiler)
    if item.kind == "video":
        return InputMediaVideo(**common, has_spoiler=item.has_spoiler)
    if item.kind == "document":
        return InputMediaDocument(**common)
    return InputMediaAudio(**common)


async def send_payload(bot: Bot, chat_id: int, payload: Payload) -> list[int]:
    """Payload'ni chat'ga yuboradi va yuborilgan xabar ID'larini qaytaradi."""
    if payload.kind == "text":
        msg = await bot.send_message(
            chat_id,
            payload.html or "",
            parse_mode=ParseMode.HTML,
            link_preview_options=payload.link_preview_options,
        )
        return [msg.message_id]

    if payload.kind == "copy":
        if payload.html is not None:
            res = await bot.copy_message(
                chat_id,
                payload.from_chat_id,
                payload.message_id,
                caption=payload.html,
                parse_mode=ParseMode.HTML,
                show_caption_above_media=payload.show_caption_above_media,
            )
        else:
            res = await bot.copy_message(chat_id, payload.from_chat_id, payload.message_id)
        return [res.message_id]

    msgs = await bot.send_media_group(chat_id, [_input_media(i) for i in payload.album])
    return [m.message_id for m in msgs]
