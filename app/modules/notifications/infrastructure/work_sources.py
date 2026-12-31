"""Доступные события и сроки из публичных проекций работ и попыток."""

from dataclasses import dataclass
from datetime import datetime
from uuid import NAMESPACE_URL, UUID, uuid5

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

from app.database import utc

from ..application.ports import Deadline
from .models import PreferencesRow, WorkNoticeRow


@dataclass(frozen=True, slots=True)
class WorkSources:
    homework: Subquery
    history: Subquery
    issues: Subquery | None = None
    attempts: Subquery | None = None

    def _assignments(self):
        h = self.homework.c
        e = self.history.c
        last_change = (
            select(func.max(e.occurred_at))
            .where(
                e.homework_id == h.id,
                e.kind.in_(("assigned", "connected", "deadline", "returned")),
            )
            .correlate(self.homework)
            .scalar_subquery()
        )
        homework = select(
            h.id,
            h.connection_id,
            h.student_id,
            h.tutor_id,
            h.due_at,
            last_change.label("available"),
            h.status.in_(("assigned", "revision")).label("pending"),
            literal("homework").label("category"),
        )

        if self.issues is None or self.attempts is None:
            return homework.subquery()

        i, a = self.issues.c, self.attempts.c
        submitted = (
            select(a.id)
            .where(a.issue_id == i.id, a.submitted_at.is_not(None))
            .correlate(self.issues)
            .exists()
        )
        assessments = select(
            i.id,
            i.connection_id,
            i.student_id,
            i.tutor_id,
            i.due_at,
            func.coalesce(i.corrected_at, i.issued_at),
            and_(i.cancelled_at.is_(None), ~submitted),
            literal("assessment"),
        )

        return union_all(homework, assessments).subquery()

    def _events(self, owner: UUID):
        e = self.history.c
        connected = self.history.alias("activation")
        before_connection = (
            select(connected.c.id)
            .where(
                connected.c.homework_id == e.homework_id,
                connected.c.kind == "connected",
                connected.c.id > e.id,
            )
            .correlate(self.history)
            .exists()
        )
        homework = select(
            e.id,
            e.homework_id.label("work"),
            case(
                (e.kind == "connected", "homework_assigned"),
                else_=literal("homework_") + e.kind,
            ).label("kind"),
            e.occurred_at.label("instant"),
            (e.kind == "submitted").label("for_tutor"),
            cast(null(), DateTime(timezone=True)).label("deadline"),
        ).where(~before_connection)

        notices = select(
            WorkNoticeRow.id,
            WorkNoticeRow.work_id,
            WorkNoticeRow.kind,
            WorkNoticeRow.occurred_at,
            literal(False),
            WorkNoticeRow.due_at,
        ).where(WorkNoticeRow.account_id == owner)

        if self.issues is None or self.attempts is None:
            return union_all(homework, notices).subquery()

        i, a = self.issues.c, self.attempts.c
        timestamp = cast(null(), DateTime(timezone=True))
        issued = select(
            i.id, i.id, literal("assessment_assigned"), i.issued_at, literal(False), timestamp
        )
        submitted = select(
            a.id,
            a.issue_id,
            literal("assessment_submitted"),
            a.submitted_at,
            literal(True),
            timestamp,
        ).where(a.submitted_at.is_not(None))
        graded = select(
            a.id, a.issue_id, literal("assessment_graded"), a.graded_at, literal(False), timestamp
        ).where(a.graded_at.is_not(None))

        return union_all(homework, notices, issued, submitted, graded).subquery()

    def visible(self, owner: UUID, connections: Subquery, students: Subquery, now: datetime):
        assignments, events = self._assignments(), self._events(owner)
        w, e, c, s = assignments.c, events.c, connections.c, students.c
        empty = cast(null(), DateTime(timezone=True))
        active = or_(
            e.kind != "assignment_day",
            and_(
                w.pending,
                e.deadline == w.due_at,
                w.due_at > now,
                e.instant > w.available,
                or_(s.restored_at.is_(None), e.instant > s.restored_at),
            ),
        )

        return (
            select(
                e.id,
                e.kind,
                e.instant,
                cast(null(), Uuid),
                empty,
                empty,
                literal(None),
                cast(null(), JSON),
                active,
                case((w.category == "homework", w.id)),
                case((w.category == "assessment", w.id)),
                w.due_at,
            )
            .select_from(assignments)
            .join(events, e.work == w.id)
            .join(connections, c.id == w.connection_id)
            .join(students, s.id == w.student_id)
            .where(
                c.student_id == w.student_id,
                c.tutor_id == w.tutor_id,
                s.archived_at.is_(None),
                or_(
                    and_(e.for_tutor, w.tutor_id == owner),
                    and_(~e.for_tutor, c.account_id == owner),
                ),
            )
        )

    async def deadlines(
        self,
        session: AsyncSession,
        connections: Subquery,
        students: Subquery,
        now: datetime,
        until: datetime,
    ) -> list[Deadline]:
        assignments = self._assignments()
        w, c, s = assignments.c, connections.c, students.c
        query = (
            select(
                w.id,
                w.due_at,
                w.available,
                s.restored_at,
                c.id.label("link"),
                c.account_id,
                c.connected_at,
                PreferencesRow.assignment_since,
            )
            .select_from(assignments)
            .join(connections, c.id == w.connection_id)
            .join(students, s.id == w.student_id)
            .outerjoin(PreferencesRow, PreferencesRow.account_id == c.account_id)
            .where(
                w.pending,
                w.due_at > now,
                w.due_at <= until,
                c.student_id == w.student_id,
                c.tutor_id == w.tutor_id,
                s.archived_at.is_(None),
                or_(PreferencesRow.account_id.is_(None), PreferencesRow.assignment_day),
            )
        )

        return [
            Deadline(
                r.account_id,
                r.link,
                r.id,
                utc(r.due_at),
                max(
                    utc(moment)
                    for moment in (r.available, r.restored_at, r.connected_at, r.assignment_since)
                    if moment
                ),
            )
            for r in await session.execute(query)
        ]

    async def project_changes(self, session: AsyncSession, connections: Subquery) -> None:
        if self.issues is None:
            return

        i, c = self.issues.c, connections.c

        for kind, at in (
            ("assessment_cancelled", i.cancelled_at),
            ("assessment_corrected", i.corrected_at),
        ):
            exists = (
                select(WorkNoticeRow.id)
                .where(
                    WorkNoticeRow.work_id == i.id,
                    WorkNoticeRow.kind == kind,
                    WorkNoticeRow.occurred_at == at,
                )
                .exists()
            )
            query = (
                select(i.id, c.id.label("link"), c.account_id, at.label("instant"))
                .select_from(self.issues)
                .join(connections, c.id == i.connection_id)
                .where(at.is_not(None), ~exists)
            )

            for row in await session.execute(query):
                session.add(
                    WorkNoticeRow(
                        id=uuid5(NAMESPACE_URL, f"{kind}/{row.id}/{utc(row.instant).isoformat()}"),
                        work_id=row.id,
                        connection_id=row.link,
                        account_id=row.account_id,
                        occurred_at=row.instant,
                        kind=kind,
                        due_at=None,
                    )
                )
