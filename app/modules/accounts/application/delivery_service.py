"""Доставка кода с ограниченным сроком владения и повторным подбором."""

import asyncio
import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from .exceptions import OperationRejectedError
from .ports import (
    DeliveryFailedError,
    DeliveryUncertainError,
    Mailbox,
    RegistrationCodes,
    RegistrationMail,
    RegistrationRecord,
    TransactionFactory,
)


LEASE = timedelta(seconds=60)
MAX_ATTEMPTS = 3
BATCH_SIZE = 4
logger = logging.getLogger(__name__)


def stage_delivery(
    current: RegistrationRecord,
    target: UUID,
    password_hash: str | None,
    now: datetime,
    *,
    role: str | None = None,
) -> RegistrationRecord:
    return replace(
        current,
        pending_id=uuid4(),
        target_id=target,
        target_hash=password_hash,
        target_role=role or current.role,
        queued_at=now,
        retry_at=now + LEASE,
        attempt=1,
    )


def _settle(current: RegistrationRecord, sent_at: datetime | None) -> RegistrationRecord:
    changed = replace(
        current,
        pending_id=None,
        target_id=None,
        target_hash=None,
        target_role=None,
        queued_at=None,
        retry_at=None,
        attempt=0,
    )

    if sent_at is None:
        return changed

    return replace(
        changed,
        id=current.target_id or current.id,
        password_hash=current.target_hash,
        role=current.target_role or current.role,
        code_id=current.pending_id if current.target_hash else None,
        sent_at=sent_at,
        failures=0,
    )


@dataclass(frozen=True, slots=True)
class DeliveryService:
    transaction: TransactionFactory
    codes: RegistrationCodes
    mailbox: Mailbox
    now: Callable[[], datetime]
    resume_security: Callable[[], Coroutine[object, object, None]]

    async def deliver(self, request: RegistrationRecord) -> None:
        if request.pending_id is None or request.target_id is None:
            raise ValueError("Отсутствует ожидающая отправка")

        code = self.codes.for_delivery(request.pending_id) if request.target_hash else None
        message = RegistrationMail(request.pending_id, request.target_id, request.email, code)

        try:
            await self.mailbox.accept(message)
        except DeliveryUncertainError as error:
            logger.warning("mail_outcome_unknown")

            raise OperationRejectedError(
                "mail_unavailable", retry_after=int(LEASE.total_seconds())
            ) from error
        except DeliveryFailedError as error:
            await self._finish(request, accepted=False)

            raise OperationRejectedError("mail_unavailable") from error

        await self._finish(request, accepted=True)

    async def _finish(self, request: RegistrationRecord, *, accepted: bool) -> None:
        async with self.transaction() as tx:
            current = await tx.registrations.find_for_update(request.id)

            if (
                current is None
                or current.pending_id != request.pending_id
                or current.attempt != request.attempt
                or current.pending_id is None
            ):
                raise OperationRejectedError("registration_ended")

            sent_at = self.now() if accepted else None

            await tx.registrations.save(_settle(current, sent_at), previous_id=current.id)
            await tx.registrations.finish_command(
                current.pending_id, "sent" if accepted else "mail_unavailable", sent_at
            )
            await tx.commit()

    async def _recover(self, request: RegistrationRecord) -> None:
        try:
            if request.attempt > MAX_ATTEMPTS:
                await self._finish(request, accepted=False)
                logger.warning("mail_attempts_exhausted")

                return

            await self.deliver(request)
        except OperationRejectedError as error:
            logger.warning("mail_recovery_rejected reason=%s", error.reason)
        except Exception as error:
            logger.error("mail_recovery_failed error=%s", type(error).__name__)

    async def resume_pending(self) -> None:
        now = self.now()

        async with self.transaction() as tx:
            pending = await tx.registrations.claim_due(now, BATCH_SIZE)
            claimed = [
                replace(row, retry_at=now + LEASE, attempt=row.attempt + 1) for row in pending
            ]

            for request in claimed:
                await tx.registrations.save(request)

            await tx.commit()

        async with asyncio.TaskGroup() as group:
            group.create_task(self.resume_security())

            for request in claimed:
                group.create_task(self._recover(request))
