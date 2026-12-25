"""Проверка схемы, размер очереди и пакетная очистка временных записей."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.database import utc

from ..models import CommandRow, LoginAttemptRow, RegistrationRow, SessionRow, metadata


async def check_storage(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        if engine.dialect.name == "postgresql":
            versions = await connection.scalars(text("SELECT version_num FROM alembic_version"))

            if list(versions) != ["0002"]:
                raise SQLAlchemyError("Несовместимая ревизия базы")

        probes = [select(table).limit(0).exists() for table in metadata.sorted_tables]

        await connection.execute(select(*probes))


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
