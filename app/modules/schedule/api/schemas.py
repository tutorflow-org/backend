"""Передача моментов времени, подтверждений пересечений и результатов занятия."""

import re
from datetime import UTC, date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt, model_validator
from pydantic.json_schema import JsonSchemaValue, SkipJsonSchema

from ..application import CreateLesson, RestoreLesson, Slot, UpdateLesson, WeeklyRepeat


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
    series_id: UUID | None = None
    checked_until: date | None = None
    student_name: str | None = None


class WeeklyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: list[Annotated[StrictInt, Field(ge=1, le=7)]] | None = Field(
        default=None, min_length=1, max_length=7
    )
    until: date | None = Field(
        default=None, description="Последняя допустимая местная дата включительно"
    )
    timezone: str = Field(min_length=1, max_length=128, description="Часовой пояс IANA")

    def command(self) -> WeeklyRepeat:
        return WeeklyRepeat(self.until, self.timezone, tuple(self.days or ()))


class LessonInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: UUID
    topic: str = Field(default_factory=str, max_length=150, pattern=r"^[^\x00]*$")
    starts_at: Timestamp
    duration: StrictInt = Field(ge=1, le=720, description="Минуты")
    price: StrictInt = Field(
        ge=0, le=999999, description="Целые рубли за занятие. Ноль означает бесплатно."
    )
    confirmed_overlaps: list[Confirmation] = Field(default_factory=list[Confirmation])
    weekly: WeeklyInput | None = Field(
        default=None, description="Еженедельное расписание с необязательной датой окончания"
    )

    def command(self) -> CreateLesson:
        return CreateLesson(
            self.student_id,
            self.starts_at,
            self.duration,
            self.price,
            tuple(Slot(s.id, s.starts_at, s.ends_at) for s in self.confirmed_overlaps),
            self.weekly.command() if self.weekly else None,
            self.topic.strip() if self.topic is not None else None,
        )


def _require_lesson_change(schema: JsonSchemaValue) -> None:
    properties = schema["properties"]
    alternatives = [
        {"type": "object", "properties": {name: properties[name]}, "required": [name]}
        for name in ("starts_at", "duration", "price", "weekly", "topic")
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
    weekly: WeeklyInput | SkipJsonSchema[None] = Field(default_factory=lambda: None)
    topic: Annotated[str, Field(max_length=150, pattern=r"^[^\x00]*$")] | SkipJsonSchema[None] = (
        Field(default_factory=lambda: None)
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
            self.weekly.command() if self.weekly else None,
            self.topic.strip() if self.topic is not None else None,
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
    series_date: date | None
    series_days: tuple[int, ...] | None
    series_until: date | None
    series_start_time: str | None
    series_duration: int | None
    series_price: int | None
    topic: str | None = None
    series_topic: str | None = None
    is_exception: bool
    student_archived: bool
    version: str


class RestoreInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["completed", "cancelled"]
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmed_overlaps: list[Confirmation] = Field(default_factory=list[Confirmation])

    def command(self) -> RestoreLesson:
        return RestoreLesson(
            self.status,
            self.version,
            tuple(Slot(s.id, s.starts_at, s.ends_at) for s in self.confirmed_overlaps),
        )


class RemovalItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    series_date: date | None
    starts_at: datetime
    price: int
    paid_on: date | None
    is_exception: bool


class LessonRemovalPreview(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    token: str
    count: int
    open_ended: bool
    paid_count: int
    paid_amount: int
    expected_amount: int
    completed_count: int
    cancelled_count: int
    starts_at: datetime
    ends_at: datetime | None
    items: list[RemovalItem]
    student_name: str
    series_date: date | None
    days: tuple[int, ...] | None


class RemovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["delete", "finish"]
    scope: Literal["one", "following"] = "one"
    token: str = Field(pattern=r"^[a-f0-9]{64}$")


class RemovalResponse(BaseModel):
    id: UUID
