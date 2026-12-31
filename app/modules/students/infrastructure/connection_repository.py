"""Доступ к приглашениям и выборка занятий для подтверждённого получателя."""

import hashlib
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import lock_owner, utc

from ..application.ports import Invitation, LessonSlot, Membership
from .models import ConnectionRow, StudentRow
from .private_fields import PrivateFields


class PublicLesson(Protocol):
    @property
    def id(self) -> UUID: ...

    @property
    def starts_at(self) -> datetime: ...

    @property
    def ends_at(self) -> datetime: ...

    @property
    def status(self) -> str: ...


@dataclass(frozen=True, slots=True)
class ConnectionAdapters:
    names: Callable[[AsyncSession, set[UUID]], Awaitable[dict[UUID, str]]]
    close_access: Callable[[AsyncSession, UUID, datetime], Awaitable[None]]
    open_calendar: Callable[[AsyncSession, UUID, UUID, datetime], Awaitable[None]]
    lessons: Callable[
        [AsyncSession, UUID, UUID, datetime, datetime, datetime, datetime, datetime | None],
        Awaitable[Sequence[PublicLesson]],
    ]
    next_lesson: Callable[
        [AsyncSession, UUID, UUID, datetime, datetime], Awaitable[PublicLesson | None]
    ]


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _slot(row: PublicLesson) -> LessonSlot:
    return LessonSlot(row.id, row.starts_at, row.ends_at, row.status)


async def validate_invitation(session: AsyncSession, token: str, now: datetime) -> bool:
    valid = (
        select(ConnectionRow.id)
        .join(StudentRow)
        .where(
            ConnectionRow.token_hash == _digest(token),
            ConnectionRow.revoked_at.is_(None),
            ConnectionRow.account_id.is_(None),
            ConnectionRow.expires_at > now,
            StudentRow.archived_at.is_(None),
        )
    )

    return await session.scalar(valid) is not None


@dataclass(frozen=True, slots=True)
class SqlConnections:
    session: AsyncSession
    private: PrivateFields
    adapters: ConnectionAdapters

    async def card_is_archived(self, tutor_id: UUID, student_id: UUID) -> bool | None:
        return await self.session.scalar(
            select(StudentRow.archived_at.is_not(None)).where(
                StudentRow.id == student_id, StudentRow.tutor_id == tutor_id
            )
        )

    async def current(self, tutor_id: UUID, student_id: UUID) -> Invitation | None:
        row = await self.session.scalar(
            select(ConnectionRow).where(
                ConnectionRow.tutor_id == tutor_id,
                ConnectionRow.student_id == student_id,
                ConnectionRow.revoked_at.is_(None),
            )
        )

        if row is None:
            return None

        token = self.private.decrypt(row.encrypted_token, tutor_id, student_id, "invitation")

        return Invitation(
            row.id, tutor_id, student_id, utc(row.expires_at), row.account_id, False, token
        )

    async def resolve(self, token: str, *, lock: bool) -> Invitation | None:
        digest = _digest(token)

        if lock:
            owner = await self.session.scalar(
                select(ConnectionRow.tutor_id).where(ConnectionRow.token_hash == digest)
            )

            if owner is None:
                return None

            await lock_owner(self.session, owner)

        query = (
            select(
                ConnectionRow.id,
                ConnectionRow.tutor_id,
                ConnectionRow.student_id,
                ConnectionRow.expires_at,
                ConnectionRow.account_id,
                StudentRow.archived_at,
            )
            .join(StudentRow)
            .where(ConnectionRow.token_hash == digest, ConnectionRow.revoked_at.is_(None))
        )
        row = (await self.session.execute(query)).one_or_none()

        if row is None:
            return None

        return Invitation(
            row.id,
            row.tutor_id,
            row.student_id,
            utc(row.expires_at),
            row.account_id,
            row.archived_at is not None,
        )

    async def has_account(self, tutor_id: UUID, account_id: UUID) -> bool:
        query = select(ConnectionRow.id).where(
            ConnectionRow.tutor_id == tutor_id,
            ConnectionRow.account_id == account_id,
            ConnectionRow.revoked_at.is_(None),
        )

        return await self.session.scalar(query) is not None

    async def revoke(self, invitation_id: UUID, now: datetime) -> None:
        await self.adapters.close_access(self.session, invitation_id, now)
        await self.session.execute(
            update(ConnectionRow)
            .where(ConnectionRow.id == invitation_id)
            .values(revoked_at=now, encrypted_token=None, token_hash=None)
        )

    def issue(self, invitation: Invitation) -> None:
        if invitation.token is None:
            raise ValueError("Для нового приглашения требуется ссылка.")

        self.session.add(
            ConnectionRow(
                id=invitation.id,
                tutor_id=invitation.tutor_id,
                student_id=invitation.student_id,
                expires_at=invitation.expires_at,
                token_hash=_digest(invitation.token),
                encrypted_token=self.private.encrypt(
                    invitation.token, invitation.tutor_id, invitation.student_id, "invitation"
                ),
            )
        )

    async def connect(self, invitation: Invitation, account_id: UUID, now: datetime) -> None:
        await self.session.execute(
            update(ConnectionRow)
            .where(ConnectionRow.id == invitation.id)
            .values(account_id=account_id, connected_at=now, encrypted_token=None)
        )
        await self.session.execute(
            update(StudentRow)
            .where(
                StudentRow.id == invitation.student_id, StudentRow.tutor_id == invitation.tutor_id
            )
            .values(connection_count=StudentRow.connection_count + 1)
        )
        await self.adapters.open_calendar(
            self.session, invitation.tutor_id, invitation.student_id, now
        )

    async def names(self, ids: set[UUID]) -> dict[UUID, str]:
        return await self.adapters.names(self.session, ids)

    async def memberships(self, account_id: UUID) -> list[Membership]:
        query = (
            select(
                ConnectionRow.id.label("connection_id"),
                ConnectionRow.tutor_id,
                ConnectionRow.student_id,
                ConnectionRow.connected_at,
                StudentRow.archived_at,
            )
            .join(StudentRow)
            .where(
                ConnectionRow.account_id == account_id,
                ConnectionRow.revoked_at.is_(None),
            )
            .order_by(ConnectionRow.tutor_id)
            .with_for_update(read=True)
        )

        return [
            Membership(
                row.connection_id,
                row.tutor_id,
                row.student_id,
                utc(row.connected_at),
                utc(row.archived_at) if row.archived_at else None,
            )
            for row in await self.session.execute(query)
        ]

    async def lessons(
        self, link: Membership, start: datetime, end: datetime, now: datetime
    ) -> list[LessonSlot]:
        rows = await self.adapters.lessons(
            self.session,
            link.tutor_id,
            link.student_id,
            link.connected_at,
            start,
            end,
            now,
            link.archived_at,
        )

        return [_slot(row) for row in rows]

    async def next_lesson(self, link: Membership, now: datetime) -> LessonSlot | None:
        row = await self.adapters.next_lesson(
            self.session, link.tutor_id, link.student_id, link.connected_at, now
        )

        return _slot(row) if row else None
