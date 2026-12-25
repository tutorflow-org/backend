"""Передача моментов времени, подтверждений пересечений и результатов занятия."""

from datetime import date, datetime
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt, field_validator

from ..application import CreateLesson, Slot


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class LessonInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: UUID
    starts_at: AwareDatetime
    duration: StrictInt = Field(ge=1, le=720, description="Минуты")
    price: StrictInt = Field(
        ge=0, le=999999, description="Целые рубли за занятие. Ноль означает бесплатно."
    )
    confirmed_overlaps: list[Confirmation] = Field(default_factory=list[Confirmation])

    @field_validator("starts_at", mode="before")
    @classmethod
    def require_offset(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError("Укажите дату и время со смещением.")

        return datetime.fromisoformat(value)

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
