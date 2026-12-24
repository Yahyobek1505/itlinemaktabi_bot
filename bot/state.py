"""Bazada saqlanadigan holat — serverless (Vercel) rejimi uchun.

Vercel'da bot har Telegram so'roviga alohida ishga tushadi va xotirasi saqlanmaydi. Shuning uchun:
  • aiogram FSM holati (e'lonni tasdiqlash, /setrules) — `DbStorage` orqali `fsm_state` jadvalida;
  • ota-ona rejimidagi adminlar va boshqa kichik qiymatlar — `kv` jadvalida.
Polling rejimida (VPS) ham shu saqlash ishlaydi — bot qayta ishga tushsa holat yo'qolmaydi.
"""
import json
from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StorageKey
from sqlalchemy import delete, select

from bot.config import parent_test_mode
from bot.db import Session
from bot.models import FsmRecord, KeyValue


def _key(key: StorageKey) -> str:
    return ":".join(str(x) for x in (key.bot_id, key.chat_id, key.user_id, key.thread_id,
                                     key.business_connection_id, key.destiny))


class DbStorage(BaseStorage):
    async def set_state(self, key: StorageKey, state: str | State | None = None) -> None:
        value = state.state if isinstance(state, State) else state
        async with Session() as s:
            rec = await s.get(FsmRecord, _key(key))
            if rec is None:
                if value is None:
                    return
                s.add(FsmRecord(key=_key(key), state=value, data="{}"))
            else:
                rec.state = value
            await s.commit()

    async def get_state(self, key: StorageKey) -> str | None:
        async with Session() as s:
            rec = await s.get(FsmRecord, _key(key))
            return rec.state if rec else None

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        async with Session() as s:
            rec = await s.get(FsmRecord, _key(key))
            if rec is None:
                if not data:
                    return
                s.add(FsmRecord(key=_key(key), state=None, data=json.dumps(data)))
            elif not data and rec.state is None:
                await s.delete(rec)
            else:
                rec.data = json.dumps(data)
            await s.commit()

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        async with Session() as s:
            rec = await s.get(FsmRecord, _key(key))
            return json.loads(rec.data) if rec and rec.data else {}

    async def close(self) -> None:
        pass


# --- kalit-qiymat

async def kv_get(key: str, default: str = "") -> str:
    async with Session() as s:
        rec = await s.get(KeyValue, key)
        return rec.value if rec else default


async def kv_set(key: str, value: str) -> None:
    async with Session() as s:
        rec = await s.get(KeyValue, key)
        if rec is None:
            s.add(KeyValue(key=key, value=value))
        else:
            rec.value = value
        await s.commit()


# --- ota-ona sinov rejimi (/otaona): config.parent_test_mode to'plami bazadan yuklanadi

TEST_MODE_KEY = "parent_test_mode"


async def load_test_mode() -> None:
    raw = await kv_get(TEST_MODE_KEY)
    parent_test_mode.clear()
    parent_test_mode.update(int(x) for x in raw.split(",") if x.strip().isdigit())


async def save_test_mode() -> None:
    await kv_set(TEST_MODE_KEY, ",".join(str(x) for x in sorted(parent_test_mode)))

