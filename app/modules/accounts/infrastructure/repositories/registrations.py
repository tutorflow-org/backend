"""Хранение заявок и чтение незавершённых отправок."""

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ...application.ports import CommandReceipt, RegistrationRecord
from ..models import CommandRow, RegistrationRow


def _record(row: RegistrationRow) -> RegistrationRecord:
    return RegistrationRecord(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        role=row.role,
        target_role=row.target_role,
        pending_id=row.pending_id,
        target_id=row.target_id,
        target_hash=row.target_hash,
        queued_at=utc(row.queued_at) if row.queued_at else None,
        retry_at=utc(row.retry_at) if row.retry_at else None,
        attempt=row.attempt,
        code_id=row.code_id,
        failures=row.failures,
        sent_at=utc(row.sent_at) if row.sent_at else None,
    )


@dataclass(frozen=True, slots=True)
class SqlRegistrations:
    session: AsyncSession
    validate_invitation: Callable[[AsyncSession, str, datetime], Awaitable[bool]] | None = None

    async def invitation_is_valid(self, token: str, now: datetime) -> bool:
        if self.validate_invitation is None:
            return False

        return bool(await self.validate_invitation(self.session, token, now))

    async def find_for_email(self, email: str) -> RegistrationRecord | None:
        row = await self.session.scalar(
            select(RegistrationRow).where(RegistrationRow.email == email).with_for_update()
        )

        return _record(row) if row else None

    async def find_for_update(self, registration_id: UUID) -> RegistrationRecord | None:
        row = await self.session.get(RegistrationRow, registration_id, with_for_update=True)

        return _record(row) if row else None

    async def claim_due(self, now: datetime, limit: int) -> list[RegistrationRecord]:
        query = (
            select(RegistrationRow)
            .where(RegistrationRow.pending_id.is_not(None), RegistrationRow.retry_at <= now)
            .order_by(RegistrationRow.retry_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )

        return [_record(row) for row in await self.session.scalars(query)]

    async def find_command(self, key: UUID) -> CommandReceipt | None:
        if self.session.get_bind().dialect.name == "postgresql":
            await self.session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 1))"), {"key": str(key)}
            )

        row = await self.session.get(CommandRow, key)

        if row is None:
            return None

        return CommandReceipt(
            row.id,
            row.fingerprint,
            row.registration_id,
            row.outcome,
            utc(row.expires_at),
            row.delivery_id,
            utc(row.sent_at) if row.sent_at else None,
        )

    def record_command(self, receipt: CommandReceipt) -> None:
        self.session.add(CommandRow(**asdict(receipt)))

    async def finish_command(
        self, delivery_id: UUID, outcome: str, sent_at: datetime | None
    ) -> None:
        await self.session.execute(
            update(CommandRow)
            .where(CommandRow.delivery_id == delivery_id)
            .values(outcome=outcome, sent_at=sent_at)
        )

    async def complete(self, registration_id: UUID) -> None:
        await self.session.execute(
            update(CommandRow)
            .where(
                CommandRow.registration_id == registration_id,
                CommandRow.outcome.in_(("sent", "pending")),
            )
            .values(outcome="registration_completed")
        )

    def add(self, request: RegistrationRecord) -> None:
        self.session.add(RegistrationRow(**asdict(request)))

    async def save(self, request: RegistrationRecord, *, previous_id: UUID | None = None) -> None:
        await self.session.execute(
            update(RegistrationRow)
            .where(RegistrationRow.id == (previous_id or request.id))
            .values(**asdict(request))
            .execution_options(synchronize_session=False)
        )

    async def delete(self, registration_id: UUID) -> None:
        await self.session.execute(
            delete(RegistrationRow).where(RegistrationRow.id == registration_id)
        )
