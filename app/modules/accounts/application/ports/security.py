"""Контракты хеширования паролей и проверки кодов."""

from typing import Protocol
from uuid import UUID


class PasswordHasher(Protocol):
    async def hash(self, password: str) -> str: ...

    async def matches(self, stored: str, password: str) -> bool: ...


class RegistrationCodes(Protocol):
    def fingerprint(self, key: UUID, *parts: str) -> str: ...

    def for_delivery(self, delivery_id: UUID) -> str: ...

    def matches(self, delivery_id: UUID | None, code: str) -> bool: ...
