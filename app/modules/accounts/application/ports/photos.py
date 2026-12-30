"""Закрытое хранилище и проверка изображений профиля."""

from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ProfilePhoto:
    media_type: str
    data: bytes = field(repr=False)


class PhotoRepository(Protocol):
    async def find(self, account_id: UUID) -> ProfilePhoto | None: ...

    async def save(self, account_id: UUID, photo: ProfilePhoto) -> None: ...

    async def delete(self, account_id: UUID) -> None: ...


class PhotoProcessor(Protocol):
    async def __call__(self, data: bytes) -> ProfilePhoto | None: ...
