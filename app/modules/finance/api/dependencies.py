"""Сервис оплаты и переданный браузером пояс."""

from typing import Annotated, cast

from fastapi import Depends, Header, Request

from app.modules.accounts import TutorDep

from ..application import PaymentService


async def payment_service(request: Request) -> PaymentService:
    return cast(PaymentService, request.app.state.finance)


PaymentDep = Annotated[PaymentService, Depends(payment_service)]


async def payment_timezone(
    tutor: TutorDep,
    browser: Annotated[str | None, Header(alias="X-Timezone", max_length=128)] = None,
) -> str | None:
    return tutor.timezone or browser


TimezoneDep = Annotated[str | None, Depends(payment_timezone)]
