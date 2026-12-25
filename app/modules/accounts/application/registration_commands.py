"""Область действия и повторное чтение результата команды регистрации."""

import hmac
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import ceil
from uuid import UUID

from ..domain import CODE_LIFETIME, RESEND_DELAY
from .exceptions import OperationRejectedError
from .ports import CommandReceipt, RegistrationCodes, UnitOfWork


@dataclass(frozen=True, slots=True)
class RegistrationReceipt:
    registration_id: UUID
    expires_in: int = int(CODE_LIFETIME.total_seconds())
    retry_after: int = int(RESEND_DELAY.total_seconds())


@dataclass(frozen=True, slots=True)
class RegistrationCommand:
    key: UUID
    fingerprint: str = field(repr=False)

    @classmethod
    def create(cls, codes: RegistrationCodes, key: UUID, *parts: str) -> RegistrationCommand:
        return cls(key, codes.fingerprint(key, *parts))

    async def replay(self, tx: UnitOfWork, now: datetime) -> RegistrationReceipt | None:
        previous = await tx.registrations.find_command(self.key)

        if previous is None:
            return None

        if not hmac.compare_digest(previous.fingerprint, self.fingerprint):
            raise OperationRejectedError("command_conflict")

        if previous.expires_at <= now:
            raise OperationRejectedError("registration_ended")

        if previous.outcome == "pending":
            raise OperationRejectedError("retry_later", retry_after=5)

        if previous.outcome != "sent" or previous.sent_at is None:
            raise OperationRejectedError(previous.outcome)

        current = await tx.registrations.find_for_update(previous.registration_id)

        if not current or current.sent_at != previous.sent_at:
            raise OperationRejectedError("registration_ended")

        elapsed = now - previous.sent_at

        return RegistrationReceipt(
            previous.registration_id,
            max(0, ceil((CODE_LIFETIME - elapsed).total_seconds())),
            max(0, ceil((RESEND_DELAY - elapsed).total_seconds())),
        )

    def remember(
        self,
        tx: UnitOfWork,
        registration_id: UUID,
        now: datetime,
        outcome: str,
        delivery_id: UUID | None = None,
    ) -> None:
        tx.registrations.record_command(
            CommandReceipt(
                self.key,
                self.fingerprint,
                registration_id,
                outcome,
                now + timedelta(days=1),
                delivery_id,
            )
        )
