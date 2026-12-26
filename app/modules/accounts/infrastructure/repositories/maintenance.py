"""Размер очереди и пакетная очистка временных записей."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..models import CommandRow, LoginAttemptRow, RegistrationRow, SecurityMailRow, SessionRow


@dataclass(frozen=True, slots=True)
class SqlMaintenance:
    session: AsyncSession

    async def get_backlog(self) -> tuple[int, datetime | None]:
        query = select(func.count(), func.min(RegistrationRow.queued_at)).where(
            RegistrationRow.pending_id.is_not(None)
        )
        count, oldest = (await self.session.execute(query)).one()

        return count, utc(oldest) if oldest else None

    async def purge_expired(self, now: datetime, cutoff: datetime, limit: int) -> None:
        for model, key, deadline, before in (
            (SecurityMailRow, SecurityMailRow.id, SecurityMailRow.updated_at, cutoff),
            (CommandRow, CommandRow.id, CommandRow.expires_at, now),
            (SessionRow, SessionRow.id, SessionRow.expires_at, now),
            (LoginAttemptRow, LoginAttemptRow.email, LoginAttemptRow.updated_at, cutoff),
            (RegistrationRow, RegistrationRow.id, RegistrationRow.updated_at, cutoff),
        ):
            batch = (
                select(key)
                .where(deadline <= before)
                .order_by(deadline)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )

            if model is SecurityMailRow:
                batch = batch.where(SecurityMailRow.pending_id.is_(None))

            if model is RegistrationRow:
                batch = batch.where(RegistrationRow.pending_id.is_(None))

            if model is LoginAttemptRow:
                batch = batch.where(
                    (LoginAttemptRow.blocked_until.is_(None))
                    | (LoginAttemptRow.blocked_until <= now)
                )

            await self.session.execute(
                delete(model).where(key.in_(batch)).execution_options(synchronize_session=False)
            )
