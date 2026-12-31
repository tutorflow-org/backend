"""Доступ к работам через карточку и текущую привязку, запись истории в транзакции."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid7

from sqlalchemy import Subquery, and_, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import lock_owner, utc

from ..application.ports import Answer, Event, RecipientState, Record, Selection
from .models import DraftRow, HomeworkEventRow, HomeworkFileRow, HomeworkRow


def _instant(value: datetime | None) -> datetime | None:
    return utc(value) if value is not None else None


def _record(row: HomeworkRow, archived: datetime | None, connection: UUID | None) -> Record:
    return Record(
        row.id,
        row.batch_id,
        row.tutor_id,
        row.student_id,
        row.connection_id,
        row.lesson_id,
        row.title,
        row.instruction,
        tuple(map(UUID, row.files)),
        row.completion,
        row.grading,
        row.maximum,
        utc(row.assigned_at),
        _instant(row.due_at),
        row.version,
        utc(row.changed_at),
        row.status,
        _instant(row.first_submitted_at),
        _instant(row.submitted_at),
        _instant(row.graded_at),
        row.grade,
        archived is not None,
        not row.pending and connection is None,
    )


def _event(item: UUID, event: Event) -> HomeworkEventRow:
    return HomeworkEventRow(
        id=event.id,
        homework_id=item,
        kind=event.kind,
        occurred_at=event.occurred_at,
        actor_id=event.actor_id,
        title=event.title,
        instruction=event.instruction,
        answer=event.answer,
        files=list(map(str, event.files)),
        grade=event.grade,
        comment=event.comment,
        due_at=event.due_at,
    )


def _links(work: Record) -> list[HomeworkFileRow]:
    return [
        HomeworkFileRow(id=uuid7(), issue_id=work.id, material_id=file, linked_at=work.changed_at)
        for file in work.files
    ]


@dataclass(frozen=True, slots=True)
class Directory:
    students: Subquery
    connections: Subquery
    lessons: Subquery
    reserve_files: Callable[[AsyncSession, UUID, tuple[UUID, ...], datetime], Awaitable[bool]]
    read_file: Callable[[AsyncSession, UUID, UUID], Awaitable[tuple[str, str, bytes] | None]]

    async def activate(
        self, session: AsyncSession, tutor: UUID, student: UUID, now: datetime
    ) -> None:
        c = self.connections.c
        connection = (
            await session.execute(
                select(c.id, c.first_connection).where(c.tutor_id == tutor, c.student_id == student)
            )
        ).one_or_none()

        if connection is None:
            return

        rows = (
            await session.scalars(
                select(HomeworkRow)
                .where(
                    HomeworkRow.tutor_id == tutor,
                    HomeworkRow.student_id == student,
                    HomeworkRow.pending.is_(True),
                )
                .with_for_update()
            )
        ).all()

        for row in rows:
            row.pending = False

            if (
                not connection.first_connection
                or row.status != "assigned"
                or (row.due_at and utc(row.due_at) <= now)
            ):
                continue

            row.connection_id = connection.id
            row.changed_at = now
            row.version = uuid7()

            session.add(_event(row.id, Event(row.version, "connected", now, tutor)))


@dataclass(frozen=True, slots=True)
class SqlHomework:
    session: AsyncSession
    owner: UUID
    directory: Directory

    async def recipients(self, students: list[UUID], lesson: UUID | None) -> list[RecipientState]:
        s = self.directory.students.c
        c = self.directory.connections.c
        query = (
            select(s.id, c.id.label("link"), s.archived_at)
            .select_from(self.directory.students)
            .outerjoin(
                self.directory.connections, and_(s.id == c.student_id, s.tutor_id == c.tutor_id)
            )
            .where(s.tutor_id == self.owner, s.id.in_(students))
        )

        if lesson is not None:
            lessons = self.directory.lessons.c

            query = query.join(
                self.directory.lessons,
                and_(lessons.student_id == s.id, lessons.tutor_id == s.tutor_id),
            ).where(
                lessons.id == lesson,
                lessons.hidden_at.is_(None),
                or_(
                    c.id.is_(None),
                    and_(lessons.student_excluded_at.is_(None), lessons.ends_at > c.connected_at),
                ),
            )

        return [
            RecipientState(row.id, row.link, row.archived_at is not None)
            for row in await self.session.execute(query)
        ]

    async def reserve(self, items: tuple[UUID, ...], now: datetime) -> bool:
        return await self.directory.reserve_files(self.session, self.owner, items, now)

    async def file(self, owner: UUID, file: UUID) -> tuple[str, str, bytes] | None:
        return await self.directory.read_file(self.session, owner, file)

    async def insert(self, works: list[Record]) -> None:
        self.session.add_all(
            HomeworkRow(
                id=w.id,
                batch_id=w.batch_id,
                tutor_id=w.tutor_id,
                student_id=w.student_id,
                connection_id=w.connection_id,
                pending=w.connection_id is None,
                lesson_id=w.lesson_id,
                title=w.title,
                instruction=w.instruction,
                files=list(map(str, w.files)),
                completion=w.completion,
                grading=w.grading,
                maximum=w.maximum,
                status=w.status,
                assigned_at=w.assigned_at,
                due_at=w.due_at,
                version=w.version,
                changed_at=w.changed_at,
            )
            for w in works
        )
        await self.session.flush()

        for work in works:
            initial = Event(
                work.version,
                "assigned",
                work.assigned_at,
                self.owner,
                title=work.title,
                instruction=work.instruction,
                files=work.files,
                due_at=work.due_at,
            )

            self.session.add(_event(work.id, initial))
            self.session.add_all(_links(work))

    def _visible(self, student: bool):
        s = self.directory.students.c
        c = self.directory.connections.c
        query = (
            select(HomeworkRow, s.archived_at, c.id)
            .select_from(HomeworkRow)
            .join(
                self.directory.students,
                and_(HomeworkRow.student_id == s.id, HomeworkRow.tutor_id == s.tutor_id),
            )
            .outerjoin(
                self.directory.connections,
                and_(
                    HomeworkRow.connection_id == c.id,
                    c.student_id == s.id,
                    c.tutor_id == s.tutor_id,
                ),
            )
        )

        return query.where(
            c.account_id == self.owner if student else HomeworkRow.tutor_id == self.owner
        )

    async def find(self, item: UUID, student: bool, lock: bool = False) -> Record | None:
        query = self._visible(student).where(HomeworkRow.id == item)

        if lock:
            if student:
                tutor = await self.session.scalar(query.with_only_columns(HomeworkRow.tutor_id))

                if tutor is None:
                    return None

                await lock_owner(self.session, tutor)

            query = query.with_for_update(of=HomeworkRow)

        row = (await self.session.execute(query)).one_or_none()

        return _record(*row) if row else None

    async def list_homework(
        self, student: bool, criteria: Selection, offset: int, limit: int
    ) -> list[Record]:
        query = self._visible(student)

        if criteria.student_id:
            query = query.where(HomeworkRow.student_id == criteria.student_id)

        if criteria.lesson_id:
            query = query.where(HomeworkRow.lesson_id == criteria.lesson_id)

        if criteria.batch_id:
            query = query.where(HomeworkRow.batch_id == criteria.batch_id)

        if criteria.status:
            query = query.where(HomeworkRow.status == criteria.status)

        if criteria.active_only:
            query = query.where(
                self.directory.students.c.archived_at.is_(None),
                or_(HomeworkRow.pending.is_(True), self.directory.connections.c.id.is_not(None)),
                HomeworkRow.status.in_(("assigned", "submitted", "revision")),
            )

        query = (
            query.order_by(HomeworkRow.due_at.asc().nulls_last(), HomeworkRow.id.desc())
            .offset(offset)
            .limit(limit)
        )

        return [_record(*row) for row in await self.session.execute(query)]

    async def history(self, item: UUID) -> list[Event]:
        query = (
            select(HomeworkEventRow)
            .where(HomeworkEventRow.homework_id == item)
            .order_by(HomeworkEventRow.occurred_at, HomeworkEventRow.id)
        )

        return [
            Event(
                r.id,
                r.kind,
                utc(r.occurred_at),
                r.actor_id,
                r.title,
                r.instruction,
                r.answer,
                tuple(map(UUID, r.files)),
                r.grade,
                r.comment,
                _instant(r.due_at),
            )
            for r in await self.session.scalars(query)
        ]

    async def draft(self, item: UUID) -> Answer | None:
        row = await self.session.scalar(
            select(DraftRow).where(DraftRow.homework_id == item, DraftRow.account_id == self.owner)
        )

        return Answer(row.text, tuple(map(UUID, row.files))) if row else None

    async def save_draft(self, item: UUID, answer: Answer | None) -> None:
        await self.session.execute(
            delete(DraftRow).where(DraftRow.homework_id == item, DraftRow.account_id == self.owner)
        )

        if answer:
            self.session.add(
                DraftRow(
                    homework_id=item,
                    account_id=self.owner,
                    text=answer.text,
                    files=list(map(str, answer.files)),
                )
            )

    async def save(self, work: Record, events: list[Event]) -> None:
        await self.session.execute(
            update(HomeworkRow)
            .where(HomeworkRow.id == work.id, HomeworkRow.tutor_id == work.tutor_id)
            .values(
                title=work.title,
                instruction=work.instruction,
                files=list(map(str, work.files)),
                status=work.status,
                due_at=work.due_at,
                changed_at=work.changed_at,
                first_submitted_at=work.first_submitted_at,
                submitted_at=work.submitted_at,
                graded_at=work.graded_at,
                grade=work.grade,
                version=work.version,
            )
        )

        if events[0].kind == "edited":
            await self.session.execute(
                delete(HomeworkFileRow).where(HomeworkFileRow.issue_id == work.id)
            )
            self.session.add_all(_links(work))

        self.session.add_all(_event(work.id, event) for event in events)
