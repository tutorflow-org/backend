"""Сводка оригинала и зависимости сборки тренировочного варианта."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Item:
    id: UUID
    code: str
    revision: str
    position: int
    content: str
    passage: str | None
    source: str
    checked_on: date


type Load = Callable[[int | None, list[UUID] | None, int, int], Awaitable[list[Item]]]
type Save = Callable[[UUID, UUID, str, list[UUID], str, int | None], Awaitable[UUID]]
