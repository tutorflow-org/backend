"""Форматы добавления, списка и личной карточки ученика."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from pydantic.json_schema import SkipJsonSchema

from ..application import CreateStudent, StudentChanges


class StudentFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    duration: StrictInt | None = Field(default=None, ge=1, le=720, description="Минуты")
    price: StrictInt | None = Field(
        default=None,
        ge=0,
        le=999999,
        description="Целые рубли за занятие. Ноль означает бесплатно.",
    )
    contacts: str | None = Field(default=None, max_length=2000, repr=False)
    guardian: str | None = Field(default=None, max_length=2000, repr=False)
    notes: str | None = Field(default=None, max_length=10000, repr=False)


class StudentInput(StudentFields):
    name: str = Field(max_length=200)

    def command(self) -> CreateStudent:
        return CreateStudent(
            self.name, self.duration, self.price, self.contacts, self.notes, self.guardian
        )


class StudentItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    duration: int | None
    price: int | None


class StudentView(StudentItem):
    contacts: str | None = Field(repr=False)
    guardian: str | None = Field(default=None, repr=False)
    notes: str | None = Field(repr=False)
    archived_at: datetime | None


class StudentUpdate(StudentFields):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"minProperties": 1})
    name: Annotated[str, Field(max_length=200)] | SkipJsonSchema[None] = Field(
        default_factory=lambda: None
    )

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        if not self.model_fields_set or ("name" in self.model_fields_set and self.name is None):
            raise ValueError("Укажите изменённые поля. Имя нельзя удалить.")

        return self

    def command(self) -> StudentChanges:
        return StudentChanges(**self.model_dump(exclude_unset=True))


class StudentInterval(BaseModel):
    starts_at: datetime
    ends_at: datetime


class StudentChangePreview(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    token: str
    upcoming: list[StudentInterval]
    weekdays: list[int]
    payments: list[int]
    conflicts: list[StudentInterval]
    can_delete: bool


class StudentChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["archive", "restore", "delete"]
    token: str = Field(pattern=r"^[a-f0-9]{64}$")
    with_schedule: bool = False


class StudentReference(BaseModel):
    id: UUID
