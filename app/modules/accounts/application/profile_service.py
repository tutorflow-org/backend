"""Чтение и атомарное изменение профиля владельца сеанса."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from ..domain import MAX_PHOTO_SIZE, UNSET, Profile
from .exceptions import OperationRejectedError, use_case
from .ports import (
    AccountRepository,
    PhotoProcessor,
    ProfilePhoto,
    ProfileRecordForUpdate,
    TransactionFactory,
)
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
    has_photo: bool

    @classmethod
    def from_profile(cls, profile: Profile, session: Session, has_photo: bool) -> MyProfile:
        return cls(
            profile.id,
            profile.role,
            profile.display_name,
            profile.name,
            profile.timezone,
            session,
            has_photo,
        )


async def _get_profile(
    accounts: AccountRepository,
    account_id: UUID,
    *,
    for_update: bool,
    required_role: str | None = None,
) -> tuple[Profile, bool]:
    record = await accounts.find_profile(account_id, for_update=for_update)

    if record is None:
        raise OperationRejectedError("session_required")

    profile = Profile(account_id, record.name, record.timezone, record.role)

    if required_role is not None:
        profile.require_role(required_role)

    return profile, record.has_photo


@dataclass(frozen=True, slots=True)
class ProfileService:
    transaction: TransactionFactory
    now: Callable[[], datetime]
    process_photo: PhotoProcessor
    upload_slots: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(2))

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
            profile, has_photo = await _get_profile(
                tx.accounts, session.account_id, for_update=False, required_role=required_role
            )

            if session.is_renewed:
                await tx.commit()

            return MyProfile.from_profile(profile, session, has_photo)

    @use_case
    async def update_my_profile(
        self, token: str, changes: ProfileChanges, *, expected_account: UUID
    ) -> MyProfile:
        async with self.transaction() as tx:
            session = await get_session(
                tx.sessions, token, self.now(), active=True, expected_account=expected_account
            )
            profile, has_photo = await _get_profile(
                tx.accounts, session.account_id, for_update=True
            )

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

            return MyProfile.from_profile(changed, session, has_photo)

    @staticmethod
    def check_photo_size(size: int) -> None:
        if size > MAX_PHOTO_SIZE:
            raise OperationRejectedError("photo_too_large")

    async def get_photo(self, account_id: UUID) -> ProfilePhoto:
        async with self.transaction() as tx:
            photo = await tx.photos.find(account_id)

            if photo is None:
                raise OperationRejectedError("not_found")

            return photo

    async def replace_photo(self, account_id: UUID, data: bytes) -> None:
        self.check_photo_size(len(data))

        photo = await self.process_photo(data)

        if photo is None:
            raise OperationRejectedError("invalid_photo")

        async with self.transaction() as tx:
            await _get_profile(tx.accounts, account_id, for_update=True)
            await tx.photos.save(account_id, photo)
            await tx.commit()

    async def remove_photo(self, account_id: UUID) -> None:
        async with self.transaction() as tx:
            await _get_profile(tx.accounts, account_id, for_update=True)
            await tx.photos.delete(account_id)
            await tx.commit()
