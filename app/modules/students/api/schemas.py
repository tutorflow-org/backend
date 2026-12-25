"""Форматы добавления, списка и личной карточки ученика."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from ..application import CreateStudent


class StudentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    duration: StrictInt | None = Field(default=None, ge=1, le=720, description="Минуты")
    price: StrictInt | None = Field(
        default=None,
        ge=0,
        le=999999,
        description="Целые рубли за занятие. Ноль означает бесплатно.",
    )
    contacts: str | None = Field(default=None, max_length=2000, repr=False)
    notes: str | None = Field(default=None, max_length=10000, repr=False)

    def command(self) -> CreateStudent:
        return CreateStudent(self.name, self.duration, self.price, self.contacts, self.notes)


class StudentItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    duration: int | None
    price: int | None


class StudentView(StudentItem):
    contacts: str | None = Field(repr=False)
    notes: str | None = Field(repr=False)
