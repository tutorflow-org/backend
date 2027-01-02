"""Общие параметры повторной отправки и постраничных выборок."""

from typing import Annotated, Literal

from fastapi import Header, Query
from pydantic import UUID4, BaseModel, Field


CommandKey = Annotated[
    UUID4,
    Header(
        alias="Idempotency-Key",
        description="Новый UUIDv4 для каждого сохранения. Повторите тот же ключ при потере ответа.",
    ),
]

Offset = Annotated[int, Query(ge=0)]
PageLimit = Annotated[int, Query(ge=1, le=100)]


class ExamMedia(BaseModel):
    kind: Literal["image", "formula", "audio", "table"]
    value: str


class ExamPresentation(BaseModel):
    print_allowed: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    template: str | None = Field(default=None, exclude_if=lambda value: value is None)
    mode: Literal["free", "number", "word", "seq", "digits", "pairs", "single", "multi"] | None = (
        Field(default=None, exclude_if=lambda value: value is None)
    )
    themes: list[str] = Field(default_factory=list, exclude_if=lambda items: not items)
    pairs: list[str] = Field(default_factory=list, exclude_if=lambda items: not items)
    choices: list[str] = Field(
        default_factory=list, alias="list", exclude_if=lambda items: not items
    )
    media: list[ExamMedia] = Field(
        default_factory=list[ExamMedia], exclude_if=lambda items: not items
    )
