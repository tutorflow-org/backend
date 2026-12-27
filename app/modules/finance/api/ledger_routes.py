"""Суммы и строки двух разделов финансов."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.errors import response_spec
from app.api.parameters import Offset, PageLimit
from app.modules.accounts import TutorDep

from .dependencies import PaymentDep, TimezoneDep
from .schemas import FinanceReport, LedgerView


router = APIRouter(prefix="/finances", tags=["Финансы"])


@router.get(
    "/paid",
    operation_id="listPaidLessons",
    summary="Оплачено за месяц",
    responses=response_spec(401, 403, 409, 422),
)
async def list_paid_lessons(
    tutor: TutorDep,
    service: PaymentDep,
    timezone: TimezoneDep,
    month: Annotated[str | None, Query(pattern=r"^[0-9]{4}-[0-9]{2}$")] = None,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> LedgerView:
    result = await service.list_paid(tutor.id, month, timezone, offset, limit)

    return LedgerView.model_validate(result)


@router.get(
    "/outstanding",
    operation_id="listOutstandingLessons",
    summary="Ожидает оплаты за всё время",
    responses=response_spec(401, 403, 409, 422),
)
async def list_outstanding_lessons(
    tutor: TutorDep,
    service: PaymentDep,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> LedgerView:
    return LedgerView.model_validate(await service.list_outstanding(tutor.id, offset, limit))


@router.get("/report", operation_id="getFinanceReport", responses=response_spec(401, 403, 409, 422))
async def get_finance_report(
    tutor: TutorDep,
    service: PaymentDep,
    timezone: TimezoneDep,
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-[0-9]{2}$")],
) -> FinanceReport:
    return FinanceReport.model_validate(await service.report(tutor.id, month, timezone))
