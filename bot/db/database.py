from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
    chat_id     INTEGER PRIMARY KEY,
    title       TEXT NOT NULL DEFAULT '',
    chat_type   TEXT NOT NULL DEFAULT '',
    is_admin    INTEGER NOT NULL DEFAULT 0,
    can_pin     INTEGER NOT NULL DEFAULT 0,
    active      INTEGER NOT NULL DEFAULT 1,
    -- Faqat maktab adminlari qo'shgan yoki tasdiqlagan guruhlarga e'lon ketadi
    approved    INTEGER NOT NULL DEFAULT 0,
    added_at    TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS broadcasts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id    INTEGER NOT NULL,
    created_at  TEXT NOT NULL,
    total       INTEGER NOT NULL DEFAULT 0,
    sent        INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0
);

-- Har bir guruhga ketgan xabar ID'lari: keyinchalik o'chirish/tahrirlash uchun
CREATE TABLE IF NOT EXISTS broadcast_messages (
    broadcast_id INTEGER NOT NULL REFERENCES broadcasts(id),
    chat_id      INTEGER NOT NULL,
    message_id   INTEGER,
    ok           INTEGER NOT NULL,
    error        TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Group:
    chat_id: int
    title: str
    chat_type: str
    is_admin: bool
    can_pin: bool
    active: bool
    approved: bool


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database.connect() chaqirilmagan")
        return self._conn

    # ---------- groups ----------

    async def upsert_group(
        self,
        chat_id: int,
        title: str,
        chat_type: str,
        is_admin: bool,
        can_pin: bool,
        active: bool = True,
        approved: bool | None = None,
    ) -> None:
        """approved=None — mavjud qiymat o'zgarmaydi (yangi guruhda: tasdiqlanmagan)."""
        now = _now()
        appr = None if approved is None else int(approved)
        await self.conn.execute(
            """
            INSERT INTO groups (chat_id, title, chat_type, is_admin, can_pin, active, approved, added_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, COALESCE(?, 0), ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                title=excluded.title,
                chat_type=excluded.chat_type,
                is_admin=excluded.is_admin,
                can_pin=excluded.can_pin,
                active=excluded.active,
                approved=COALESCE(?, groups.approved),
                updated_at=excluded.updated_at
            """,
            (chat_id, title, chat_type, int(is_admin), int(can_pin), int(active), appr, now, now, appr),
        )
        await self.conn.commit()

    async def deactivate_group(self, chat_id: int) -> None:
        await self.conn.execute(
            "UPDATE groups SET active=0, is_admin=0, can_pin=0, updated_at=? WHERE chat_id=?",
            (_now(), chat_id),
        )
        await self.conn.commit()

    async def set_approved(self, chat_id: int, approved: bool) -> None:
        await self.conn.execute(
            "UPDATE groups SET approved=?, updated_at=? WHERE chat_id=?",
            (int(approved), _now(), chat_id),
        )
        await self.conn.commit()

    async def set_title(self, chat_id: int, title: str) -> None:
        await self.conn.execute(
            "UPDATE groups SET title=?, updated_at=? WHERE chat_id=?", (title, _now(), chat_id)
        )
        await self.conn.commit()

    async def set_admin(self, chat_id: int, is_admin: bool) -> None:
        await self.conn.execute(
            "UPDATE groups SET is_admin=?, updated_at=? WHERE chat_id=?",
            (int(is_admin), _now(), chat_id),
        )
        await self.conn.commit()

    async def migrate_group(self, old_chat_id: int, new_chat_id: int) -> None:
        """Oddiy guruh supergroup'ga aylanganda chat ID o'zgaradi."""
        cur = await self.conn.execute("SELECT 1 FROM groups WHERE chat_id=?", (new_chat_id,))
        exists = await cur.fetchone()
        if exists:
            await self.conn.execute("DELETE FROM groups WHERE chat_id=?", (old_chat_id,))
        else:
            await self.conn.execute(
                "UPDATE groups SET chat_id=?, chat_type='supergroup', updated_at=? WHERE chat_id=?",
                (new_chat_id, _now(), old_chat_id),
            )
        await self.conn.commit()

    async def get_group(self, chat_id: int) -> Group | None:
        cur = await self.conn.execute("SELECT * FROM groups WHERE chat_id=?", (chat_id,))
        row = await cur.fetchone()
        return _row_to_group(row) if row else None

    async def list_groups(self, only_targets: bool = False) -> list[Group]:
        sql = "SELECT * FROM groups WHERE active=1"
        if only_targets:
            sql += " AND is_admin=1 AND approved=1"
        sql += " ORDER BY title COLLATE NOCASE"
        cur = await self.conn.execute(sql)
        return [_row_to_group(r) for r in await cur.fetchall()]

    # ---------- broadcasts ----------

    async def create_broadcast(self, admin_id: int, total: int) -> int:
        cur = await self.conn.execute(
            "INSERT INTO broadcasts (admin_id, created_at, total) VALUES (?, ?, ?)",
            (admin_id, _now(), total),
        )
        await self.conn.commit()
        return int(cur.lastrowid)

    async def add_broadcast_result(
        self,
        broadcast_id: int,
        chat_id: int,
        message_ids: list[int],
        error: str | None,
    ) -> None:
        if error is None:
            await self.conn.executemany(
                "INSERT INTO broadcast_messages (broadcast_id, chat_id, message_id, ok) VALUES (?, ?, ?, 1)",
                [(broadcast_id, chat_id, mid) for mid in message_ids],
            )
        else:
            await self.conn.execute(
                "INSERT INTO broadcast_messages (broadcast_id, chat_id, message_id, ok, error) VALUES (?, ?, NULL, 0, ?)",
                (broadcast_id, chat_id, error),
            )
        await self.conn.commit()

    async def finish_broadcast(self, broadcast_id: int, sent: int, failed: int) -> None:
        await self.conn.execute(
            "UPDATE broadcasts SET sent=?, failed=? WHERE id=?",
            (sent, failed, broadcast_id),
        )
        await self.conn.commit()


def _row_to_group(row: aiosqlite.Row) -> Group:
    return Group(
        chat_id=row["chat_id"],
        title=row["title"],
        chat_type=row["chat_type"],
        is_admin=bool(row["is_admin"]),
        can_pin=bool(row["can_pin"]),
        active=bool(row["active"]),
        approved=bool(row["approved"]),
    )
