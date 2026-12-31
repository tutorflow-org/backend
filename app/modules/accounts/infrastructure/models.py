"""Таблицы аккаунтов, сеансов, регистрации и ограничений входа."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, Timestamps


metadata = Base.metadata


class AccountRow(Timestamps, Base):
    __tablename__ = "accounts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(String(24))
    blocked: Mapped[bool] = mapped_column(default=False, server_default=false())
    name: Mapped[str | None] = mapped_column(String(100))
    timezone: Mapped[str | None] = mapped_column(String(128))


class RegistrationRow(Timestamps, Base):
    __tablename__ = "registrations"
    __table_args__ = (
        CheckConstraint("role IN ('tutor', 'student')", name="ck_registration_role"),
        CheckConstraint(
            "target_role IS NULL OR target_role IN ('tutor', 'student')",
            name="ck_registration_target_role",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str | None]
    pending_id: Mapped[UUID | None]
    role: Mapped[str] = mapped_column(String(24), server_default="tutor")
    target_role: Mapped[str | None] = mapped_column(String(24))
    target_id: Mapped[UUID | None]
    target_hash: Mapped[str | None]
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt: Mapped[int] = mapped_column(default=0, server_default="0")
    code_id: Mapped[UUID | None]
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int]


Index(
    "ix_registrations_due",
    RegistrationRow.retry_at,
    postgresql_where=RegistrationRow.pending_id.is_not(None),
)
Index("ix_registrations_updated", RegistrationRow.updated_at)


class CommandRow(Base):
    __tablename__ = "registration_commands"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    registration_id: Mapped[UUID] = mapped_column(index=True)
    delivery_id: Mapped[UUID | None] = mapped_column(unique=True)
    outcome: Mapped[str] = mapped_column(String(40))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class SessionRow(Timestamps, Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    remember: Mapped[bool]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class LoginAttemptRow(Base):
    __tablename__ = "login_attempts"

    email: Mapped[str] = mapped_column(String(320), primary_key=True)
    count: Mapped[int]
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), index=True
    )
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SecurityMailRow(Timestamps, Base):
    __tablename__ = "account_security_mail"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))
    email: Mapped[str] = mapped_column(String(320))
    account_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    session_digest: Mapped[str | None] = mapped_column(String(64))
    code_id: Mapped[UUID | None]
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int]
    pending_id: Mapped[UUID | None]
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    attempt: Mapped[int]


Index("ix_account_security_mail_updated_at", SecurityMailRow.updated_at)
Index(
    "uq_account_security_code",
    SecurityMailRow.kind,
    SecurityMailRow.email,
    unique=True,
    postgresql_where=SecurityMailRow.kind.in_(("reset", "email")),
    sqlite_where=SecurityMailRow.kind.in_(("reset", "email")),
)


class PhotoRow(Timestamps, Base):
    __tablename__ = "account_photos"
    __table_args__ = (
        CheckConstraint("media_type IN ('image/jpeg', 'image/png')", name="ck_profile_photo_type"),
        CheckConstraint("length(data) BETWEEN 1 AND 5000000", name="ck_profile_photo_size"),
    )
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    media_type: Mapped[str] = mapped_column(String(10))
    data: Mapped[bytes]
