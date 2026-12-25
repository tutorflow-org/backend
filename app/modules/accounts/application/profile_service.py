"""Чтение и атомарное изменение профиля владельца сеанса."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ..domain import UNSET, Profile
from .exceptions import OperationRejectedError, use_case
from .ports import AccountRepository, ProfileRecordForUpdate, TransactionFactory
from .session_service import Session, get_session


@dataclass(frozen=True, slots=True, kw_only=True)
class ProfileChanges:
    name: str | None | UNSET = UNSET
    timezone: str | None | UNSET = UNSET


@dataclass(frozen=True, slots=True)
class MyProfile:
    id: UUID
    role: str
    display_name: str
    name: str | None
    timezone: str | None
    session: Session

    @classmethod
    def from_profile(cls, profile: Profile, session: Session) -> MyProfile:
        return cls(
            profile.id, profile.role, profile.display_name, profile.name, profile.timezone, session
        )


async def _get_profile(
    accounts: AccountRepository,
    account_id: UUID,
    *,
    for_update: bool,
    required_role: str | None = None,
) -> Profile:
    record = await accounts.find_profile(account_id, for_update=for_update)

    if record is None:
        raise OperationRejectedError("session_required")

    profile = Profile(account_id, record.name, record.timezone, record.role)

    if required_role is not None:
        profile.require_role(required_role)

    return profile


@dataclass(frozen=True, slots=True)
class ProfileService:
    transaction: TransactionFactory
    now: Callable[[], datetime]

    @use_case
    async def get_my_profile(
        self,
        token: str,
        *,
        active: bool,
        required_role: str | None = None,
        expected_account: UUID | None = None,
    ) -> MyProfile:
        async with self.transaction() as tx:
            session = await get_session(
                tx.sessions, token, self.now(), active=active, expected_account=expected_account
            )
            profile = await _get_profile(
                tx.accounts, session.account_id, for_update=False, required_role=required_role
            )

            if session.is_renewed:
                await tx.commit()

            return MyProfile.from_profile(profile, session)

    @use_case
    async def update_my_profile(
        self, token: str, changes: ProfileChanges, *, expected_account: UUID
    ) -> MyProfile:
        async with self.transaction() as tx:
            session = await get_session(
                tx.sessions, token, self.now(), active=True, expected_account=expected_account
            )
            profile = await _get_profile(tx.accounts, session.account_id, for_update=True)

            if isinstance(changes.timezone, str):
                changed = await asyncio.to_thread(
                    profile.update, name=changes.name, timezone=changes.timezone
                )
            else:
                changed = profile.update(name=changes.name, timezone=changes.timezone)

            await tx.accounts.save_profile(
                changed.id, ProfileRecordForUpdate(changed.name, changed.timezone)
            )
            await tx.commit()

            return MyProfile.from_profile(changed, session)
