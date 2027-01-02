"""Доступ к документам владельца и попыткам текущего подключения."""

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from uuid import UUID

from sqlalchemy import Subquery, delete, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.database import lock_owner, utc

from ..application.ports import Access, Attempt, Data, File, Header, Issue, Version
from .models import (
    AssessmentRow,
    AssetRow,
    AttemptRow,
    CorrectionRow,
    IssueRow,
    KeyRow,
    TagRow,
    VersionRow,
)


@dataclass(frozen=True, slots=True)
class Sources:
    students: Subquery
    connections: Subquery
    lessons: Subquery
    reserve_files: Callable[[AsyncSession, UUID, tuple[UUID, ...], datetime], Awaitable[bool]]
    read_file: Callable[[AsyncSession, UUID, UUID], Awaitable[File | None]]
    external_card: Callable[[AsyncSession, UUID], Awaitable[dict[str, object] | None]] | None = None


def _values(row: object, record: type[Issue] | type[Attempt] | type[Version]) -> Data:
    data: Data = {}

    for field in fields(record):
        value = getattr(row, field.name)
        data[field.name] = utc(value) if isinstance(value, datetime) else value

    return data


def _version(row: VersionRow) -> Version:
    return Version(**_values(row, Version))


def _header(row: VersionRow, count: int) -> Header:
    return Header(
        row.id,
        row.assessment_id,
        row.tutor_id,
        row.kind,
        row.title,
        row.instruction,
        row.subject,
        row.tags,
        count,
        row.incomplete,
        row.duplicates,
        row.exam_revision,
        row.duration,
        utc(row.created_at),
    )


def _issue(row: IssueRow) -> Issue:
    return Issue(**_values(row, Issue))


def _attempt(row: AttemptRow) -> Attempt:
    return Attempt(**_values(row, Attempt))


@dataclass(frozen=True, slots=True)
class SqlAssessments:
    session: AsyncSession
    owner: UUID
    sources: Sources

    def _catalog(self):
        return (
            select(VersionRow)
            .join(AssessmentRow, AssessmentRow.version_id == VersionRow.id)
            .where(AssessmentRow.tutor_id == self.owner, AssessmentRow.deleted_at.is_(None))
        )

    async def current(self, assessment: UUID) -> Version | None:
        row = await self.session.scalar(self._catalog().where(AssessmentRow.id == assessment))

        return _version(row) if row else None

    async def version(self, version: UUID, *, bank: bool = False) -> Version | None:
        query = select(VersionRow).where(VersionRow.id == version)

        if bank:
            query = query.join(AssessmentRow, AssessmentRow.id == VersionRow.assessment_id).where(
                AssessmentRow.deleted_at.is_(None), VersionRow.tutor_id == self.owner
            )
        else:
            c = self.sources.connections.c
            grants = (
                select(IssueRow.version_id)
                .join(self.sources.connections, c.id == IssueRow.connection_id)
                .where(c.account_id == self.owner)
            )
            query = query.where(or_(VersionRow.tutor_id == self.owner, VersionRow.id.in_(grants)))

        row = await self.session.scalar(query)

        return _version(row) if row else None

    async def catalog(
        self,
        kind: str | None,
        search: str | None,
        tag: str | None,
        subject: str | None,
        offset: int,
        limit: int,
    ) -> list[Header]:
        query = (
            self._catalog()
            .options(defer(VersionRow.cards))
            .add_columns(func.json_array_length(VersionRow.cards))
        )

        if kind:
            query = query.where(VersionRow.kind == kind)

        if subject:
            query = query.where(VersionRow.subject == subject)

        if search:
            query = query.where(VersionRow.title.icontains(search, autoescape=True))

        if tag:
            query = query.where(
                VersionRow.id.in_(select(TagRow.version_id).where(TagRow.value == tag))
            )

        return [
            _header(row, count)
            for row, count in await self.session.execute(
                query.order_by(VersionRow.id.desc()).offset(offset).limit(limit)
            )
        ]

    async def publish(self, version: Version, *, bank: bool) -> None:
        if bank:
            if version.previous_id:
                await self.session.execute(
                    update(AssessmentRow)
                    .where(
                        AssessmentRow.id == version.assessment_id,
                        AssessmentRow.tutor_id == self.owner,
                    )
                    .values(version_id=version.id)
                )
            else:
                self.session.add(
                    AssessmentRow(
                        id=version.assessment_id, tutor_id=self.owner, version_id=version.id
                    )
                )
                await self.session.flush()

        self.session.add(VersionRow(**asdict(version)))
        await self.session.flush()
        self.session.add_all(TagRow(version_id=version.id, value=t) for t in set(version.tags))

    async def delete(self, assessment: UUID, now: datetime) -> None:
        await self.session.execute(
            update(AssessmentRow)
            .where(AssessmentRow.id == assessment, AssessmentRow.tutor_id == self.owner)
            .values(deleted_at=now)
        )

    async def external(self, identifier: UUID) -> Data | None:
        if self.sources.external_card is None:
            return None

        return await self.sources.external_card(self.session, identifier)

    async def reserve(self, owner: UUID, files: tuple[UUID, ...], now: datetime) -> bool:
        return await self.sources.reserve_files(self.session, owner, files, now)

    async def content(self, owner: UUID, item: UUID) -> File | None:
        return await self.sources.read_file(self.session, owner, item)

    async def recipients(self, pairs: dict[UUID, UUID], lesson: UUID | None) -> bool:
        s = self.sources.students.c
        c = self.sources.connections.c
        query = (
            select(s.id, c.id)
            .select_from(self.sources.students)
            .join(self.sources.connections, c.student_id == s.id)
            .where(
                s.tutor_id == self.owner,
                s.archived_at.is_(None),
                s.id.in_(pairs),
                c.tutor_id == self.owner,
            )
        )

        if lesson:
            lessons = self.sources.lessons.c
            query = query.join(self.sources.lessons, lessons.student_id == s.id).where(
                lessons.id == lesson,
                lessons.tutor_id == self.owner,
                lessons.hidden_at.is_(None),
                lessons.student_excluded_at.is_(None),
                lessons.ends_at > c.connected_at,
            )

        return {
            student: connection for student, connection in await self.session.execute(query)
        } == pairs

    async def add_issues(self, issues: list[Issue], files: tuple[UUID, ...]) -> None:
        self.session.add_all(IssueRow(**asdict(issue)) for issue in issues)
        await self.session.flush()
        self.session.add_all(
            AssetRow(issue_id=issue.id, material_id=item) for issue in issues for item in files
        )

    async def update_issue(self, issue: Issue, files: tuple[UUID, ...] | None = None) -> None:
        await self.session.execute(
            update(IssueRow)
            .where(IssueRow.id == issue.id, IssueRow.tutor_id == self.owner)
            .values(**asdict(issue))
        )

        if files is not None:
            await self.session.execute(delete(AssetRow).where(AssetRow.issue_id == issue.id))
            self.session.add_all(AssetRow(issue_id=issue.id, material_id=item) for item in files)

    def _issues(self, student: bool):
        s = self.sources.students.c
        c = self.sources.connections.c
        query = (
            select(IssueRow, s.archived_at, c.account_id)
            .select_from(IssueRow)
            .join(self.sources.students, s.id == IssueRow.student_id)
            .outerjoin(self.sources.connections, c.id == IssueRow.connection_id)
        )

        return query.where(
            c.account_id == self.owner if student else IssueRow.tutor_id == self.owner
        )

    async def access(self, issue: UUID, *, student: bool) -> Access | None:
        query = self._issues(student).where(IssueRow.id == issue)

        if student:
            tutor = await self.session.scalar(query.with_only_columns(IssueRow.tutor_id))

            if tutor is None:
                return None

            await lock_owner(self.session, tutor)

        row = (await self.session.execute(query)).one_or_none()

        return Access(_issue(row[0]), row[1] is not None, row[2]) if row else None

    async def list_issues(
        self,
        student: bool,
        offset: int,
        limit: int,
        batch_id: UUID | None,
        student_id: UUID | None,
        attention_at: datetime | None,
    ) -> list[tuple[Access, Header]]:
        query = (
            self._issues(student)
            .join(VersionRow, VersionRow.id == IssueRow.version_id)
            .add_columns(VersionRow, func.json_array_length(VersionRow.cards))
            .options(defer(VersionRow.cards))
        )

        if batch_id:
            query = query.where(IssueRow.batch_id == batch_id)

        if student_id:
            query = query.where(IssueRow.student_id == student_id)

        if attention_at is not None:
            query = query.where(
                IssueRow.cancelled_at.is_(None),
                self.sources.students.c.archived_at.is_(None),
                self.sources.connections.c.account_id.is_not(None),
            )
            attempts = exists().where(AttemptRow.issue_id == IssueRow.id)
            ongoing = attempts.where(AttemptRow.stopped_at.is_(None))

            if student:
                available = or_(IssueRow.due_at.is_(None), IssueRow.due_at > attention_at)
                query = query.where(
                    ongoing.where(AttemptRow.submitted_at.is_(None)) | (~attempts & available)
                )
            else:
                query = query.where(
                    ongoing.where(
                        AttemptRow.submitted_at.is_not(None), AttemptRow.graded_at.is_(None)
                    )
                )

        return [
            (Access(_issue(issue), archived is not None, account), _header(version, count))
            for issue, archived, account, version, count in await self.session.execute(
                query.order_by(IssueRow.id.desc()).offset(offset).limit(limit)
            )
        ]

    async def progress(self, ids: list[UUID]) -> dict[UUID, Data]:
        if not ids:
            return {}

        query = select(
            AttemptRow.issue_id,
            AttemptRow.id,
            AttemptRow.number,
            AttemptRow.score,
            AttemptRow.submitted_at,
            AttemptRow.stopped_at,
            AttemptRow.graded_at,
        ).where(AttemptRow.issue_id.in_(ids))
        result: dict[UUID, Data] = {}

        for row in await self.session.execute(query):
            data = result.setdefault(row.issue_id, {"attempt_count": 0})
            data["attempt_count"] += 1

            if row.stopped_at is None:
                if row.submitted_at is None:
                    data["active_attempt"] = row.id
                elif row.graded_at is None:
                    data["needs_review"] = True
                else:
                    data["best"] = max(row.score, data.get("best", 0))

        return result

    async def record_correction(self, identifier: UUID, results: dict[str, str]) -> None:
        self.session.add(CorrectionRow(id=identifier, tutor_id=self.owner, results=results))

    async def correction(self, identifier: UUID) -> dict[str, str]:
        result = await self.session.scalar(
            select(CorrectionRow.results).where(
                CorrectionRow.id == identifier, CorrectionRow.tutor_id == self.owner
            )
        )

        return result or {}

    async def attempts(self, issue: UUID) -> list[Attempt]:
        query = select(AttemptRow).where(AttemptRow.issue_id == issue).order_by(AttemptRow.number)

        return [_attempt(row) for row in await self.session.scalars(query)]

    async def insert_attempt(self, attempt: Attempt) -> None:
        self.session.add(AttemptRow(**asdict(attempt)))

    async def update_attempt(self, attempt: Attempt) -> None:
        await self.session.execute(
            update(AttemptRow)
            .where(AttemptRow.id == attempt.id, AttemptRow.issue_id == attempt.issue_id)
            .values(**asdict(attempt))
        )

    async def due(self, now: datetime) -> list[tuple[UUID, UUID]]:
        c = self.sources.connections.c
        query = (
            select(IssueRow.tutor_id, IssueRow.id)
            .join(AttemptRow, AttemptRow.issue_id == IssueRow.id)
            .join(self.sources.connections, c.id == IssueRow.connection_id)
            .where(
                IssueRow.cancelled_at.is_(None),
                AttemptRow.submitted_at.is_(None),
                AttemptRow.stopped_at.is_(None),
                or_(IssueRow.due_at <= now, AttemptRow.timer_at <= now),
            )
            .order_by(IssueRow.id)
            .limit(200)
        )

        return [(tutor, issue) for tutor, issue in await self.session.execute(query)]

    async def by_version(self, version: UUID) -> list[tuple[Issue, Attempt]]:
        c = self.sources.connections.c
        query = (
            select(IssueRow, AttemptRow)
            .join(AttemptRow, AttemptRow.issue_id == IssueRow.id)
            .join(self.sources.connections, c.id == IssueRow.connection_id)
            .where(
                IssueRow.tutor_id == self.owner,
                IssueRow.version_id == version,
                IssueRow.cancelled_at.is_(None),
                AttemptRow.submitted_at.is_not(None),
            )
            .order_by(AttemptRow.id)
        )

        return [
            (_issue(issue), _attempt(attempt))
            for issue, attempt in await self.session.execute(query)
        ]

    async def keys(self, version: UUID) -> Data:
        row = await self.session.get(KeyRow, version)

        return row.keys if row else {}

    async def save_keys(self, version: UUID, keys: Data) -> None:
        await self.session.merge(KeyRow(version_id=version, keys=keys))

    async def editable(self, source: UUID) -> list[tuple[Issue, Version, bool]]:
        started = exists().where(AttemptRow.issue_id == IssueRow.id)
        c = self.sources.connections.c
        s = self.sources.students.c
        query = (
            select(IssueRow, VersionRow, started)
            .select_from(IssueRow)
            .join(VersionRow, VersionRow.id == IssueRow.version_id)
            .join(self.sources.connections, c.id == IssueRow.connection_id)
            .join(self.sources.students, s.id == IssueRow.student_id)
            .where(
                IssueRow.tutor_id == self.owner,
                IssueRow.cancelled_at.is_(None),
                s.archived_at.is_(None),
            )
        )

        return [
            (_issue(issue), _version(version), bool(active))
            for issue, version, active in await self.session.execute(query)
            if any(card.get("bank_version_id") == str(source) for card in version.cards)
        ]
