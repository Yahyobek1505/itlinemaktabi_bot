from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Group(Base):
    """Bot qo'shilgan Telegram guruhi."""

    __tablename__ = "groups"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    title: Mapped[str] = mapped_column(String(255), default="")
    # Bot shu guruhda adminmi (xabar faqat admin bo'lgan guruhlarga yuboriladi)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # Bot hali ham guruh a'zosimi (chiqarilsa False bo'ladi, yozuv o'chirilmaydi)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class Broadcast(Base):
    """Admin yuborgan bitta e'lon."""

    __tablename__ = "broadcasts"

    id: Mapped[int] = mapped_column(primary_key=True)
    admin_id: Mapped[int] = mapped_column(BigInteger)
    admin_name: Mapped[str] = mapped_column(String(255), default="")
    # text | copy | album
    kind: Mapped[str] = mapped_column(String(10))
    # Tarix ro'yxati uchun matnning bosh qismi
    preview: Mapped[str] = mapped_column(String(200), default="")
    total: Mapped[int] = mapped_column(Integer, default=0)
    sent: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    deliveries: Mapped[list["Delivery"]] = relationship(
        back_populates="broadcast", cascade="all, delete-orphan"
    )


class Delivery(Base):
    """E'lonning bitta guruhga yetkazilishi (keyin o'chirish/tahrirlash uchun message_id saqlanadi)."""

    __tablename__ = "deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    broadcast_id: Mapped[int] = mapped_column(ForeignKey("broadcasts.id"), index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    # Vergul bilan ajratilgan message_id'lar (albomda bir nechta bo'ladi)
    message_ids: Mapped[str] = mapped_column(String(255), default="")
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(String(255), nullable=True)

    broadcast: Mapped[Broadcast] = relationship(back_populates="deliveries")
