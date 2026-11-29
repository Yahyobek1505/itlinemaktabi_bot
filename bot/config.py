from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv


def _parse_ids(raw: str) -> frozenset[int]:
    ids = set()
    for part in raw.replace(" ", "").split(","):
        if part:
            ids.add(int(part))
    return frozenset(ids)


def _parse_names(raw: str) -> dict[int, str]:
    """ADMIN_NAMES=123:Ali Valiyev,456:Olim Karimov"""
    names: dict[int, str] = {}
    for part in raw.split(","):
        if ":" in part:
            uid, name = part.split(":", 1)
            if uid.strip() and name.strip():
                names[int(uid.strip())] = name.strip()
    return names


def _bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "ha"}


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: frozenset[int]
    admin_names: dict[int, str] = field(default_factory=dict)
    webhook_host: str = ""
    webhook_path: str = "/webhook"
    webhook_secret: str = ""
    web_host: str = "127.0.0.1"
    web_port: int = 8080
    signature_enabled: bool = True
    signature_template: str = "— Administrator: {name}"
    db_path: str = "data/bot.db"
    timezone: str = "Asia/Tashkent"

    @property
    def use_webhook(self) -> bool:
        return bool(self.webhook_host)

    @property
    def webhook_url(self) -> str:
        return self.webhook_host.rstrip("/") + self.webhook_path


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN .env faylida ko'rsatilmagan")
    admin_ids = _parse_ids(os.getenv("ADMIN_IDS", ""))
    if not admin_ids:
        raise RuntimeError("ADMIN_IDS .env faylida ko'rsatilmagan")

    cfg = Config(
        bot_token=token,
        admin_ids=admin_ids,
        admin_names=_parse_names(os.getenv("ADMIN_NAMES", "")),
        webhook_host=os.getenv("WEBHOOK_HOST", "").strip(),
        webhook_path=os.getenv("WEBHOOK_PATH", "/webhook").strip() or "/webhook",
        webhook_secret=os.getenv("WEBHOOK_SECRET", "").strip(),
        web_host=os.getenv("WEB_HOST", "127.0.0.1").strip(),
        web_port=int(os.getenv("WEB_PORT", "8080")),
        signature_enabled=_bool(os.getenv("SIGNATURE_ENABLED"), True),
        signature_template=os.getenv("SIGNATURE_TEMPLATE", "— Administrator: {name}"),
        db_path=os.getenv("DB_PATH", "data/bot.db").strip(),
        timezone=os.getenv("TIMEZONE", "Asia/Tashkent").strip(),
    )
    if cfg.use_webhook and not cfg.webhook_secret:
        raise RuntimeError("Webhook rejimida WEBHOOK_SECRET majburiy")
    return cfg
