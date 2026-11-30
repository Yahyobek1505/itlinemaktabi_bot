"""Ichki tartib qoidalari: docx'dan Telegram matni olish va joriy versiyani saqlash."""
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from html import escape as _escape

from sqlalchemy import func, select

from bot.db import Session
from bot.models import Rules

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PART_LIMIT = 3500
# Shu so'z bilan boshlangan qismdan keyingisi qog'oz imzo uchun — botda tasdiq o'zi so'raladi
STOP_MARKERS = ("TANISHDIM VA ROZIMAN",)


def escape(text: str) -> str:
    return _escape(text, quote=False)


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter(f"{W}t")).strip()


def _style(p) -> str:
    st = p.find(f"{W}pPr/{W}pStyle")
    return st.get(f"{W}val", "") if st is not None else ""


def _is_list(p) -> bool:
    return p.find(f"{W}pPr/{W}numPr") is not None


def _table(tbl) -> list[str]:
    rows = []
    for tr in tbl.iter(f"{W}tr"):
        rows.append([_text(tc) for tc in tr.findall(f"{W}tc")])
    if not rows:
        return []
    # Imzo uchun jadval (qog'oz nusxa uchun) botda kerak emas
    if any("Imzo" in cell for row in rows for cell in row):
        return []
    header, lines = rows[0], []
    for row in rows[1:]:
        cells = [c for c in row if c]
        if not cells:
            continue
        if len(row) == 1 or len(cells) == 1:
            # Birlashtirilgan katak — bo'lim sarlavhasi (masalan "1-DARAJA ...")
            lines.append(f"\n<b>{escape(cells[0])}</b>")
            continue
        item = [f"▪️ <b>{escape(row[0])}</b>"]
        for title, value in zip(header[1:], row[1:]):
            if value:
                item.append(f"<i>{escape(title)}:</i> {escape(value)}")
        lines.append("\n".join(item))
    return lines


def docx_to_html(data: bytes) -> str:
    """docx fayldan Telegram HTML matni (sarlavhalar qalin, ro'yxatlar raqamli, jadvallar ro'yxat)."""
    root = ET.fromstring(zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml"))
    body = root.find(f"{W}body")
    blocks: list[str] = []
    counter = 0
    first_paragraphs = 0
    for el in body:
        tag = el.tag.replace(W, "")
        if tag == "tbl":
            counter = 0
            blocks.extend(_table(el))
            continue
        if tag != "p":
            continue
        text = _text(el)
        if not text:
            continue
        if text.upper().startswith(STOP_MARKERS):
            break
        if _is_list(el):
            counter += 1
            blocks.append(f"{counter}. {escape(text)}")
            continue
        counter = 0
        if _style(el).lower().startswith("heading") or first_paragraphs < 2:
            blocks.append(f"\n<b>{escape(text)}</b>")
        else:
            blocks.append(escape(text))
        first_paragraphs += 1
    html = "\n".join(blocks).strip()
    return re.sub(r"\n{3,}", "\n\n", html)


def split_parts(html: str, limit: int = PART_LIMIT) -> list[str]:
    """Matnni Telegram xabarlariga bo'ladi (bloklar chegarasida, teglar buzilmaydi)."""
    parts, current = [], ""
    for block in html.split("\n"):
        if current and len(current) + len(block) + 1 > limit:
            parts.append(current.strip())
            current = ""
        current = f"{current}\n{block}" if current else block
    if current.strip():
        parts.append(current.strip())
    return parts


async def current() -> Rules | None:
    async with Session() as session:
        return await session.scalar(select(Rules).order_by(Rules.version.desc()).limit(1))


async def save(file_id: str, file_name: str, text: str | None, admin_id: int) -> Rules:
    async with Session() as session:
        last = await session.scalar(select(func.max(Rules.version)))
        rules = Rules(version=(last or 0) + 1, file_id=file_id, file_name=file_name,
                      text=text, created_by=admin_id)
        session.add(rules)
        await session.commit()
        return rules
