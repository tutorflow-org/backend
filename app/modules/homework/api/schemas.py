"""Ввод команд и отдельные представления для преподавателя и ученика."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from ..application import Answer, Assignment, Content, Recipient, Submit


type Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
type Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=10_000)]
type Score = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=1)]
type HomeworkStatus = Literal["assigned", "submitted", "revision", "graded", "cancelled"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Target(Input):
    student_id: UUID
    connection_id: UUID | None


class Instruction(Input):
    title: Title
    instruction: str = Field(default="", max_length=20_000)
    files: list[UUID] = Field(default_factory=list[UUID], max_length=5)

    def content(self) -> Content:
        return Content(self.title, self.instruction, tuple(self.files))


class IssueHomework(Instruction):
    recipients: list[Target] = Field(min_length=1, max_length=100)
    lesson_id: UUID | None = None
    due_at: AwareDatetime | None = None
    completion: Literal["check", "solution"] = "solution"
    grading: Literal["auto", "pass", "points", "mark"] | None = None
    maximum: Score | None = None

    def command(self) -> Assignment:
        recipients = tuple(Recipient(row.student_id, row.connection_id) for row in self.recipients)

        return Assignment(
            recipients,
            self.content(),
            self.lesson_id,
            self.due_at,
            self.completion,
            self.grading,
            self.maximum,
        )


class Version(Input):
    version: UUID


class EditHomework(Instruction, Version):
    pass


class ChangeDeadline(Version):
    due_at: AwareDatetime | None


class ReturnHomework(ChangeDeadline):
    comment: Comment | None = None


class GradeHomework(Version):
    grade: Score
    comment: Comment | None = None


class SubmitHomework(Version):
    text: str = Field(default="", max_length=50_000)
    files: list[UUID] = Field(default_factory=list[UUID], max_length=5)

    def command(self) -> Submit:
        return Submit(self.version, Answer(self.text, tuple(self.files)))


class Batch(BaseModel):
    batch_id: UUID


class StudentWork(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tutor_id: UUID
    lesson_id: UUID | None
    title: str
    instruction: str
    files: list[UUID]
    completion: str
    grading: str
    maximum: Decimal | None
    status: HomeworkStatus
    assigned_at: datetime
    due_at: datetime | None
    first_submitted_at: datetime | None
    submitted_at: datetime | None
    graded_at: datetime | None
    grade: Decimal | None
    version: UUID
    changed_at: datetime
    archived: bool


class TeacherWork(StudentWork):
    student_id: UUID
    connection_id: UUID | None
    batch_id: UUID
    disconnected: bool


class HomeworkEvent(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    kind: str
    occurred_at: datetime
    actor_id: UUID | None
    title: str | None
    instruction: str | None
    files: list[UUID]
    answer: str | None
    grade: Decimal | None
    comment: str | None
    due_at: datetime | None


class Draft(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    text: str
    files: list[UUID]


class TeacherDetails(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    work: TeacherWork
    events: list[HomeworkEvent]


class StudentDetails(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    work: StudentWork
    events: list[HomeworkEvent]
    draft: Draft | None
