"""Сервис оплаты и переданный браузером пояс."""

from typing import Annotated, cast

from fastapi import Depends, Header, Request

from ..application import PaymentService


async def payment_service(request: Request) -> PaymentService:
    return cast(PaymentService, request.app.state.finance)


PaymentDep = Annotated[PaymentService, Depends(payment_service)]
BrowserTimezone = Annotated[str | None, Header(alias="X-Timezone", max_length=128)]
