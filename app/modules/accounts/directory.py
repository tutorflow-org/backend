"""Публичные имена участников для чтения в общей транзакции."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from .domain import Profile
from .infrastructure.repositories import SqlAccounts


async def public_names(session: AsyncSession, ids: set[UUID]) -> dict[UUID, str]:
    rows = await SqlAccounts(session).list_public_names(ids)

    return {
        account_id: Profile(account_id, name=name, role=role).display_name
        for account_id, name, role in rows
    }
