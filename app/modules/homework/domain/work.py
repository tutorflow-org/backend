"""Правила выдачи, замены решения, доработки и оценивания задания."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID


class InvalidHomeworkError(Exception):
    pass


def check_files(files: tuple[UUID, ...]) -> None:
    if len(files) > 5 or len(files) != len(set(files)):
        raise InvalidHomeworkError("invalid_files")


def check_instruction(title: str, instruction: str, files: tuple[UUID, ...]) -> None:
    check_files(files)

    if (
        not title.strip()
        or len(title) > 200
        or len(instruction) > 20_000
        or not (instruction.strip() or files)
    ):
        raise InvalidHomeworkError("missing_instruction")


def check_deadline(due_at: datetime | None, now: datetime) -> None:
    if due_at is not None and due_at <= now:
        raise InvalidHomeworkError("invalid_deadline")


def check_recipients(students: list[UUID], lesson: UUID | None) -> None:
    if (
        not 1 <= len(students) <= 100
        or len(students) != len(set(students))
        or (lesson and len(students) != 1)
    ):
        raise InvalidHomeworkError("invalid_recipients")


@dataclass(frozen=True, slots=True)
class Evaluation:
    completion: str
    grading: str
    maximum: Decimal | None

    @classmethod
    def resolve(cls, completion: str, grading: str | None, maximum: Decimal | None) -> Evaluation:
        scale = cls(completion, grading or ("auto" if completion == "check" else "pass"), maximum)

        scale.validate()

        return scale

    def automatic_grade(self) -> Decimal | None:
        return Decimal(1) if self.grading == "auto" else None

    def validate(self) -> None:
        if self.completion not in {"check", "solution"} or self.grading not in {
            "auto",
            "pass",
            "points",
            "mark",
        }:
            raise InvalidHomeworkError("invalid_scale")

        if self.completion == "check" and self.grading != "auto":
            raise InvalidHomeworkError("invalid_scale")

        if self.grading == "points":
            if self.maximum is None or self.maximum <= 0 or self.maximum % Decimal("0.5") != 0:
                raise InvalidHomeworkError("invalid_scale")
        elif self.maximum is not None:
            raise InvalidHomeworkError("invalid_scale")

    def check_result(self, grade: Decimal) -> None:
        if self.grading == "points":
            valid = (
                self.maximum is not None
                and 0 <= grade <= self.maximum
                and grade % Decimal("0.5") == 0
            )
        elif self.grading == "mark":
            valid = grade in {1, 2, 3, 4, 5}
        else:
            valid = grade in {0, 1}

        if not valid:
            raise InvalidHomeworkError("invalid_grade")


@dataclass(frozen=True, slots=True)
class Work:
    status: str
    due_at: datetime | None
    archived: bool
    disconnected: bool
    online: bool
    evaluation: Evaluation

    def require_change(self, version: UUID, expected: UUID) -> None:
        if self.archived:
            raise InvalidHomeworkError("student_archived")

        if self.disconnected:
            raise InvalidHomeworkError("connection_closed")

        if version != expected:
            raise InvalidHomeworkError("homework_changed")

        if self.status == "cancelled":
            raise InvalidHomeworkError("homework_closed")

    def can_edit(self) -> None:
        if self.status != "assigned":
            raise InvalidHomeworkError("homework_started")

    def change_deadline(self, due_at: datetime | None, now: datetime) -> None:
        if self.status == "graded":
            raise InvalidHomeworkError("homework_closed")

        check_deadline(due_at, now)

    def can_cancel(self) -> None:
        if self.status == "graded":
            raise InvalidHomeworkError("homework_closed")

    def check_answer(self, text: str, files: tuple[UUID, ...], draft: bool, now: datetime) -> None:
        if self.status == "graded":
            raise InvalidHomeworkError("homework_closed")

        if self.due_at is not None and now >= self.due_at:
            raise InvalidHomeworkError("deadline_passed")

        check_files(files)

        if self.evaluation.completion == "check":
            if draft or text or files:
                raise InvalidHomeworkError("check_only")
        elif not draft and not (text.strip() or files):
            raise InvalidHomeworkError("missing_solution")

    def grade(self, value: Decimal) -> None:
        if self.online and self.status not in {"submitted", "graded"}:
            raise InvalidHomeworkError("missing_submission")

        self.evaluation.check_result(value)

    def return_for_revision(self, due_at: datetime | None, now: datetime) -> None:
        if self.status not in {"submitted", "graded"} or not self.online:
            raise InvalidHomeworkError("missing_submission")

        check_deadline(due_at, now)
