"""Прогресс участника и разрешённые поля отчёта."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ResultView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    status: str
    due_at: datetime | None
    grade: float | None
    maximum: float | None
    grading: str
    version_id: UUID | None
    attempt: int | None
    issue_id: UUID | None
    review_positions: list[int]
    skipped_positions: list[int]


class ProgressView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    lessons: int
    cancelled_lessons: int
    assignments: int
    results: list[ResultView]
    check: list[UUID]
    revise: list[UUID]
    overdue: list[UUID]
    best: list[UUID]
    next_steps: list[str]


class NewReport(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    start: date
    end: date
    comment: str = Field(default="", max_length=10000)


class ReportView(NewReport):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    lines: list[str]
    created_at: datetime
    expires_at: datetime | None


class Reference(BaseModel):
    id: UUID


class Publish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool


class Link(BaseModel):
    path: str | None


class HistoryView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    student_id: UUID | None
    closed_at: datetime
    lessons: list[str]
    results: list[dict[str, str | None]]
    files: list[str]
