"""Публичные имена участников для чтения в общей транзакции."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .domain import Profile
from .infrastructure.models import AccountRow
from .infrastructure.repositories import SqlAccounts, SqlSessions


async def public_names(session: AsyncSession, ids: set[UUID]) -> dict[UUID, str]:
    rows = await SqlAccounts(session).list_public_names(ids)

    return {
        account_id: Profile(account_id, name=name, role=role).display_name
        for account_id, name, role in rows
    }


async def lookup_account(
    session: AsyncSession, query: UUID | str
) -> tuple[UUID, str, str, bool] | None:
    clause = (
        AccountRow.id == query if isinstance(query, UUID) else AccountRow.email == query.casefold()
    )
    row = (
        await session.execute(
            select(AccountRow.id, AccountRow.email, AccountRow.role, AccountRow.blocked).where(
                clause
            )
        )
    ).one_or_none()

    return (row.id, row.email, row.role, row.blocked) if row else None


async def manage_account(session: AsyncSession, account_id: UUID, action: str) -> bool:
    accounts = SqlAccounts(session)
    email = await accounts.find_email(account_id)

    if email is None:
        return False

    await accounts.lock_email(email)

    row = await session.scalar(
        select(AccountRow)
        .where(AccountRow.id == account_id, AccountRow.email == email)
        .with_for_update()
    )

    if not row:
        return False

    if action in ("block", "unblock"):
        row.blocked = action == "block"

    if action != "unblock":
        await SqlSessions(session).revoke_sessions(account_id, None)

    return True
