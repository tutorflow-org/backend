"""Контракт приёма одного письма с устойчивым идентификатором доставки."""

from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class RegistrationMail:
    id: UUID
    registration_id: UUID
    recipient: str = field(repr=False)
    code: str | None = field(repr=False)
    kind: str = "registration"


class Mailbox(Protocol):
    async def accept(self, message: RegistrationMail) -> None: ...


class DeliveryUncertainError(Exception):
    pass


class DeliveryFailedError(Exception):
    pass
