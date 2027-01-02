"""Жизненный цикл приглашения и просмотр доступных ученику занятий."""

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from ..domain import (
    INVITATION_LIFETIME,
    invitation_state,
    may_change_connection,
    overlapping_lessons,
)
from .ports import (
    ConnectionRepository,
    ConnectionTransactions,
    Invitation,
    LessonSlot,
    OpenStudentAccess,
)
from .student_service import OperationRejectedError


@dataclass(frozen=True, slots=True)
class Connection:
    state: str
    id: UUID | None = None
    token: str | None = field(default=None, repr=False)
    expires_at: datetime | None = None
    student_name: str | None = None


@dataclass(frozen=True, slots=True)
class InvitationPreview:
    tutor_name: str
    already_connected: bool


@dataclass(frozen=True, slots=True)
class Tutor:
    connection_id: UUID
    id: UUID
    name: str
    archived: bool


@dataclass(frozen=True, slots=True)
class VisibleLesson(LessonSlot):
    tutor_id: UUID
    tutor_name: str
    overlaps: bool = False


@dataclass(frozen=True, slots=True)
class Calendar:
    tutors: list[Tutor]
    lessons: list[VisibleLesson]
    next_lesson: VisibleLesson | None


async def _connection(
    repo: ConnectionRepository, invitation: Invitation | None, now: datetime
) -> Connection:
    if invitation is None:
        return Connection("none")

    if invitation.account_id is not None:
        names = await repo.names({invitation.account_id})

        return Connection("connected", invitation.id, student_name=names[invitation.account_id])

    state = invitation_state(None, invitation.expires_at, now)

    return Connection(
        state,
        invitation.id,
        invitation.token if state == "pending" else None,
        invitation.expires_at,
    )


async def _card(repo: ConnectionRepository, tutor_id: UUID, student_id: UUID) -> bool:
    archived = await repo.card_is_archived(tutor_id, student_id)

    if archived is None:
        raise OperationRejectedError("not_found")

    return archived


def _visible(lesson: LessonSlot, tutor: Tutor) -> VisibleLesson:
    return VisibleLesson(
        lesson.id, lesson.starts_at, lesson.ends_at, lesson.status, tutor.id, tutor.name
    )


def _with_conflicts(lessons: list[VisibleLesson]) -> list[VisibleLesson]:
    overlaps = overlapping_lessons(
        [(item.starts_at, item.ends_at, item.id) for item in lessons if item.status == "planned"]
    )

    return [
        replace(item, overlaps=item.id in overlaps)
        for item in sorted(lessons, key=lambda x: (x.starts_at, x.id))
    ]


@dataclass(frozen=True, slots=True)
class ConnectionService:
    transaction: ConnectionTransactions
    now: Callable[[], datetime]
    access: OpenStudentAccess

    async def get_connection(self, tutor_id: UUID, student_id: UUID) -> Connection:
        async with self.transaction(tutor_id) as tx:
            repo = tx.repository

            await _card(repo, tutor_id, student_id)

            return await _connection(repo, await repo.current(tutor_id, student_id), self.now())

    async def change_connection(
        self, tutor_id: UUID, student_id: UUID, key: UUID, action: str, expected_id: UUID | None
    ) -> Connection:
        async with self.transaction(tutor_id) as tx:
            previous = await tx.replay(
                key, "changeStudentConnection", [student_id, action, expected_id]
            )
            repo = tx.repository
            archived = await _card(repo, tutor_id, student_id)
            current = await repo.current(tutor_id, student_id)
            now = self.now()

            if previous is not None:
                return await _connection(repo, current, now)

            state = (
                invitation_state(current.account_id, current.expires_at, now) if current else "none"
            )

            if (current.id if current else None) != expected_id or not may_change_connection(
                action, state, archived
            ):
                raise OperationRejectedError("connection_changed")

            if current is not None:
                await repo.revoke(current.id, now)

            created = None

            if action == "issue":
                created = Invitation(
                    uuid7(),
                    tutor_id,
                    student_id,
                    now + INVITATION_LIFETIME,
                    None,
                    False,
                    secrets.token_urlsafe(32),
                )

                repo.issue(created)

            await tx.commit(student_id)

            return await _connection(repo, created, now)

    async def preview_invitation(self, token: str, account_id: UUID | None) -> InvitationPreview:
        return await self._open_invitation(token, account_id, accept=False)

    async def accept_invitation(self, token: str, account_id: UUID) -> InvitationPreview:
        return await self._open_invitation(token, account_id, accept=True)

    async def _open_invitation(
        self, token: str, account_id: UUID | None, *, accept: bool
    ) -> InvitationPreview:
        async with self.access() as tx:
            repo = tx.repository
            invitation = await repo.resolve(token, lock=accept)
            now = self.now()

            if invitation is None:
                raise OperationRejectedError("invitation_unavailable")

            connected = invitation.account_id is not None

            if connected:
                if invitation.account_id != account_id:
                    raise OperationRejectedError("invitation_unavailable")
            elif invitation.archived or now >= invitation.expires_at:
                raise OperationRejectedError("invitation_unavailable")

            tutor_id = invitation.tutor_id
            names = await repo.names({tutor_id})

            if accept and not connected and account_id is not None:
                if await repo.has_account(tutor_id, account_id):
                    raise OperationRejectedError("already_linked")

                await repo.connect(invitation, account_id, now)
                await tx.commit()

            return InvitationPreview(names[tutor_id], connected)

    async def get_calendar(self, account_id: UUID, start: datetime, end: datetime) -> Calendar:
        if not (
            1900 <= start.year <= 2100
            and 1900 <= end.year <= 2100
            and timedelta(0) < end - start <= timedelta(days=100)
        ):
            raise OperationRejectedError("invalid_period")

        start, end = start.astimezone(UTC), end.astimezone(UTC)

        async with self.access() as tx:
            repo = tx.repository
            links = await repo.memberships(account_id)
            names = await repo.names({link.tutor_id for link in links})
            tutors: list[Tutor] = []
            lessons: list[VisibleLesson] = []
            upcoming: list[VisibleLesson] = []
            now = self.now()

            for link in links:
                tutor = Tutor(
                    link.connection_id,
                    link.tutor_id,
                    names[link.tutor_id],
                    link.archived_at is not None,
                )

                tutors.append(tutor)
                lessons.extend(
                    _visible(item, tutor) for item in await repo.lessons(link, start, end, now)
                )

                if not tutor.archived and (item := await repo.next_lesson(link, now)):
                    upcoming.append(_visible(item, tutor))

            return Calendar(
                tutors, _with_conflicts(lessons), _with_conflicts(upcoming)[0] if upcoming else None
            )
