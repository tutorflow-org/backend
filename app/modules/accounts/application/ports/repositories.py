"""Данные и операции хранения, необходимые сценариям аккаунта."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Credentials:
    account_id: UUID
    password_hash: str = field(repr=False)
    blocked: bool = False


@dataclass(frozen=True, slots=True)
class ProfileRecordForUpdate:
    name: str | None
    timezone: str | None


@dataclass(frozen=True, slots=True)
class ProfileRecord(ProfileRecordForUpdate):
    role: str
    has_photo: bool


@dataclass(frozen=True, slots=True)
class AttemptRecord:
    count: int
    blocked_until: datetime | None


@dataclass(frozen=True, slots=True)
class RegistrationRecord:
    id: UUID
    email: str = field(repr=False)
    password_hash: str | None = field(repr=False)
    role: str = "tutor"
    target_role: str | None = None
    pending_id: UUID | None = None
    target_id: UUID | None = None
    target_hash: str | None = field(default=None, repr=False)
    queued_at: datetime | None = None
    retry_at: datetime | None = None
    attempt: int = 0
    sent_at: datetime | None = None
    code_id: UUID | None = None
    failures: int = 0


@dataclass(frozen=True, slots=True)
class CommandReceipt:
    id: UUID
    fingerprint: str = field(repr=False)
    registration_id: UUID
    outcome: str
    expires_at: datetime
    delivery_id: UUID | None = None
    sent_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class SessionRecord:
    account_id: UUID
    remember: bool
    expires_at: datetime


class AccountRepository(Protocol):
    async def close(self, account_id: UUID, email: str, now: datetime) -> None: ...

    async def find_email(self, account_id: UUID) -> str | None: ...

    async def save_password(self, account_id: UUID, password_hash: str) -> None: ...

    async def save_email(self, account_id: UUID, email: str) -> None: ...

    async def find_action(self, account_id: UUID, key: UUID) -> tuple[str, UUID] | None: ...

    async def lock_email(self, email: str) -> None: ...

    async def find_credentials(self, email: str) -> Credentials | None: ...

    async def create_account(
        self, account_id: UUID, email: str, password_hash: str, *, role: str
    ) -> None: ...

    async def find_profile(self, account_id: UUID, *, for_update: bool) -> ProfileRecord | None: ...

    async def save_profile(self, account_id: UUID, profile: ProfileRecordForUpdate) -> None: ...

    async def find_attempts(self, email: str) -> AttemptRecord | None: ...

    async def save_attempts(self, email: str, attempts: AttemptRecord) -> None: ...

    async def clear_attempts(self, email: str) -> None: ...


class RegistrationRepository(Protocol):
    async def invitation_is_valid(self, token: str, now: datetime) -> bool: ...

    async def find_for_email(self, email: str) -> RegistrationRecord | None: ...

    async def find_for_update(self, registration_id: UUID) -> RegistrationRecord | None: ...

    async def claim_due(self, now: datetime, limit: int) -> list[RegistrationRecord]: ...

    async def find_command(self, key: UUID) -> CommandReceipt | None: ...

    def record_command(self, receipt: CommandReceipt) -> None: ...

    async def finish_command(
        self, delivery_id: UUID, outcome: str, sent_at: datetime | None
    ) -> None: ...

    async def complete(self, registration_id: UUID) -> None: ...

    def add(self, request: RegistrationRecord) -> None: ...

    async def save(
        self, request: RegistrationRecord, *, previous_id: UUID | None = None
    ) -> None: ...

    async def delete(self, registration_id: UUID) -> None: ...


class MaintenanceRepository(Protocol):
    async def get_backlog(self) -> tuple[int, datetime | None]: ...

    async def purge_expired(self, now: datetime, cutoff: datetime, limit: int) -> None: ...


class SessionRepository(Protocol):
    async def revoke_sessions(self, account_id: UUID, keep: str | None) -> None: ...

    def add(self, digest: str, session: SessionRecord) -> None: ...

    async def find(self, digest: str, *, for_update: bool) -> SessionRecord | None: ...

    async def renew(self, digest: str, expires_at: datetime) -> None: ...

    async def delete(self, digest: str) -> None: ...


@dataclass(frozen=True, slots=True)
class SecurityMailRecord:
    id: UUID
    kind: str
    email: str = field(repr=False)
    account_id: UUID | None
    session_digest: str | None = field(default=None, repr=False)
    code_id: UUID | None = None
    sent_at: datetime | None = None
    failures: int = 0
    pending_id: UUID | None = None
    retry_at: datetime | None = None
    attempt: int = 0


class SecurityRepository(Protocol):
    async def find_code(self, kind: str, email: str) -> SecurityMailRecord | None: ...

    async def find_delivery(self, delivery_id: UUID) -> SecurityMailRecord | None: ...

    async def claim_due(self, now: datetime, limit: int) -> list[SecurityMailRecord]: ...

    async def save(self, request: SecurityMailRecord) -> None: ...

    async def delete(self, request_id: UUID) -> None: ...

    async def invalidate(self, account_id: UUID, *, except_email: str | None = None) -> None: ...
