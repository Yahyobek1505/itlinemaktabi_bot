from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, false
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


# --- Ota-onalar tasdig'i


class Rules(Base):
    """Ichki tartib qoidalari hujjati. Har bir yuklash — yangi versiya."""

    __tablename__ = "rules"

    version: Mapped[int] = mapped_column(primary_key=True)
    file_id: Mapped[str] = mapped_column(String(255))
    file_name: Mapped[str] = mapped_column(String(255), default="")
    # Telegram'da o'qish uchun HTML matn (docx'dan olinadi; PDF bo'lsa bo'sh)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Parent(Base):
    """Botga kirgan ota-ona va uning jarayondagi joriy qadami."""

    __tablename__ = "parents"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Raqam Telegram «Kontaktni ulashish» orqali kelgan (o'zining raqami ekani tasdiqlangan)
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Farzandlar platformadan (raqam bo'yicha) topilgan va ota-ona ro'yxatni ko'rib chiqyapti
    kids_from_platform: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # read | name | phone | child_name | child_class | more | method | text | voice | phone_wait | done
    step: Mapped[str] = mapped_column(String(20), default="read")
    # Sinfi hali kiritilmagan farzand ismi
    pending_child: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    children: Mapped[list["Child"]] = relationship(
        back_populates="parent", cascade="all, delete-orphan", lazy="selectin",
        order_by="Child.id",
    )


class Child(Base):
    __tablename__ = "children"

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.user_id"), index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    class_name: Mapped[str] = mapped_column(String(32))

    parent: Mapped[Parent] = relationship(back_populates="children")


class Consent(Base):
    """Ota-onaning qoidalarga roziligi."""

    __tablename__ = "consents"

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.user_id"), index=True)
    rules_version: Mapped[int] = mapped_column(Integer)
    # text | voice | phone | manual
    method: Mapped[str] = mapped_column(String(10))
    # pending | confirmed | rejected
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    # Tasdiq paytidagi holat (keyin o'zgarsa ham dalil o'zgarmasin)
    parent_name: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Farzandlar ro'yxatini ota-ona platforma topganidan tasdiqlagan (olib tashlaganlari bog'lanmaydi)
    children_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    children_text: Mapped[str] = mapped_column(Text, default="")
    statement: Mapped[str] = mapped_column(Text, default="")
    text_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    voice_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    voice_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    voice_duration: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Kim va qachon ko'rib chiqdi (telefon usuli yoki rad etish)
    reviewed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    parent: Mapped[Parent] = relationship(lazy="joined")


class PlatformSync(Base):
    """Tasdiq ITLINE platformasiga qaysi holatda yuborilgani (qayta yuborishni bilish uchun)."""

    __tablename__ = "platform_sync"

    # Tashqi kalit (FOREIGN KEY) ataylab yo'q: tasdiq o'chirilsa ham bu yozuv qoladi, shu bo'yicha platformaga
    # «bekor qilindi» yuboriladi va keyin tozalanadi (platform._cleanup_orphans). Postgres FK bunga yo'l qo'ymasdi.
    consent_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    # confirmed | revoked
    sent_status: Mapped[str] = mapped_column(String(10))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    matched: Mapped[int] = mapped_column(Integer, default=0)
    needs_review: Mapped[bool] = mapped_column(default=False)


# --- Serverless (Vercel) rejimi uchun: bot har so'rovda yangidan ishga tushadi, xotira saqlanmaydi


class KeyValue(Base):
    """Kichik sozlama va holatlar (masalan, ota-ona rejimidagi adminlar, oxirgi platforma so'rovi vaqti)."""

    __tablename__ = "kv"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class FsmRecord(Base):
    """aiogram FSM holati (e'lonni tasdiqlash, /setrules) — bazada, so'rovlar orasida yo'qolmasligi uchun."""

    __tablename__ = "fsm_state"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    state: Mapped[str | None] = mapped_column(String(255), nullable=True)
    data: Mapped[str] = mapped_column(Text, default="{}")


class AlbumPart(Base):
    """Albom qismlari alohida so'rov bo'lib keladi — bazada yig'iladi."""

    __tablename__ = "album_parts"

    id: Mapped[int] = mapped_column(primary_key=True)
    media_group_id: Mapped[str] = mapped_column(String(64), index=True)
    message_id: Mapped[int] = mapped_column(BigInteger)
    message_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
