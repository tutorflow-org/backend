"""Передача моментов времени, подтверждений пересечений и результатов занятия."""

from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt

from ..application import CreateLesson, Slot


def _parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Укажите дату и время со смещением.")

    parsed = datetime.fromisoformat(value)

    if parsed.utcoffset() is None:
        raise ValueError("Укажите часовой пояс.")

    try:
        parsed.astimezone(UTC)
    except OverflowError as error:
        raise ValueError("Укажите допустимую дату.") from error

    return parsed


Timestamp = Annotated[datetime, BeforeValidator(_parse_timestamp)]


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    starts_at: Timestamp
    ends_at: Timestamp


class LessonInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: UUID
    starts_at: Timestamp
    duration: StrictInt = Field(ge=1, le=720, description="Минуты")
    price: StrictInt = Field(
        ge=0, le=999999, description="Целые рубли за занятие. Ноль означает бесплатно."
    )
    confirmed_overlaps: list[Confirmation] = Field(default_factory=list[Confirmation])

    def command(self) -> CreateLesson:
        return CreateLesson(
            self.student_id,
            self.starts_at,
            self.duration,
            self.price,
            tuple(Slot(s.id, s.starts_at, s.ends_at) for s in self.confirmed_overlaps),
        )


class LessonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    student_id: UUID
    student_name: str
    starts_at: datetime
    ends_at: datetime
    price: int
    status: str
    paid_on: date | None
    payment_version: UUID | None
    requires_mark: bool
