"""Сохранение ручной оплаты, исправление даты и снятие отметки."""

import asyncio
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime
from uuid import UUID, uuid7

from ..domain import (
    MINIMUM_PAID_PRICE,
    OUTSTANDING_STATUS,
    InvalidPaymentError,
    Payment,
    local_day,
    payment_month,
)
from .ports import Ledger, PaymentRecord, TransactionFactory, UnpaidLessons


class OperationRejectedError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)

        self.reason = reason


@dataclass(frozen=True, slots=True)
class MarkPaid:
    timezone: str | None


@dataclass(frozen=True, slots=True)
class ClearPayment:
    version: UUID
    price: int


@dataclass(frozen=True, slots=True)
class ChangePaymentDate:
    version: UUID
    price: int
    paid_on: date
    timezone: str | None


type PaymentCommand = MarkPaid | ClearPayment | ChangePaymentDate


@dataclass(frozen=True, slots=True)
class PaymentService:
    transaction: TransactionFactory
    now: Callable[[], datetime]

    async def _today(self, timezone: str | None) -> date:
        return await asyncio.to_thread(local_day, self.now(), timezone)

    async def update_payment(
        self, tutor_id: UUID, lesson_id: UUID, key: UUID, command: PaymentCommand
    ) -> PaymentRecord:
        match command:
            case MarkPaid():
                action = "markLessonPaid"
            case ClearPayment():
                action = "clearLessonPayment"
            case ChangePaymentDate():
                action = "changePaymentDate"

        async with self.transaction(tutor_id) as tx:
            payload = {"lesson_id": lesson_id, **asdict(command)}

            payload.pop("timezone", None)

            previous = await tx.replay(key, action, payload)
            current = await tx.repository.find(lesson_id)

            if current is None:
                raise OperationRejectedError("not_found")

            if previous is not None:
                return current

            payment = Payment(current.price, current.paid_on, current.version)

            try:
                match command:
                    case MarkPaid():
                        day = payment.mark(await self._today(command.timezone))
                    case ClearPayment():
                        payment.check_current(command.version, command.price)

                        day = None
                    case ChangePaymentDate():
                        day = payment.change_date(
                            command.version,
                            command.price,
                            command.paid_on,
                            await self._today(command.timezone),
                        )
            except InvalidPaymentError as error:
                raise OperationRejectedError(str(error)) from error

            result = PaymentRecord(lesson_id, current.price, day, uuid7() if day else None)

            await tx.repository.save(result)
            await tx.commit(lesson_id)

            return result

    async def list_paid(
        self, tutor_id: UUID, month: str | None, timezone: str | None, offset: int, limit: int
    ) -> Ledger:
        try:
            period = payment_month(month, await self._today(timezone))
        except InvalidPaymentError as error:
            raise OperationRejectedError(str(error)) from error

        async with self.transaction(tutor_id) as tx:
            return await tx.repository.list_entries(period, offset, limit)

    async def list_outstanding(self, tutor_id: UUID, offset: int, limit: int) -> Ledger:
        async with self.transaction(tutor_id) as tx:
            return await tx.repository.list_entries(
                UnpaidLessons(OUTSTANDING_STATUS, MINIMUM_PAID_PRICE), offset, limit
            )
