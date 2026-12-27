"""Входные данные банка, попыток, проверки и личных материалов."""

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator


type Index = Annotated[StrictInt, Field(ge=1, le=9007199254740991)]
type Answer = Annotated[str, Field(max_length=40000)]
type Reveal = Literal["never", "instant", "end"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkTemplate(Input):
    id: UUID
    title: str = Field(max_length=100)
    items: list[Index] = Field(max_length=200)
    format: Literal["paper", "test", "practice"]
    reveal: Reveal
    ready: bool
    exam: Literal["ЕГЭ", "ОГЭ"]
    subject: str = Field(max_length=90)
    position: int | None = Field(default=None, ge=1, le=100)


class AnswerProgress(Input):
    saved: dict[str, list[Answer]] = Field(max_length=200)
    marks: list[int] = Field(max_length=200)
    cursor: int = Field(ge=0, lt=200)
    started: bool
    done: bool


class Grade(Input):
    points: Annotated[StrictInt, Field(ge=0, le=1)]
    comment: str = Field(max_length=5000)


class Note(Input):
    title: str = Field(min_length=1, max_length=150)
    subject: str = Field(min_length=1, max_length=80)
    content: str = Field(min_length=1, max_length=50000)


class DeliveryChange(Input):
    id: Index
    revision: int = Field(ge=0)
    card: UUID | None = None
    recipient: UUID | None = None
    source: UUID | None = None
    reveal: Reveal | None = None
    material: Note | None = None
    due: date | Literal[""] | None = None
    progress: AnswerProgress | None = None
    grade: Grade | None = None
    question: int | None = None
    checked: Literal[True] | None = None


class LearningSettings(Input):
    portrait: Annotated[StrictInt, Field(ge=0, le=3)] | None
    dark: bool = False
    layout: dict[str, Any] = Field(default_factory=dict)
    templates: list[WorkTemplate] = Field(default_factory=list[WorkTemplate], max_length=500)
    writing: dict[str, dict[str, list[Answer]]] = Field(default_factory=dict)
    practice: dict[str, AnswerProgress] = Field(default_factory=dict, max_length=5)
    opened: list[Index] = Field(default_factory=list[Index])
    favorites: list[Index] = Field(default_factory=list[Index])
    seen: list[str] = Field(default_factory=list[str], max_length=10)


class LearningChange(Input):
    revision: int = Field(ge=0)
    settings: LearningSettings | None = None
    changes: list[DeliveryChange] = Field(default_factory=list[DeliveryChange], max_length=150)

    @model_validator(mode="after")
    def check_changes(self):
        if not (self.settings or self.changes) or len(self.model_dump_json()) > 1500000:
            raise ValueError("Проверьте объём изменений.")

        return self


class LearningMember(BaseModel):
    card: UUID
    owner: UUID
    recipient: UUID | None
    name: str
    portrait: int | None
    archived: bool
    expires: str | None


class LearningView(BaseModel):
    revision: int
    settings: LearningSettings
    attempts: dict[str, dict[str, Any]]
    members: list[LearningMember]
    deliveries: list[dict[str, Any]]


class PracticeBank(BaseModel):
    questions: list[dict[str, Any]]
    variants: list[dict[str, Any]]
