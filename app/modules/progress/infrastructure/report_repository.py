"""Ограниченные выборки по карточке репетитора или текущей связи ученика."""

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Subquery, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..application.ports import Fact, History, Snapshot
from .models import HistoryRow, ReportRow


@dataclass(frozen=True, slots=True)
class Sources:
    students: Subquery
    connections: Subquery
    lessons: Subquery
    homework: Subquery
    issues: Subquery
    versions: Subquery
    attempts: Subquery
    outcomes: Callable[
        [AsyncSession, list[UUID]], Awaitable[dict[UUID, tuple[tuple[int, ...], tuple[int, ...]]]]
    ]


def _snapshot(row: ReportRow) -> Snapshot:
    return Snapshot(
        row.id,
        row.student_id,
        row.name,
        row.start,
        row.end,
        row.comment,
        row.lines,
        utc(row.created_at),
        utc(row.expires_at) if row.expires_at else None,
        row.generation,
    )


@dataclass(frozen=True, slots=True)
class SqlReports:
    session: AsyncSession
    owner: UUID
    sources: Sources

    async def histories(self, offset: int, limit: int) -> list[History]:
        query = (
            select(HistoryRow)
            .where(HistoryRow.owner == self.owner)
            .order_by(HistoryRow.closed_at.desc(), HistoryRow.id.desc())
            .offset(offset)
            .limit(limit)
        )

        return [
            History(row.id, row.student_id, utc(row.closed_at), row.lessons, row.results, row.files)
            for row in await self.session.scalars(query)
        ]

    async def erase(self, item: UUID) -> bool:
        return (
            await self.session.scalar(
                delete(HistoryRow)
                .where(HistoryRow.owner == self.owner, HistoryRow.id == item)
                .returning(HistoryRow.id)
            )
            is not None
        )

    async def facts(
        self, subject: UUID, learner: bool, start: datetime, end: datetime
    ) -> tuple[int, int, list[Fact]] | None:
        s, c, lesson, w, i, v, a = (
            source.c
            for source in (
                self.sources.students,
                self.sources.connections,
                self.sources.lessons,
                self.sources.homework,
                self.sources.issues,
                self.sources.versions,
                self.sources.attempts,
            )
        )

        if learner:
            link = (
                await self.session.execute(
                    select(c.id, c.student_id, c.tutor_id, c.connected_at)
                    .join(self.sources.students, s.id == c.student_id)
                    .where(c.id == subject, c.account_id == self.owner, s.archived_at.is_(None))
                )
            ).one_or_none()

            if link is None:
                return None

            student, tutor = link.student_id, link.tutor_id
        else:
            student, tutor = subject, self.owner
            link = (
                await self.session.execute(
                    select(c.id, c.student_id, c.tutor_id, c.connected_at).where(
                        c.student_id == student, c.tutor_id == tutor
                    )
                )
            ).one_or_none()

            if (
                await self.session.scalar(select(s.id).where(s.id == student, s.tutor_id == tutor))
                is None
            ):
                return None

        lessons = (
            select(func.count())
            .select_from(self.sources.lessons)
            .where(
                lesson.tutor_id == tutor,
                lesson.student_id == student,
                lesson.starts_at >= start,
                lesson.starts_at < end,
                lesson.hidden_at.is_(None),
            )
        )
        work = (
            select(self.sources.homework)
            .where(
                w.tutor_id == tutor,
                w.student_id == student,
                w.assigned_at >= start,
                w.assigned_at < end,
                w.status != "cancelled",
            )
            .order_by(w.assigned_at, w.id)
        )
        tests = (
            select(
                i.id,
                i.due_at,
                v.id.label("version"),
                v.title,
                a.id.label("attempt"),
                a.number,
                a.submitted_at,
                a.graded_at,
                a.score,
                a.max_points,
            )
            .select_from(self.sources.issues)
            .join(self.sources.versions, v.id == i.version_id)
            .outerjoin(self.sources.attempts, (a.issue_id == i.id) & a.stopped_at.is_(None))
            .where(
                i.tutor_id == tutor,
                i.student_id == student,
                i.issued_at >= start,
                i.issued_at < end,
                i.cancelled_at.is_(None),
            )
            .order_by(i.issued_at, i.id, a.number)
        )

        if link is not None:
            lessons = lessons.where(
                lesson.ends_at > link.connected_at, lesson.student_excluded_at.is_(None)
            )
            work = work.where(w.connection_id == link.id)
            tests = tests.where(i.connection_id == link.id)

        facts = [
            Fact(
                row.id,
                row.title,
                row.status,
                utc(row.due_at) if row.due_at else None,
                float(row.grade) if row.grade is not None else None,
                float(row.maximum) if row.maximum is not None else None,
                row.grading,
            )
            for row in await self.session.execute(work)
        ]

        rows = (await self.session.execute(tests)).all()
        outcomes = await self.sources.outcomes(
            self.session, [r.attempt for r in rows if r.graded_at]
        )

        for row in rows:
            status = (
                "graded"
                if row.graded_at
                else "submitted"
                if row.submitted_at
                else "started"
                if row.attempt
                else "assigned"
            )

            facts.append(
                Fact(
                    row.attempt or row.id,
                    row.title,
                    status,
                    utc(row.due_at) if row.due_at else None,
                    float(row.score) if row.graded_at and row.score is not None else None,
                    float(row.max_points) if row.max_points else None,
                    "points",
                    row.version,
                    row.number,
                    row.id,
                    *outcomes.get(row.attempt, ((), ())),
                )
            )

        completed = await self.session.scalar(lessons.where(lesson.status == "completed"))
        cancelled = await self.session.scalar(lessons.where(lesson.status == "cancelled"))

        return completed or 0, cancelled or 0, facts

    def _audience(self):
        c = self.sources.connections.c

        return ReportRow.audience_id.is_not_distinct_from(
            select(c.id)
            .where(c.student_id == ReportRow.student_id, c.tutor_id == ReportRow.owner)
            .scalar_subquery()
        )

    async def save(self, report: Snapshot) -> None:
        c = self.sources.connections.c
        audience = await self.session.scalar(
            select(c.id).where(c.student_id == report.student_id, c.tutor_id == self.owner)
        )

        self.session.add(ReportRow(owner=self.owner, audience_id=audience, **asdict(report)))

    async def read(self, item: UUID, public: bool = False) -> Snapshot | None:
        query = select(ReportRow).where(ReportRow.id == item, self._audience())

        if not public:
            query = query.where(ReportRow.owner == self.owner)

        row = await self.session.scalar(query)

        return _snapshot(row) if row else None

    async def list_reports(self, student: UUID, limit: int, offset: int) -> list[Snapshot]:
        query = (
            select(ReportRow)
            .where(ReportRow.owner == self.owner, ReportRow.student_id == student, self._audience())
            .order_by(ReportRow.created_at.desc(), ReportRow.id.desc())
            .limit(limit)
            .offset(offset)
        )

        return [_snapshot(row) for row in await self.session.scalars(query)]

    async def share(self, item: UUID, generation: UUID | None, until: datetime | None) -> None:
        await self.session.execute(
            update(ReportRow)
            .where(ReportRow.owner == self.owner, ReportRow.id == item)
            .values(generation=generation, expires_at=until)
        )
