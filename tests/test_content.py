from datetime import datetime

import pytest
from aiogram.types import Chat, Message, MessageEntity, PhotoSize, Sticker, User

from bot.services.content import ContentError, build_album_payload, build_payload

CHAT = Chat(id=111, type="private")
USER = User(id=111, is_bot=False, first_name="Ali")
SIG = "— Administrator: Ali <Valiyev>"


def msg(**kw) -> Message:
    return Message(message_id=kw.pop("message_id", 1), date=datetime.now(), chat=CHAT, from_user=USER, **kw)


def photo(fid="f1"):
    return [PhotoSize(file_id=fid, file_unique_id=fid, width=10, height=10)]


def test_text_keeps_formatting_and_adds_escaped_signature():
    m = msg(text="Ertaga dars yo'q", entities=[MessageEntity(type="bold", offset=0, length=6)])
    p = build_payload(m, SIG)
    assert p.kind == "text"
    assert p.html == "<b>Ertaga</b> dars yo'q\n\n— Administrator: Ali &lt;Valiyev&gt;"
    assert p.has_signature


def test_text_without_signature():
    p = build_payload(msg(text="Salom & xayr"), None)
    assert p.html == "Salom &amp; xayr"
    assert not p.has_signature


def test_text_too_long():
    with pytest.raises(ContentError):
        build_payload(msg(text="a" * 4090), SIG)


def test_photo_with_caption():
    p = build_payload(msg(photo=photo(), caption="To'lov"), SIG)
    assert p.kind == "copy"
    assert p.html.startswith("To'lov\n\n— Administrator")


def test_photo_without_caption_gets_signature_only():
    p = build_payload(msg(photo=photo()), SIG)
    assert p.html == "— Administrator: Ali &lt;Valiyev&gt;"


def test_photo_without_signature_is_plain_copy():
    p = build_payload(msg(photo=photo(), caption="x"), None)
    assert p.kind == "copy" and p.html is None


def test_sticker_cannot_have_signature():
    st = Sticker(file_id="s", file_unique_id="s", type="regular", width=1, height=1, is_animated=False, is_video=False)
    p = build_payload(msg(sticker=st), SIG)
    assert p.kind == "copy" and p.html is None and not p.has_signature


def test_album_signature_goes_to_captioned_item():
    parts = [
        msg(message_id=2, photo=photo("b"), caption="Bayram", media_group_id="g"),
        msg(message_id=1, photo=photo("a"), media_group_id="g"),
    ]
    p = build_album_payload(parts, SIG)
    assert [i.file_id for i in p.album] == ["a", "b"]  # tartib message_id bo'yicha
    assert p.album[0].caption_html is None
    assert p.album[1].caption_html.startswith("Bayram\n\n— Administrator")
    assert p.message_count == 2
