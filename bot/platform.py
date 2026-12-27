"""ITLINE platformasi bilan ulanish (platformada: docs/BOT-INTEGRATSIYA.md).

  • lookup  — ota-ona raqami bo'yicha farzandlari (faqat Telegram kontakt orqali tasdiqlangan raqam!)
  • classes — joriy o'quv yili sinflari (sinf tugmalari uchun)
  • sync    — tasdiqlarni «Hisobotlar → Qoidalar tasdig'i» checklistiga yuborish
  • summary — kunlik hisobot raqamlari

Platforma ishlamay qolsa bot to'xtamaydi: ota-ona jarayoni oddiy (qo'lda kiritish) yo'l bilan davom
etadi, yuborilmagan tasdiqlar esa keyinroq avtomatik qayta yuboriladi.
"""
import asyncio
import logging
import re
import time
from datetime import timezone

import aiohttp
from sqlalchemy import delete, select

from bot.config import settings
from bot.db import Session
from bot.models import Consent, PlatformSync, utcnow

log = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=15)
CLASSES_TTL = 600  # sinflar ro'yxati 10 daqiqa eslab qolinadi

_classes: tuple[str, ...] = ()
_classes_at = 0.0
_sync_lock = asyncio.Lock()

# Platforma tasdiqni hech bir o'quvchiga bog'lay olmasa chaqiriladi (main.py adminlarga ogohlantirish
# yuborishni ulaydi). Har bir tasdiq uchun bir marta — needs_review yangidan paydo bo'lganda.
on_not_found = None  # async (list[Consent]) -> None
# Administrator platformada bekor qilgan tasdiqlar: ota-onaga xabar (main.py ulaydi)
on_cancelled = None  # async (list[tuple[Consent, str]]) -> None


class PlatformError(Exception):
    pass


def enabled() -> bool:
    return bool(settings.platform_url and settings.platform_key)


async def _request(method: str, path: str, **kwargs) -> dict:
    headers = {"Authorization": f"Bearer {settings.platform_key}"}
    url = f"{settings.platform_url}/api/integrations/bot/{path}"
    try:
        async with aiohttp.ClientSession(timeout=TIMEOUT) as http:
            async with http.request(method, url, headers=headers, **kwargs) as resp:
                if resp.status != 200:
                    raise PlatformError(f"{method} {path}: HTTP {resp.status}")
                return await resp.json()
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        raise PlatformError(f"{method} {path}: {e!r}") from e


# ------------------------------------------------------------------ ro'yxatlar

async def lookup(phone: str) -> list[dict]:
    """Platformadagi farzandlar ([{id, full_name, class_name}]). Topilmasa yoki xato — bo'sh ro'yxat."""
    if not enabled() or not phone:
        return []
    try:
        data = await _request("GET", "lookup/", params={"phone": phone})
    except PlatformError as e:
        log.warning("Platformadan farzandlarni olib bo'lmadi: %s", e)
        return []
    return data.get("students", []) if data.get("found") else []


async def refresh_classes() -> None:
    global _classes, _classes_at
    if not enabled():
        return
    try:
        data = await _request("GET", "classes/")
    except PlatformError as e:
        log.warning("Platformadan sinflarni olib bo'lmadi: %s", e)
        return
    names = tuple(c for c in data.get("classes", []) if c)
    if names:
        _classes, _classes_at = names, time.monotonic()


async def classes() -> tuple[str, ...]:
    """Sinflar: platformadan (eslab qolingan), bo'lmasa .env dagi CLASSES."""
    if enabled() and time.monotonic() - _classes_at > CLASSES_TTL:
        await refresh_classes()
    return _classes or settings.classes


def cached_classes() -> tuple[str, ...]:
    return _classes or settings.classes


# ------------------------------------------------------------------ davomat xabarlariga ulanish (QR-kod)

async def invite(code: str, telegram_id: int) -> dict:
    """QR-kod: {ok, student, known} yoki {ok: False, message}. Xato bo'lsa — PlatformError."""
    if not enabled():
        raise PlatformError("platforma ulanmagan")
    return await _request("GET", "parents/invite/", params={"code": code, "telegram_id": str(telegram_id)})


async def connect(data: dict) -> dict:
    return await _request("POST", "parents/connect/", json=data)


async def child(telegram_id: int, student: str = "", view: str = "", week: str = "") -> dict:
    """Farzandning baholari/davomati: {ok, student, children, view, text, prev, next} yoki {ok: False, message}."""
    if not enabled():
        raise PlatformError("platforma ulanmagan")
    params = {"telegram_id": str(telegram_id), "student": student, "view": view, "week": week}
    return await _request("GET", "parents/child/", params={k: v for k, v in params.items() if v})


async def disconnect(telegram_id: int) -> int:
    if not enabled():
        return 0
    return (await _request("POST", "parents/disconnect/", json={"telegram_id": telegram_id}))["count"]


# ------------------------------------------------------------------ tasdiqlarni yuborish

_CHILD_RE = re.compile(r"^(.*?)\s*\(([^()]*)\)$")


def parse_children(text: str) -> list[dict]:
    """'Aliyev Aziz (10-A); Aliyeva Zarina (4-A)' → [{full_name, class_name}, …]"""
    out = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        m = _CHILD_RE.match(part)
        name, cls = (m.group(1), m.group(2)) if m else (part, "")
        out.append({"full_name": name.strip()[:150], "class_name": cls.strip()[:20]})
    return out[:20]


def _iso(dt) -> str:
    if dt.tzinfo is None:  # SQLite vaqtni zonasiz qaytaradi — bazada UTC saqlanadi
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def payload(consent: Consent, status: str) -> dict:
    when = consent.reviewed_at if consent.method == "phone" and consent.reviewed_at else consent.created_at
    return {
        "external_id": f"bot:{consent.id}",
        "parent_name": (consent.parent_name or "—")[:150],
        "phone": (consent.phone or "")[:20],
        # Platforma farzandlarni raqam bo'yicha faqat tasdiqlangan raqamda bog'laydi
        "phone_verified": bool(consent.phone_verified),
        # Ota-ona platforma topgan farzandlar ro'yxatini tasdiqlagan — platforma aynan shularni bog'laydi
        "children_confirmed": bool(consent.children_confirmed),
        "telegram_id": consent.parent_id,
        # Botdagi «manual» (admin qo'lda kiritgan) — platformada telefon orqali tasdiq sifatida
        "method": consent.method if consent.method in ("text", "voice", "phone") else "phone",
        "rules_version": max(consent.rules_version or 1, 1),
        "status": status,
        "confirmed_at": _iso(when),
        "children": parse_children(consent.children_text),
    }


async def _due() -> list[tuple[Consent, str]]:
    """Yuborilishi kerak bo'lganlar: yangi tasdiqlar va platformada tasdiqlangan, lekin keyin rad etilganlar."""
    async with Session() as session:
        rows = await session.execute(
            select(Consent, PlatformSync)
            .outerjoin(PlatformSync, PlatformSync.consent_id == Consent.id)
            .where(Consent.status.in_(("confirmed", "rejected")))
            .order_by(Consent.id)
        )
        due = []
        for consent, sync in rows:
            want = "confirmed" if consent.status == "confirmed" else "revoked"
            sent = sync.sent_status if sync else None
            if want == "revoked" and sent is None:
                continue  # platformaga hech qachon bormagan — bekor qilishga hojat yo'q
            if want != sent:
                due.append((consent, want))
        return due


async def _cleanup_orphans() -> None:
    """Botda o'chirilgan tasdiqlar (/reset) — platformada bekor qilinadi, sinxron yozuvi o'chiriladi.

    Yozuv qolib ketsa ikki xato bo'ladi: platformada «Ko'rib chiqish kerak» ro'yxatida egasiz tasdiq
    turib qoladi, SQLite esa o'chirilgan raqamni keyingi tasdiqqa beradi va u «allaqachon yuborilgan»
    deb hisoblanib, platformaga umuman bormaydi."""
    async with Session() as session:
        rows = list(await session.scalars(
            select(PlatformSync).outerjoin(Consent, Consent.id == PlatformSync.consent_id)
            .where(Consent.id.is_(None))
        ))
    if not rows:
        return
    done = [r.consent_id for r in rows if r.sent_status != "confirmed"]
    revoke = [r.consent_id for r in rows if r.sent_status == "confirmed"]
    if revoke:
        now = _iso(utcnow())
        items = [{"external_id": f"bot:{cid}", "parent_name": "—", "method": "text", "rules_version": 1,
                  "status": "revoked", "confirmed_at": now, "children": []} for cid in revoke]
        try:
            data = await _request("POST", "consents/", json={"consents": items})
        except PlatformError as e:
            log.warning("O'chirilgan tasdiqlarni platformada bekor qilib bo'lmadi (keyinroq qayta): %s", e)
            return
        ok = {r.get("external_id") for r in data.get("results", []) if r.get("status") in ("created", "updated")}
        done += [cid for cid in revoke if f"bot:{cid}" in ok]
    if done:
        async with Session() as session:
            await session.execute(delete(PlatformSync).where(PlatformSync.consent_id.in_(done)))
            await session.commit()
        log.info("Botda o'chirilgan %d ta tasdiqning platformadagi yozuvi tozalandi", len(done))


async def _apply_cancellations() -> None:
    """Administrator platformada bekor qilgan tasdiqlar: botda ham bekor qilinadi, ota-ona ro'yxatdan
    o'tishning boshiga qaytariladi va unga xabar boriladi (on_cancelled)."""
    from bot import consents  # consents platformani import qilmaydi, lekin modul yuklanishini yengil tutamiz

    try:
        data = await _request("GET", "cancelled/")
    except PlatformError as e:
        log.warning("Platformada bekor qilinganlarni olib bo'lmadi: %s", e)
        return
    done = []
    for item in data.get("items", []):
        ext = str(item.get("external_id", ""))
        if not (ext.startswith("bot:") and ext[4:].isdigit()):
            continue
        consent = await consents.reregister(int(ext[4:]), "Platforma administratori")
        if consent is None:
            continue  # allaqachon bekor qilingan yoki botda yo'q
        async with Session() as session:
            row = await session.get(PlatformSync, consent.id) or PlatformSync(consent_id=consent.id)
            row.sent_status, row.sent_at, row.needs_review = "revoked", utcnow(), False
            session.add(row)
            await session.commit()
        done.append((consent, str(item.get("reason") or "")))
    if done:
        log.info("Platformada bekor qilingan %d ta tasdiq botda ham bekor qilindi", len(done))
        if on_cancelled:
            try:
                await on_cancelled(done)
            except Exception:
                log.exception("Bekor qilingan tasdiqlar haqida ota-onalarga yozib bo'lmadi")


async def sync() -> int:
    """Yuborilmagan tasdiqlarni platformaga yuboradi. Nechtasi qabul qilinganini qaytaradi."""
    if not enabled():
        return 0
    async with _sync_lock:
        await _cleanup_orphans()
        await _apply_cancellations()
        due = await _due()
        sent = 0
        for i in range(0, len(due), 100):
            chunk = due[i:i + 100]
            try:
                data = await _request("POST", "consents/", json={"consents": [payload(c, s) for c, s in chunk]})
            except PlatformError as e:
                log.warning("Tasdiqlarni platformaga yuborib bo'lmadi (keyinroq qayta urinaman): %s", e)
                break
            results = {r.get("external_id"): r for r in data.get("results", [])}
            not_found = []
            async with Session() as session:
                for consent, status in chunk:
                    r = results.get(f"bot:{consent.id}")
                    if not r or r.get("status") not in ("created", "updated"):
                        log.warning("Platforma tasdiq #%s ni qabul qilmadi: %s", consent.id, r)
                        continue
                    row = await session.get(PlatformSync, consent.id) or PlatformSync(consent_id=consent.id)
                    was_flagged = bool(row.needs_review)
                    row.sent_status, row.sent_at = status, utcnow()
                    row.matched, row.needs_review = int(r.get("matched", 0)), bool(r.get("needs_review"))
                    session.add(row)
                    sent += 1
                    if status == "confirmed" and row.needs_review and not was_flagged:
                        not_found.append(consent)
                await session.commit()
            if not_found and on_not_found:
                try:
                    await on_not_found(not_found)
                except Exception:
                    log.exception("Topilmagan tasdiqlar haqida ogohlantirib bo'lmadi")
        if sent:
            log.info("Platformaga %d ta tasdiq yuborildi", sent)
        return sent


_sync_requested = False


def sync_soon() -> None:
    """Tasdiqdan keyin darhol (fon rejimida) yuborish — ota-ona javobini kutdirmaydi.

    Serverless (Vercel) rejimida fon vazifasi javob qaytgach to'xtatib qo'yilishi mumkin, shuning uchun
    so'rov faqat belgilanadi va webhook javobidan oldin `run_requested_sync()` bilan bajariladi."""
    global _sync_requested
    if not enabled():
        return
    if settings.serverless:
        _sync_requested = True
        return
    asyncio.get_running_loop().create_task(_safe_sync())


async def run_requested_sync() -> bool:
    """Serverless: shu so'rov davomida sync_soon() chaqirilgan bo'lsa — hozir yuboradi."""
    global _sync_requested
    if not _sync_requested:
        return False
    _sync_requested = False
    await _safe_sync()
    return True


async def _safe_sync() -> None:
    try:
        await sync()
    except Exception:
        log.exception("Platformaga yuborishda kutilmagan xato")


async def pending_count() -> int:
    return len(await _due()) if enabled() else 0


async def summary() -> dict | None:
    if not enabled():
        return None
    try:
        return await _request("GET", "summary/")
    except PlatformError as e:
        log.warning("Platformadan hisobotni olib bo'lmadi: %s", e)
        return None
