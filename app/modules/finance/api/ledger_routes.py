"""Суммы и строки двух разделов финансов."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.errors import response_spec
from app.modules.accounts import TutorDep

from .dependencies import BrowserTimezone, PaymentDep
from .schemas import LedgerView


router = APIRouter(prefix="/finances", tags=["Финансы"])


@router.get(
    "/paid",
    operation_id="listPaidLessons",
    summary="Оплачено за месяц",
    responses=response_spec(401, 403, 422),
)
async def list_paid_lessons(
    tutor: TutorDep,
    service: PaymentDep,
    month: Annotated[str | None, Query(pattern=r"^[0-9]{4}-[0-9]{2}$")] = None,
    timezone: BrowserTimezone = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> LedgerView:
    result = await service.list_paid(tutor.id, month, tutor.timezone or timezone, offset, limit)

    return LedgerView.model_validate(result)


@router.get(
    "/outstanding",
    operation_id="listOutstandingLessons",
    summary="Ожидает оплаты за всё время",
    responses=response_spec(401, 403, 422),
)
async def list_outstanding_lessons(
    tutor: TutorDep,
    service: PaymentDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> LedgerView:
    return LedgerView.model_validate(await service.list_outstanding(tutor.id, offset, limit))
