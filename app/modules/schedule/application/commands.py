"""Параметры создания и частичного изменения занятий."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from .ports import Slot


@dataclass(frozen=True, slots=True)
class WeeklyRepeat:
    until: date
    timezone: str


@dataclass(frozen=True, slots=True)
class CreateLesson:
    student_id: UUID
    starts_at: datetime
    duration: int
    price: int
    confirmed_overlaps: tuple[Slot, ...] = ()
    weekly: WeeklyRepeat | None = None


@dataclass(frozen=True, slots=True)
class UpdateLesson:
    starts_at: datetime | None
    duration: int | None
    price: int | None
    scope: Literal["one", "following"]
    confirmed_overlaps: tuple[Slot, ...] = ()
