"""Запросы к профилям, учётным данным и счётчикам входа."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import ReceiptRow, utc

from ...application.ports import AttemptRecord, Credentials, ProfileRecord, ProfileRecordForUpdate
from ..models import AccountRow, LoginAttemptRow


@dataclass(frozen=True, slots=True)
class SqlAccounts:
    session: AsyncSession

    async def find_action(self, account_id: UUID, key: UUID) -> tuple[str, UUID] | None:
        row = await self.session.get(ReceiptRow, (account_id, key))

        return (row.action, row.result_id) if row else None

    async def lock_email(self, email: str) -> None:
        if self.session.get_bind().dialect.name == "postgresql":
            await self.session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:email, 0))"), {"email": email}
            )

    async def find_credentials(self, email: str) -> Credentials | None:
        query = select(AccountRow.id, AccountRow.password_hash).where(AccountRow.email == email)
        row = (await self.session.execute(query)).one_or_none()

        return Credentials(row.id, row.password_hash) if row else None

    async def create_account(
        self, account_id: UUID, email: str, password_hash: str, *, role: str
    ) -> None:
        self.session.add(
            AccountRow(id=account_id, email=email, password_hash=password_hash, role=role)
        )

        await self.session.flush()

    async def find_profile(self, account_id: UUID, *, for_update: bool) -> ProfileRecord | None:
        query = select(AccountRow.role, AccountRow.name, AccountRow.timezone).where(
            AccountRow.id == account_id
        )

        if for_update:
            query = query.with_for_update()

        row = (await self.session.execute(query)).one_or_none()

        return ProfileRecord(row.name, row.timezone, row.role) if row else None

    async def save_profile(self, account_id: UUID, profile: ProfileRecordForUpdate) -> None:
        await self.session.execute(
            update(AccountRow)
            .where(AccountRow.id == account_id)
            .values(name=profile.name, timezone=profile.timezone)
        )

    async def find_attempts(self, email: str) -> AttemptRecord | None:
        row = await self.session.get(LoginAttemptRow, email)

        if row is None:
            return None

        return AttemptRecord(row.count, utc(row.blocked_until) if row.blocked_until else None)

    async def save_attempts(self, email: str, attempts: AttemptRecord) -> None:
        await self.session.merge(
            LoginAttemptRow(email=email, count=attempts.count, blocked_until=attempts.blocked_until)
        )

    async def clear_attempts(self, email: str) -> None:
        await self.session.execute(delete(LoginAttemptRow).where(LoginAttemptRow.email == email))

    async def find_email(self, account_id: UUID) -> str | None:
        return await self.session.scalar(
            select(AccountRow.email).where(AccountRow.id == account_id)
        )

    async def save_password(self, account_id: UUID, password_hash: str) -> None:
        await self.session.execute(
            update(AccountRow)
            .where(AccountRow.id == account_id)
            .values(password_hash=password_hash)
        )

    async def save_email(self, account_id: UUID, email: str) -> None:
        await self.session.execute(
            update(AccountRow).where(AccountRow.id == account_id).values(email=email)
        )

    async def list_public_names(self, ids: set[UUID]) -> list[tuple[UUID, str | None, str]]:
        if not ids:
            return []

        query = select(AccountRow.id, AccountRow.name, AccountRow.role).where(
            AccountRow.id.in_(ids)
        )
        rows = await self.session.execute(query)

        return [(account_id, name, role) for account_id, name, role in rows]
