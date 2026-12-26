"""Хранение изменений доступа, кодов и ожидающих писем."""

from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ...application.ports import SecurityMailRecord
from ..models import SecurityMailRow


def _record(row: SecurityMailRow) -> SecurityMailRecord:
    return SecurityMailRecord(
        id=row.id,
        kind=row.kind,
        email=row.email,
        account_id=row.account_id,
        session_digest=row.session_digest,
        sent_at=utc(row.sent_at) if row.sent_at else None,
        code_id=row.code_id,
        failures=row.failures,
        retry_at=utc(row.retry_at) if row.retry_at else None,
        pending_id=row.pending_id,
        attempt=row.attempt,
    )


@dataclass(frozen=True, slots=True)
class SqlSecurity:
    session: AsyncSession

    async def find_code(self, kind: str, email: str) -> SecurityMailRecord | None:
        row = await self.session.scalar(
            select(SecurityMailRow)
            .where(SecurityMailRow.kind == kind, SecurityMailRow.email == email)
            .with_for_update()
        )

        return _record(row) if row else None

    async def find_delivery(self, delivery_id: UUID) -> SecurityMailRecord | None:
        row = await self.session.get(SecurityMailRow, delivery_id, with_for_update=True)

        return _record(row) if row else None

    async def claim_due(self, now: datetime, limit: int) -> list[SecurityMailRecord]:
        query = (
            select(SecurityMailRow)
            .where(SecurityMailRow.retry_at <= now)
            .order_by(SecurityMailRow.retry_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )

        return [_record(row) for row in await self.session.scalars(query)]

    async def save(self, request: SecurityMailRecord) -> None:
        await self.session.merge(SecurityMailRow(**asdict(request)))

    async def delete(self, request_id: UUID) -> None:
        await self.session.execute(delete(SecurityMailRow).where(SecurityMailRow.id == request_id))

    async def invalidate(self, account_id: UUID, *, except_email: str | None = None) -> None:
        query = (
            update(SecurityMailRow)
            .where(SecurityMailRow.account_id == account_id)
            .values(
                account_id=None,
                session_digest=None,
                code_id=None,
                pending_id=None,
                failures=0,
                attempt=0,
                retry_at=None,
            )
        )

        if except_email is None:
            query = query.where(SecurityMailRow.kind.in_(("reset", "email")))
        else:
            query = query.where(
                SecurityMailRow.kind == "email", SecurityMailRow.email != except_email
            )

        await self.session.execute(query)
