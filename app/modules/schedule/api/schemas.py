"""Передача моментов времени, подтверждений пересечений и результатов занятия."""

import re
from datetime import UTC, date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt, model_validator
from pydantic.json_schema import JsonSchemaValue, SkipJsonSchema

from ..application import CreateLesson, Slot, UpdateLesson, WeeklyRepeat


def _parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Укажите дату и время со смещением.")

    parsed = datetime.fromisoformat(value)

    if parsed.utcoffset() is None or not re.search(
        r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$", value
    ):
        raise ValueError("Укажите часовой пояс в формате Z или ±ЧЧ:ММ.")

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


class WeeklyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    until: date = Field(description="Последняя допустимая местная дата включительно")
    timezone: str = Field(min_length=1, max_length=128, description="Часовой пояс IANA")


class LessonInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: UUID
    starts_at: Timestamp
    duration: StrictInt = Field(ge=1, le=720, description="Минуты")
    price: StrictInt = Field(
        ge=0, le=999999, description="Целые рубли за занятие. Ноль означает бесплатно."
    )
    confirmed_overlaps: list[Confirmation] = Field(default_factory=list[Confirmation])
    weekly: WeeklyInput | None = Field(
        default=None, description="Без повтора или еженедельно до указанной даты"
    )

    def command(self) -> CreateLesson:
        return CreateLesson(
            self.student_id,
            self.starts_at,
            self.duration,
            self.price,
            tuple(Slot(s.id, s.starts_at, s.ends_at) for s in self.confirmed_overlaps),
            WeeklyRepeat(self.weekly.until, self.weekly.timezone) if self.weekly else None,
        )


def _require_lesson_change(schema: JsonSchemaValue) -> None:
    properties = schema["properties"]
    alternatives = [
        {"type": "object", "properties": {name: properties[name]}, "required": [name]}
        for name in ("starts_at", "duration", "price")
    ]

    schema["allOf"] = [{"anyOf": alternatives}]


class LessonUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra=_require_lesson_change)
    starts_at: Timestamp | SkipJsonSchema[None] = Field(default_factory=lambda: None)
    duration: Annotated[StrictInt, Field(ge=1, le=720)] | SkipJsonSchema[None] = Field(
        default_factory=lambda: None
    )
    price: Annotated[StrictInt, Field(ge=0, le=999999)] | SkipJsonSchema[None] = Field(
        default_factory=lambda: None
    )
    scope: Literal["one", "following"] = "one"
    confirmed_overlaps: list[Confirmation] = Field(default_factory=list[Confirmation])

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Передайте только изменённые значения.")

        return self

    def command(self) -> UpdateLesson:
        return UpdateLesson(
            self.starts_at,
            self.duration,
            self.price,
            self.scope,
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
    series_id: UUID | None
    series_index: int | None
    series_timezone: str | None
