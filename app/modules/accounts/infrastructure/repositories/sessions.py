"""Чтение и запись сеансов по хешу токена."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ...application.ports import SessionRecord
from ..models import AccountRow, SessionRow


@dataclass(frozen=True, slots=True)
class SqlSessions:
    session: AsyncSession

    def add(self, digest: str, session: SessionRecord) -> None:
        self.session.add(
            SessionRow(
                id=digest,
                account_id=session.account_id,
                remember=session.remember,
                expires_at=session.expires_at,
            )
        )

    async def find(self, digest: str, *, for_update: bool) -> SessionRecord | None:
        query = (
            select(SessionRow)
            .join(AccountRow)
            .where(SessionRow.id == digest, AccountRow.blocked.is_(False))
        )
        row = await self.session.scalar(
            query.with_for_update(of=SessionRow) if for_update else query
        )

        return SessionRecord(row.account_id, row.remember, utc(row.expires_at)) if row else None

    async def renew(self, digest: str, expires_at: datetime) -> None:
        await self.session.execute(
            update(SessionRow).where(SessionRow.id == digest).values(expires_at=expires_at)
        )

    async def delete(self, digest: str) -> None:
        await self.session.execute(delete(SessionRow).where(SessionRow.id == digest))

    async def revoke_sessions(self, account_id: UUID, keep: str | None) -> None:
        query = delete(SessionRow).where(SessionRow.account_id == account_id)

        if keep:
            query = query.where(SessionRow.id != keep)

        await self.session.execute(query)
