"""Лента доступных изменений расписания и отправленных комплектов."""

from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import batched
from uuid import NAMESPACE_URL, UUID, uuid5, uuid7

from sqlalchemy import (
    JSON,
    DateTime,
    Subquery,
    Uuid,
    and_,
    case,
    cast,
    func,
    literal,
    null,
    or_,
    select,
    union_all,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.database import utc

from ..application.ports import Deadline, Due, Inbox, Notice, Preferences, Reminder
from .models import EventRow as Event
from .models import PreferencesRow, ReadRow, WorkNoticeRow
from .work_sources import WorkSources


@dataclass(frozen=True, slots=True)
class Sources:
    lessons: Subquery
    connections: Subquery
    students: Subquery
    deliveries: Subquery
    work: WorkSources
    closed_links: Subquery | None = None

    async def lesson_event(
        self,
        session: AsyncSession,
        lesson: UUID,
        kind: str,
        now: datetime,
        days: tuple[int, ...] | None,
    ) -> None:
        await session.flush()

        lessons = self.lessons.c
        connections = self.connections.c
        row = (
            await session.execute(
                select(lessons.starts_at, connections.id, connections.account_id)
                .select_from(self.lessons)
                .join(self.connections, connections.student_id == lessons.student_id)
                .where(
                    lessons.id == lesson,
                    lessons.hidden_at.is_(None),
                    lessons.student_excluded_at.is_(None),
                    lessons.ends_at > connections.connected_at,
                )
            )
        ).one_or_none()

        if row:
            session.add(
                Event(
                    id=uuid7(),
                    account_id=row.account_id,
                    connection_id=row.id,
                    lesson_id=lesson,
                    starts_at=row.starts_at,
                    occurred_at=now,
                    kind=kind,
                    days=list(days) if days else None,
                )
            )


@dataclass(frozen=True, slots=True)
class SqlInbox:
    session: AsyncSession
    owner: UUID
    sources: Sources

    def _visible(self, now: datetime):
        connections = self.sources.connections.c
        lessons = self.sources.lessons.c
        deliveries = self.sources.deliveries.c
        students = self.sources.students.c
        reminder = Event.kind.in_(("day", "hour"))
        hour = aliased(Event)
        superseded = (
            select(hour.id)
            .where(
                hour.lesson_id == Event.lesson_id,
                hour.account_id == Event.account_id,
                hour.connection_id.is_not_distinct_from(Event.connection_id),
                hour.starts_at == Event.starts_at,
                hour.kind == "hour",
            )
            .correlate(Event)
            .exists()
        )
        active = and_(
            lessons.status == "planned",
            lessons.starts_at == Event.starts_at,
            Event.occurred_at > lessons.remind_from,
            lessons.starts_at > now,
            students.archived_at.is_(None),
            or_(Event.kind != "day", ~superseded),
        )
        events = (
            select(
                Event.id.label("id"),
                Event.kind.label("kind"),
                Event.occurred_at.label("instant"),
                lessons.id.label("lesson"),
                lessons.starts_at.label("start"),
                Event.starts_at.label("original"),
                literal(None).label("amount"),
                Event.days.label("days"),
                case((reminder, active), else_=True).label("active"),
                cast(null(), Uuid).label("homework_id"),
                cast(null(), Uuid).label("assessment_id"),
                cast(null(), DateTime(timezone=True)).label("due_at"),
            )
            .select_from(Event)
            .join(self.sources.lessons, Event.lesson_id == lessons.id)
            .join(self.sources.students, lessons.student_id == students.id)
            .outerjoin(self.sources.connections, Event.connection_id == connections.id)
            .where(
                Event.account_id == self.owner,
                lessons.hidden_at.is_(None),
                or_(
                    and_(Event.connection_id.is_(None), lessons.tutor_id == self.owner),
                    and_(
                        connections.account_id == self.owner,
                        connections.student_id == lessons.student_id,
                        lessons.student_excluded_at.is_(None),
                        lessons.ends_at > connections.connected_at,
                    ),
                ),
            )
        )
        batches = (
            select(
                deliveries.batch_id,
                literal("materials"),
                deliveries.sent_at,
                deliveries.lesson_id,
                lessons.starts_at,
                cast(null(), DateTime(timezone=True)),
                func.count(deliveries.id),
                cast(null(), JSON),
                literal(True),
                cast(null(), Uuid),
                cast(null(), Uuid),
                cast(null(), DateTime(timezone=True)),
            )
            .select_from(self.sources.deliveries)
            .outerjoin(self.sources.lessons, lessons.id == deliveries.lesson_id)
            .where(deliveries.account_id == self.owner)
            .group_by(
                deliveries.batch_id, deliveries.sent_at, deliveries.lesson_id, lessons.starts_at
            )
        )
        work = self.sources.work.visible(
            self.owner, self.sources.connections, self.sources.students, now
        )

        if self.sources.closed_links is None:
            available = union_all(events, batches, work).subquery()
        else:
            closed = self.sources.closed_links.c
            empty = cast(null(), DateTime(timezone=True))
            closure = (
                select(
                    closed.id,
                    literal("connection_closed"),
                    func.max(closed.closed_at),
                    cast(null(), Uuid),
                    empty,
                    empty,
                    literal(None),
                    cast(null(), JSON),
                    literal(True),
                    cast(null(), Uuid),
                    cast(null(), Uuid),
                    empty,
                )
                .where(closed.owner == self.owner, closed.kind == "connection_closed")
                .group_by(closed.id)
            )
            available = union_all(events, batches, work, closure).subquery()

        a = available.c
        unread = and_(ReadRow.event_id.is_(None), a.active)

        return (
            select(available, unread.label("unread"))
            .outerjoin(ReadRow, and_(ReadRow.event_id == a.id, ReadRow.account_id == self.owner))
            .subquery()
        )

    async def inbox(self, offset: int, limit: int, unread: bool, now: datetime) -> Inbox:
        visible = self._visible(now)
        v = visible.c
        count = await self.session.scalar(select(func.count()).select_from(visible).where(v.unread))
        query = select(visible).order_by(v.instant.desc(), v.id.desc()).offset(offset).limit(limit)

        if unread:
            query = query.where(v.unread)

        return Inbox(
            count or 0,
            [
                Notice(
                    r.id,
                    r.kind,
                    utc(r.instant),
                    r.lesson,
                    utc(r.start) if r.start else None,
                    utc(r.original) if r.original else None,
                    r.amount,
                    r.days,
                    not r.unread,
                    r.homework_id,
                    r.assessment_id,
                    utc(r.due_at) if r.due_at else None,
                )
                for r in await self.session.execute(query)
            ],
        )

    async def read(self, item: UUID | None, now: datetime) -> bool:
        v = self._visible(now).c
        query = select(v.id, v.unread)

        if item:
            query = query.where(v.id == item)
        else:
            query = query.where(v.unread)

        rows = (await self.session.execute(query)).all()

        self.session.add_all(
            ReadRow(account_id=self.owner, event_id=r.id, read_at=now) for r in rows if r.unread
        )

        return item is None or bool(rows)

    async def settings(self) -> Preferences:
        row = await self.session.get(PreferencesRow, self.owner)

        return (
            Preferences(row.day_since is not None, row.hour_since is not None, row.assignment_day)
            if row
            else Preferences()
        )

    async def configure(self, prefs: Preferences, now: datetime) -> None:
        row = await self.session.get(PreferencesRow, self.owner)

        if row is None:
            row = PreferencesRow(
                account_id=self.owner,
                assignment_day=True,
                day_since=datetime(1970, 1, 1, tzinfo=UTC),
                hour_since=datetime(1970, 1, 1, tzinfo=UTC),
            )

            self.session.add(row)

        row.day_since = (row.day_since or now) if prefs.day else None
        row.hour_since = (row.hour_since or now) if prefs.hour else None

        if row.assignment_day != prefs.assignment_day:
            row.assignment_since = now if prefs.assignment_day else None

        row.assignment_day = prefs.assignment_day

    async def candidates(self, now: datetime, until: datetime) -> list[Reminder]:
        lessons = self.sources.lessons.c
        connections = self.sources.connections.c
        students = self.sources.students.c
        query = (
            select(
                lessons.id,
                lessons.tutor_id,
                lessons.starts_at,
                lessons.remind_from,
                lessons.student_excluded_at,
                connections.id.label("link"),
                connections.account_id,
                connections.connected_at,
            )
            .select_from(self.sources.lessons)
            .join(self.sources.students, lessons.student_id == students.id)
            .outerjoin(self.sources.connections, lessons.student_id == connections.student_id)
            .where(
                lessons.starts_at > now,
                lessons.starts_at <= until,
                lessons.status == "planned",
                lessons.hidden_at.is_(None),
                students.archived_at.is_(None),
            )
        )
        slots = (await self.session.execute(query)).all()

        if not slots:
            return []

        ids = {r.tutor_id for r in slots} | {r.account_id for r in slots if r.account_id}
        prefs = {
            p.account_id: p
            for p in await self.session.scalars(
                select(PreferencesRow).where(PreferencesRow.account_id.in_(ids))
            )
        }
        result: list[Reminder] = []

        for row in slots:
            start = utc(row.starts_at)
            available = utc(row.remind_from)

            for account, link in ((row.tutor_id, None), (row.account_id, row.link)):
                if not account or (link and row.student_excluded_at is not None):
                    continue

                enabled = max(available, utc(row.connected_at)) if link else available
                p = prefs.get(account)
                day = enabled if p is None else utc(p.day_since) if p.day_since else None
                hour = enabled if p is None else utc(p.hour_since) if p.hour_since else None

                result.append(Reminder(account, link, row.id, start, enabled, day, hour))

        return result

    async def deadlines(self, now: datetime, until: datetime) -> list[Deadline]:
        return await self.sources.work.deadlines(
            self.session,
            self.sources.connections,
            self.sources.students,
            now,
            until,
        )

    async def remind(self, pending: list[Due], work: list[tuple[Deadline, datetime]]) -> None:
        await self.sources.work.project_changes(self.session, self.sources.connections)

        reminders: dict[UUID, WorkNoticeRow] = {}

        for job, instant in work:
            reminder_id = uuid5(
                NAMESPACE_URL, f"assignment/{job.connection}/{job.work_id}/{job.due_at.isoformat()}"
            )
            reminders[reminder_id] = WorkNoticeRow(
                id=reminder_id,
                account_id=job.account,
                connection_id=job.connection,
                work_id=job.work_id,
                occurred_at=instant,
                due_at=job.due_at,
                kind="assignment_day",
            )

        for group in batched(reminders, 500, strict=False):
            existing = set(
                await self.session.scalars(
                    select(WorkNoticeRow.id).where(WorkNoticeRow.id.in_(group))
                )
            )

            self.session.add_all(reminders[key] for key in group if key not in existing)

        events: dict[UUID, Event] = {}

        for item in pending:
            target = item.target
            event_id = uuid5(
                NAMESPACE_URL,
                f"reminder/{target.account}/{target.connection}/{target.lesson}/{target.start.isoformat()}/{item.kind}",
            )
            events[event_id] = Event(
                id=event_id,
                account_id=target.account,
                connection_id=target.connection,
                lesson_id=target.lesson,
                kind=item.kind,
                occurred_at=item.instant,
                starts_at=target.start,
                days=None,
            )

        for batch in batched(events, 500, strict=False):
            existing = set(await self.session.scalars(select(Event.id).where(Event.id.in_(batch))))

            self.session.add_all(events[key] for key in batch if key not in existing)
