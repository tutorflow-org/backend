"""Формы отправки и представления материалов без содержимого файла."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_validator

from ..application import Removal, SendMaterials


type Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MaterialLink(Input):
    url: HttpUrl
    title: Title | None = None

    @field_validator("url")
    @classmethod
    def public_url(cls, url: HttpUrl) -> HttpUrl:
        if url.username or url.password:
            raise ValueError("Используйте ссылку без данных для входа.")

        return url


class LibraryChange(Input):
    library: bool
    title: Title | None = None


class MaterialDelivery(Input):
    items: list[UUID] = Field(min_length=1, max_length=5)
    student_id: UUID
    lesson_id: UUID | None = None
    connection_id: UUID | None

    def command(self) -> SendMaterials:
        return SendMaterials(tuple(self.items), self.student_id, self.lesson_id, self.connection_id)


class MaterialRemoval(Input):
    scope: Literal["one", "student", "everywhere"]
    uses: list[UUID]
    student_id: UUID | None = None

    def command(self) -> Removal:
        return Removal(self.scope, tuple(self.uses), self.student_id)


class MaterialReference(BaseModel):
    id: UUID


class UsageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    batch_id: UUID
    student_id: UUID | None
    student_name: str | None
    lesson_id: UUID | None
    starts_at: datetime | None
    sent_at: datetime | None
    closed: bool
    title: str
    homework_id: UUID | None


class MaterialView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    kind: str
    size: int
    library: bool
    deleted: bool
    tutor_name: str | None
    uses: list[UsageView]
