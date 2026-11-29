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


def load_settings() -> Settings:
    return Settings(
        bot_token=_required("BOT_TOKEN"),
        admin_ids=_id_list(_required("ADMIN_IDS")),
        signature=os.getenv("SIGNATURE", "📢 IT Line Maktabi ma'muriyati").strip(),
        database_url=os.getenv("DATABASE_URL", "").strip() or "sqlite+aiosqlite:///./itline.db",
        send_delay=float(os.getenv("SEND_DELAY", "").strip() or 0.1),
    )


settings = load_settings()


def is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id in settings.admin_ids
