"""Подтверждённые ответы и завершение попытки по единому времени сервера."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from uuid import UUID, uuid7

from ..domain import (
    automatic,
    check_limit,
    check_revision,
    deadline,
    files,
    public_card,
    record_grade,
    require_access,
    require_available,
    require_card,
    start_timer,
    totals,
    validate_answer,
    visible_grades,
)
from .commands import Adjust, Answer
from .errors import AssessmentError, use_case
from .ports import (
    Access,
    Attempt,
    Data,
    File,
    Header,
    Issue,
    Repository,
    TransactionFactory,
    Version,
)


def active(row: Attempt) -> bool:
    return row.submitted_at is None and row.stopped_at is None


def graded(row: Attempt, grades: Data, at: datetime) -> Attempt:
    score, pending = totals(grades)

    return replace(
        row,
        grades=grades,
        score=None if pending else score,
        graded_at=None if pending else at,
        revision=row.revision + 1,
    )


async def effective_cards(repo: Repository, version: Version) -> list[Data]:
    corrected = await repo.keys(version.id)

    return [
        card | {"keys": corrected[str(pos)]} if str(pos) in corrected else card
        for pos, card in enumerate(version.cards, 1)
    ]


async def finish(repo: Repository, row: Attempt, version: Version, at: datetime) -> Attempt:
    grades: Data = {}

    for pos, card in enumerate(await effective_cards(repo, version), 1):
        key = str(pos)
        value = automatic(card, row.answers.get(key))
        grades[key] = record_grade(None, value, None, at, None, False)

    result = graded(replace(row, submitted_at=at), grades, at)

    await repo.update_attempt(result)

    return result


@dataclass(frozen=True, slots=True)
class TestRun:
    access: Access
    version: Version
    attempts: list[Attempt]

    @property
    def issue(self) -> Issue:
        return self.access.issue

    def current(self) -> Attempt | None:
        if self.attempts and active(self.attempts[-1]):
            return self.attempts[-1]

        return None

    def playing(self, attempt_id: UUID) -> Attempt:
        row = self.current()

        if row is None or row.id != attempt_id:
            raise AssessmentError("attempt_closed")

        return row

    def editable(self, now: datetime) -> None:
        require_access(
            self.access.archived, self.issue.cancelled_at is not None, self.issue.due_at, now
        )


async def load(
    repo: Repository, identifier: UUID, student: bool, clock: Callable[[], datetime]
) -> TestRun:
    access = await repo.access(identifier, student=student)

    if access is None:
        raise AssessmentError("assessment_not_found")

    version = await repo.version(access.issue.version_id)

    if version is None:
        raise AssessmentError("assessment_not_found")

    rows = await repo.attempts(identifier)
    run = TestRun(access, version, rows)

    if (row := run.current()) and access.account_id and not access.issue.cancelled_at:
        end = deadline(access.issue.due_at, row.timer_at)

        if end and end <= clock():
            rows[-1] = await finish(repo, row, version, end)

    return run


def describe(access: Access, version: Version | Header, student: bool) -> Data:
    issue = access.issue

    return {
        "id": issue.id,
        "version_id": version.id,
        "title": version.title,
        "instruction": version.instruction,
        "count": version.count,
        "duration": issue.duration,
        "limit": issue.limit,
        "lesson_id": issue.lesson_id,
        "issued_at": issue.issued_at,
        "due_at": issue.due_at,
        "cancelled_at": issue.cancelled_at,
        "corrected_at": issue.corrected_at,
        "revision": issue.revision,
        "archived": access.archived,
        "student_id": None if student else issue.student_id,
        "batch_id": None if student else issue.batch_id,
        "exam_revision": version.exam_revision,
    }


def attempt_view(attempt: Attempt, student: bool, due: datetime | None) -> Data:
    score, pending = totals(attempt.grades)
    item = asdict(attempt)

    item.pop("issue_id")

    if student:
        item["grades"] = visible_grades(attempt.grades)
    elif attempt.submitted_at is None:
        item["answers"] = {}

    return item | {
        "deadline": deadline(due, attempt.timer_at),
        "pending": pending,
        "earned": score,
        "percent": None
        if attempt.score is None
        else round(100 * attempt.score / attempt.max_points, 2),
    }


@dataclass(frozen=True, slots=True)
class AttemptService:
    transaction: TransactionFactory
    now: Callable[[], datetime]

    async def list_issues(
        self,
        owner: UUID,
        student: bool,
        offset: int,
        limit: int,
        batch_id: UUID | None = None,
        student_id: UUID | None = None,
        attention_only: bool = False,
    ) -> list[Data]:
        async with self.transaction(owner) as tx:
            rows = await tx.repository.list_issues(
                student, offset, limit, batch_id, student_id, self.now() if attention_only else None
            )

            progress = await tx.repository.progress([access.issue.id for access, _ in rows])

            return [
                describe(access, version, student) | progress.get(access.issue.id, {})
                for access, version in rows
            ]

    async def detail(self, owner: UUID, identifier: UUID, student: bool) -> Data:
        async with self.transaction(owner) as tx:
            await tx.lock()

            run = await load(tx.repository, identifier, student, self.now)

            if student:
                cards = (
                    [public_card(card) for card in run.version.cards]
                    if run.attempts and not run.issue.cancelled_at
                    else []
                )
            else:
                cards = await effective_cards(tx.repository, run.version)

            current = run.current()
            result = describe(run.access, run.version, student) | {
                "cards": cards,
                "attempt_count": len(run.attempts),
                "needs_review": any(a.submitted_at and a.graded_at is None for a in run.attempts),
                "active_attempt": current.id if current else None,
                "attempts": [
                    attempt_view(attempt, student, run.issue.due_at) for attempt in run.attempts
                ],
                "best": max((a.score for a in run.attempts if a.score is not None), default=None),
            }

            await tx.commit_projection()

            return result

    @use_case
    async def start(self, owner: UUID, key: UUID, identifier: UUID) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "startAttempt", identifier):
                return old

            run = await load(tx.repository, identifier, True, self.now)
            now = self.now()

            run.editable(now)

            row = run.current()

            if row is None:
                require_available(len(run.attempts), run.issue.limit)

                row = Attempt(
                    uuid7(),
                    identifier,
                    len(run.attempts) + 1,
                    now,
                    start_timer(now, run.issue.duration),
                    sum(c["max_points"] for c in run.version.cards),
                )

                await tx.repository.insert_attempt(row)

            await tx.commit(row.id)

            return row.id

    @use_case
    async def answer(
        self, owner: UUID, key: UUID, issue: UUID, attempt: UUID, position: int, command: Answer
    ) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(
                key, "saveTestAnswer", [issue, attempt, position, asdict(command)]
            ):
                return old

            run = await load(tx.repository, issue, True, self.now)
            row = run.playing(attempt)

            check_revision(command.revision, row.revision)

            card = require_card(run.version.cards, position)
            answers = row.answers.copy()
            answer = command.answer

            if answer is None:
                answers.pop(str(position), None)
            else:
                validate_answer(card, answer)

                items = tuple(UUID(value) for value in answer.get("files", []))

                if not await tx.repository.reserve(owner, items, self.now()):
                    raise AssessmentError("assessment_file")

                answers[str(position)] = answer

            require_access(
                run.access.archived,
                run.issue.cancelled_at is not None,
                deadline(run.issue.due_at, row.timer_at),
                self.now(),
            )
            await tx.repository.update_attempt(
                replace(row, answers=answers, revision=row.revision + 1)
            )
            await tx.commit(row.id)

            return row.id

    @use_case
    async def submit(
        self, owner: UUID, key: UUID, issue: UUID, attempt: UUID, allow_empty: bool
    ) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "submitAttempt", [issue, attempt, allow_empty]):
                return old

            run = await load(tx.repository, issue, True, self.now)
            row = run.playing(attempt)
            now = self.now()

            require_access(
                run.access.archived,
                run.issue.cancelled_at is not None,
                deadline(run.issue.due_at, row.timer_at),
                now,
            )

            if not allow_empty and len(row.answers) < len(run.version.cards):
                raise AssessmentError("missing_answers")

            await finish(tx.repository, row, run.version, now)
            await tx.commit(row.id)

            return row.id

    @use_case
    async def adjust(self, owner: UUID, key: UUID, issue: UUID, changes: Adjust) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "updateTestLimits", [issue, asdict(changes)]):
                return old

            run = await load(tx.repository, issue, False, self.now)

            check_revision(changes.revision, run.issue.revision)
            check_limit(run.issue.limit, changes.limit)
            require_access(
                run.access.archived,
                run.issue.cancelled_at is not None or not run.access.account_id,
                changes.due_at,
                self.now(),
            )
            await tx.repository.update_issue(
                replace(
                    run.issue,
                    limit=changes.limit,
                    duration=changes.duration,
                    due_at=changes.due_at,
                    revision=changes.revision + 1,
                )
            )
            await tx.commit(issue)

            return issue

    @use_case
    async def stop(self, owner: UUID, key: UUID, issue: UUID) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(key, "cancelTestIssue", issue):
                return old

            run = await load(tx.repository, issue, False, self.now)
            now = self.now()

            if not run.issue.cancelled_at:
                if row := run.current():
                    await tx.repository.update_attempt(
                        replace(row, stopped_at=now, revision=row.revision + 1)
                    )

                await tx.repository.update_issue(
                    replace(run.issue, cancelled_at=now, revision=run.issue.revision + 1)
                )

            await tx.commit(issue)

            return issue

    async def expire(self) -> None:
        async with self.transaction(UUID(int=0)) as tx:
            due = await tx.repository.due(self.now())

        for tutor, identifier in due:
            async with self.transaction(tutor) as tx:
                await tx.lock()

                try:
                    await load(tx.repository, identifier, False, self.now)
                except AssessmentError:
                    continue

                await tx.commit_projection()

    async def file(self, owner: UUID, issue: UUID, item: UUID, student: bool) -> File:
        async with self.transaction(owner) as tx:
            await tx.lock()

            run = await load(tx.repository, issue, student, self.now)
            source = None

            if item in files(run.version.cards) and (
                not student or run.attempts and not run.issue.cancelled_at
            ):
                source = run.issue.tutor_id
            elif any(
                str(item) in a.get("files", [])
                for row in run.attempts
                if (student or row.submitted_at)
                for a in row.answers.values()
            ):
                source = run.access.account_id

            if source is None or (data := await tx.repository.content(source, item)) is None:
                raise AssessmentError("assessment_not_found")

            await tx.commit_projection()

            return data
