import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} .env faylida ko'rsatilmagan")
    return value


def _id_list(raw: str) -> frozenset[int]:
    ids = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part:
            ids.add(int(part))
    return frozenset(ids)


@dataclass(frozen=True)
class Settings:
    bot_token: str
    # Botga xabar yubora oladigan administratorlar
    admin_ids: frozenset[int]
    # Xabar oxiriga qo'shiladigan imzo ({name} — adminning ismi). Bo'sh bo'lsa imzo yo'q.
    signature: str
    database_url: str
    # Guruhlarga yuborishlar orasidagi pauza (soniya)
    send_delay: float
    # Ota-onalar "telefon orqali tasdiq"da qo'ng'iroq qiladigan raqam
    admin_phone: str = ""
    # Tasdiq kartochkalari tushadigan yopiq guruh (0 bo'lsa adminlarga shaxsan yuboriladi)
    consent_chat_id: int = 0
    # Sinflar ro'yxati (bo'sh bo'lsa ota-ona sinfni o'zi yozadi)
    classes: tuple[str, ...] = ()
    # Ovozli tasdiqlar saqlanadigan papka
    voice_dir: str = "voices"
    # ITLINE platformasi (Hisobotlar → Qoidalar tasdig'i). Ikkalasi bo'sh bo'lsa — ulanmaydi.
    platform_url: str = ""
    platform_key: str = ""
    # Har kuni adminlarga qisqa hisobot yuboriladigan vaqt (Toshkent, "HH:MM"); bo'sh — yuborilmaydi
    daily_report_at: str = "20:00"
    # Serverless (Vercel): webhook orqali ishlaydi, xotira so'rovlar orasida saqlanmaydi
    serverless: bool = False
    # Telegram webhook so'rovlarini tekshirish uchun maxfiy satr (X-Telegram-Bot-Api-Secret-Token)
    webhook_secret: str = ""
    # Cron va /api/setup so'rovlari uchun kalit (Authorization: Bearer <CRON_SECRET>)
    cron_secret: str = ""


def _db_url(raw: str) -> str:
    """Neon/Postgres manzilini SQLAlchemy asyncpg ko'rinishiga keltiradi.

    Neon `postgresql://...?sslmode=require&channel_binding=require` beradi; asyncpg `ssl=require` ni tushunadi.
    """
    if not raw:
        return "sqlite+aiosqlite:///./itline.db"
    for prefix in ("postgres://", "postgresql://"):
        if raw.startswith(prefix):
            from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

            parts = urlsplit("postgresql+asyncpg://" + raw[len(prefix):])
            query = dict(parse_qsl(parts.query))
            ssl = query.pop("sslmode", None)
            query.pop("channel_binding", None)
            if ssl and ssl != "disable":
                query["ssl"] = "require"
            return urlunsplit(parts._replace(query=urlencode(query)))
    return raw


def load_settings() -> Settings:
    return Settings(
        bot_token=_required("BOT_TOKEN"),
        admin_ids=_id_list(_required("ADMIN_IDS")),
        signature=os.getenv("SIGNATURE", "📢 IT Line Maktabi ma'muriyati").strip(),
        database_url=_db_url(os.getenv("DATABASE_URL", "").strip()),
        send_delay=float(os.getenv("SEND_DELAY", "").strip() or 0.1),
        admin_phone=os.getenv("ADMIN_PHONE", "").strip(),
        consent_chat_id=int(os.getenv("CONSENT_CHAT_ID", "").strip() or 0),
        classes=tuple(
            c.strip() for c in os.getenv("CLASSES", "").replace(";", ",").split(",") if c.strip()
        ),
        voice_dir=os.getenv("VOICE_DIR", "").strip() or "voices",
        platform_url=os.getenv("PLATFORM_URL", "").strip().rstrip("/"),
        platform_key=os.getenv("PLATFORM_KEY", "").strip(),
        daily_report_at=os.getenv("DAILY_REPORT_AT", "20:00").strip(),
        serverless=bool(os.getenv("VERCEL")) or os.getenv("SERVERLESS", "").strip() == "1",
        webhook_secret=os.getenv("WEBHOOK_SECRET", "").strip(),
        cron_secret=os.getenv("CRON_SECRET", "").strip(),
    )


settings = load_settings()


def is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id in settings.admin_ids


# Ota-ona rejimini sinab ko'rayotgan adminlar (/otaona buyrug'i bilan yoqiladi)
parent_test_mode: set[int] = set()


def in_admin_mode(user_id: int | None) -> bool:
    return is_admin(user_id) and user_id not in parent_test_mode
