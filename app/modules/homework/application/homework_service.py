"""Атомарная выдача, сохранение решения и проверка его актуальной версии."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from uuid import UUID, uuid7

from ..domain import Evaluation, Work, check_deadline, check_instruction, check_recipients
from .commands import Assignment, Cancel, Deadline, Edit, Grade, Return, Submit
from .exceptions import HomeworkError, use_case
from .ports import Details, Event, Record, Repository, Selection, TransactionFactory


async def _get(repo: Repository, item: UUID, student: bool, *, lock: bool = False) -> Record:
    record = await repo.find(item, student, lock)

    if record is None:
        raise HomeworkError("homework_unavailable")

    return record


def _work(item: Record) -> Work:
    return Work(
        item.status,
        item.due_at,
        item.archived,
        item.disconnected,
        item.connection_id is not None,
        Evaluation(item.completion, item.grading, item.maximum),
    )


async def _reserve(repo: Repository, files: tuple[UUID, ...], now: datetime) -> None:
    if files and not await repo.reserve(files, now):
        raise HomeworkError("file_unavailable")


@dataclass(frozen=True, slots=True)
class HomeworkService:
    transaction: TransactionFactory
    now: Callable[[], datetime]

    async def assign(self, owner: UUID, key: UUID, command: Assignment) -> UUID:
        with use_case():
            student_ids = [r.student_id for r in command.recipients]
            content = command.content

            check_recipients(student_ids, command.lesson_id)
            check_instruction(content.title, content.instruction, content.files)

            scale = Evaluation.resolve(command.completion, command.grading, command.maximum)

            async with self.transaction(owner) as tx:
                if old := await tx.replay(key, "assignHomework", asdict(command)):
                    return old

                recipients = await tx.repository.recipients(student_ids, command.lesson_id)
                expected = {r.student_id: r.connection_id for r in command.recipients}

                if len(recipients) != len(student_ids):
                    raise HomeworkError("homework_unavailable")

                for row in recipients:
                    if row.archived:
                        raise HomeworkError("student_archived")

                    if expected[row.student_id] != row.connection_id:
                        raise HomeworkError("recipient_changed")

                now = self.now()

                check_deadline(command.due_at, now)
                await _reserve(tx.repository, content.files, now)

                batch = uuid7()
                works = [
                    Record(
                        uuid7(),
                        batch,
                        owner,
                        r.student_id,
                        r.connection_id,
                        command.lesson_id,
                        content.title,
                        content.instruction,
                        content.files,
                        command.completion,
                        scale.grading,
                        command.maximum,
                        now,
                        command.due_at,
                        uuid7(),
                        now,
                    )
                    for r in command.recipients
                ]

                await tx.repository.insert(works)
                await tx.commit(batch)

                return batch

    async def list_homework(
        self, owner: UUID, student: bool, criteria: Selection, offset: int, limit: int
    ) -> list[Record]:
        async with self.transaction(owner) as tx:
            return await tx.repository.list_homework(student, criteria, offset, limit)

    async def get_homework(self, owner: UUID, item: UUID, student: bool) -> Details:
        async with self.transaction(owner) as tx:
            work = await _get(tx.repository, item, student)
            changes = await tx.repository.history(item)

            if student:
                boundary = next(
                    (i for i, event in enumerate(changes) if event.kind == "connected"), 0
                )
                changes = changes[boundary:]

            draft = await tx.repository.draft(item) if student else None

            return Details(work, changes, draft)

    async def get_file(
        self, owner: UUID, item: UUID, student: bool, file: UUID
    ) -> tuple[str, str, bytes]:
        async with self.transaction(owner) as tx:
            work = await _get(tx.repository, item, student)
            uploader = None

            if file in work.files and (not student or work.status != "cancelled"):
                uploader = work.tutor_id
            else:
                for event in await tx.repository.history(item):
                    if event.kind == "submitted" and file in event.files:
                        uploader = event.actor_id

                        break

                if uploader is None and student:
                    draft = await tx.repository.draft(item)

                    if draft and file in draft.files:
                        uploader = owner

            result = await tx.repository.file(uploader, file) if uploader else None

            if result is None:
                raise HomeworkError("file_unavailable")

            return result

    async def change(
        self, owner: UUID, key: UUID, item: UUID, command: Edit | Deadline | Grade | Return | Cancel
    ) -> UUID:
        with use_case():
            async with self.transaction(owner) as tx:
                action = {
                    Edit: "updateHomework",
                    Deadline: "changeHomeworkDeadline",
                    Cancel: "cancelHomework",
                    Grade: "gradeHomework",
                    Return: "returnHomework",
                }[type(command)]

                if old := await tx.replay(key, action, [item, asdict(command)]):
                    return old

                work = await _get(tx.repository, item, False, lock=True)
                rules = _work(work)

                rules.require_change(work.version, command.version)

                now = self.now()
                version = uuid7()
                changed = replace(work, version=version, changed_at=now)

                if isinstance(command, Edit):
                    content = command.content

                    rules.can_edit()
                    check_instruction(content.title, content.instruction, content.files)
                    await _reserve(tx.repository, content.files, now)

                    changed = replace(
                        changed,
                        title=content.title,
                        instruction=content.instruction,
                        files=content.files,
                    )
                    event = Event(
                        version,
                        "edited",
                        now,
                        owner,
                        title=content.title,
                        instruction=content.instruction,
                        files=content.files,
                    )
                elif isinstance(command, Deadline):
                    rules.change_deadline(command.due_at, now)

                    changed = replace(changed, due_at=command.due_at)
                    event = Event(version, "deadline", now, owner, due_at=command.due_at)
                elif isinstance(command, Cancel):
                    rules.can_cancel()

                    changed = replace(changed, status="cancelled")
                    event = Event(version, "cancelled", now, owner)
                elif isinstance(command, Grade):
                    rules.grade(command.grade)

                    changed = replace(changed, status="graded", grade=command.grade, graded_at=now)
                    event = Event(
                        version, "graded", now, owner, grade=command.grade, comment=command.comment
                    )
                else:
                    rules.return_for_revision(command.due_at, now)

                    changed = replace(
                        changed,
                        status="revision",
                        due_at=command.due_at,
                        grade=None,
                        graded_at=None,
                    )
                    event = Event(
                        version,
                        "returned",
                        now,
                        owner,
                        comment=command.comment,
                        due_at=command.due_at,
                    )

                await tx.repository.save(changed, [event])
                await tx.commit(version)

                return version

    async def submit(
        self, owner: UUID, key: UUID, item: UUID, command: Submit, *, draft: bool = False
    ) -> UUID:
        with use_case():
            async with self.transaction(owner) as tx:
                action = "saveHomeworkDraft" if draft else "submitHomework"

                if old := await tx.replay(key, action, [item, asdict(command)]):
                    await _get(tx.repository, item, True)

                    return old

                work = await _get(tx.repository, item, True, lock=True)
                rules = _work(work)
                answer = command.answer

                rules.require_change(work.version, command.version)
                rules.check_answer(answer.text, answer.files, draft, self.now())
                await _reserve(tx.repository, answer.files, self.now())

                now = self.now()

                rules.check_answer(answer.text, answer.files, draft, now)

                if draft:
                    await tx.repository.save_draft(item, answer)
                    await tx.commit(work.version)

                    return work.version

                event = Event(
                    uuid7(), "submitted", now, owner, answer=answer.text, files=answer.files
                )
                events = [event]
                changed = replace(
                    work,
                    status="submitted",
                    submitted_at=now,
                    first_submitted_at=work.first_submitted_at or now,
                    changed_at=now,
                    version=event.id,
                )

                if (grade := rules.evaluation.automatic_grade()) is not None:
                    result = Event(uuid7(), "graded", now, None, grade=grade)

                    events.append(result)

                    changed = replace(
                        changed, status="graded", grade=grade, graded_at=now, version=result.id
                    )

                await tx.repository.save_draft(item, None)
                await tx.repository.save(changed, events)
                await tx.commit(changed.version)

                return changed.version
