"""Доставка кодов доступа и уведомлений с повтором после прерывания процесса."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import uuid4

from .delivery_service import BATCH_SIZE, LEASE, MAX_ATTEMPTS
from .exceptions import OperationRejectedError
from .ports import (
    DeliveryFailedError,
    DeliveryUncertainError,
    Mailbox,
    RegistrationCodes,
    RegistrationMail,
    SecurityMailRecord,
    TransactionFactory,
)


logger = logging.getLogger(__name__)


def queue_mail(request: SecurityMailRecord, now: datetime) -> SecurityMailRecord:
    return replace(request, pending_id=uuid4(), retry_at=now + LEASE, attempt=1)


@dataclass(frozen=True, slots=True)
class SecurityDelivery:
    transaction: TransactionFactory
    codes: RegistrationCodes
    mailbox: Mailbox
    now: Callable[[], datetime]

    async def deliver(self, request: SecurityMailRecord) -> None:
        if request.pending_id is None:
            raise ValueError("Отсутствует ожидающая отправка")

        challenge = request.kind in {"reset", "email"}
        code = self.codes.for_delivery(request.pending_id) if challenge else None
        letter = RegistrationMail(request.pending_id, request.id, request.email, code, request.kind)
        accepted = False

        if request.attempt <= MAX_ATTEMPTS:
            try:
                if request.account_id:
                    await self.mailbox.accept(letter)

                accepted = True
            except DeliveryUncertainError as error:
                raise OperationRejectedError(
                    "mail_unavailable", retry_after=int(LEASE.total_seconds())
                ) from error
            except DeliveryFailedError as error:
                if not challenge:
                    raise OperationRejectedError("mail_unavailable") from error

        async with self.transaction() as tx:
            current = await tx.security.find_delivery(request.id)

            if (
                not current
                or current.pending_id != request.pending_id
                or current.attempt != request.attempt
            ):
                return

            if not challenge:
                await tx.security.delete(request.id)
            else:
                result = replace(current, pending_id=None, retry_at=None, attempt=0)

                if accepted:
                    result = replace(
                        result, code_id=request.pending_id, sent_at=self.now(), failures=0
                    )

                await tx.security.save(result)

            await tx.commit()

        if not accepted:
            raise OperationRejectedError("mail_unavailable")

    async def send_pending(self, request: SecurityMailRecord) -> None:
        try:
            await self.deliver(request)
        except Exception as error:
            logger.warning("security_mail_failed error=%s", type(error).__name__)

    async def resume_pending(self) -> None:
        now = self.now()

        async with self.transaction() as tx:
            rows = await tx.security.claim_due(now, BATCH_SIZE)
            claimed = [replace(row, retry_at=now + LEASE, attempt=row.attempt + 1) for row in rows]

            for entry in claimed:
                await tx.security.save(entry)

            await tx.commit()

        async with asyncio.TaskGroup() as group:
            for entry in claimed:
                group.create_task(self.send_pending(entry))
