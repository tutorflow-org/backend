"""Ручная отметка получения денег, правка даты и снятие отметки."""

from uuid import UUID

from fastapi import APIRouter

from app.api.commands import CommandKey
from app.api.errors import response_spec
from app.modules.accounts import TutorDep

from ..application import MarkPaid
from .dependencies import BrowserTimezone, PaymentDep
from .schemas import PaymentConfirmation, PaymentDate, PaymentView


router = APIRouter(prefix="/lessons/{lesson_id}", tags=["Оплата"])


@router.post(
    "/mark-paid",
    operation_id="markLessonPaid",
    summary="Отметить оплату",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def mark_lesson_paid(
    lesson_id: UUID,
    key: CommandKey,
    tutor: TutorDep,
    service: PaymentDep,
    timezone: BrowserTimezone = None,
) -> PaymentView:
    command = MarkPaid(tutor.timezone or timezone)

    return PaymentView.model_validate(
        await service.update_payment(tutor.id, lesson_id, key, command)
    )


@router.patch(
    "/payment",
    operation_id="changePaymentDate",
    summary="Изменить дату оплаты",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def change_payment_date(
    lesson_id: UUID,
    body: PaymentDate,
    key: CommandKey,
    tutor: TutorDep,
    service: PaymentDep,
    timezone: BrowserTimezone = None,
) -> PaymentView:
    command = body.command(tutor.timezone or timezone)

    return PaymentView.model_validate(
        await service.update_payment(tutor.id, lesson_id, key, command)
    )


@router.post(
    "/clear-payment",
    operation_id="clearLessonPayment",
    summary="Снять отметку оплаты",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def clear_lesson_payment(
    lesson_id: UUID,
    body: PaymentConfirmation,
    key: CommandKey,
    tutor: TutorDep,
    service: PaymentDep,
) -> PaymentView:
    return PaymentView.model_validate(
        await service.update_payment(tutor.id, lesson_id, key, body.removal())
    )
