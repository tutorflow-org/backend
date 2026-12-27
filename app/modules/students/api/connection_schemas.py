"""Форматы приглашений и доступного ученику расписания."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class InvitationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: SecretStr = Field(min_length=1, max_length=512, repr=False)


class ConnectionChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["issue", "revoke", "disconnect"]
    expected_id: UUID | None


class ConnectionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    state: Literal["none", "pending", "expired", "connected"]
    id: UUID | None
    token: str | None = Field(repr=False)
    expires_at: datetime | None
    student_name: str | None


class InvitationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    tutor_name: str
    already_connected: bool


class TutorView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    archived: bool


class StudentLessonView(BaseModel):
    topic: str | None = None
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    tutor_id: UUID
    tutor_name: str
    starts_at: datetime
    ends_at: datetime
    status: Literal["planned", "completed", "cancelled"]
    overlaps: bool


class StudentCalendarView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    tutors: list[TutorView]
    lessons: list[StudentLessonView]
    next_lesson: StudentLessonView | None
