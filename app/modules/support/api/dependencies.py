"""Подключение сервиса обращений текущей установки."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import SupportService


async def service(request: Request) -> SupportService:
    return cast(SupportService, request.app.state.support)


SupportDep = Annotated[SupportService, Depends(service)]
