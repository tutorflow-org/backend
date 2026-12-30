"""Доступные события, счётчик и настройки напоминаний."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from ..application import Preferences


class NoticeView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    kind: str
    created_at: datetime
    lesson_id: UUID | None
    starts_at: datetime | None
    original_start: datetime | None
    count: int | None
    days: list[int] | None
    read: bool
    homework_id: UUID | None
    assessment_id: UUID | None
    due_at: datetime | None


class InboxView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    unread: int
    items: list[NoticeView]


class ReminderSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", strict=True)
    day: bool
    hour: bool
    assignment_day: bool

    def command(self) -> Preferences:
        return Preferences(self.day, self.hour, self.assignment_day)
