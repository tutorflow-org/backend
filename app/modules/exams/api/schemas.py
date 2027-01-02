"""Структура спецификации и параметры подбора оригиналов."""

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.api.parameters import ExamPresentation


class TemplateView(BaseModel):
    revision: str
    subject: str
    year: int
    minutes: int
    maxima: list[int]
    groups: list[list[int]]
    specs_url: str
    exam: str
    written: list[int]


class ExamItem(ExamPresentation):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    code: str
    revision: str
    position: int
    content: str
    passage: str | None
    shared_count: int = Field(default_factory=int, ge=0)
    source: str
    checked_on: date


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    questions: list[UUID] = Field(min_length=1, max_length=27)
    full: bool = True


class Reference(BaseModel):
    id: UUID
