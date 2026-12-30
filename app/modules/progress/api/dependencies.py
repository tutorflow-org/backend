"""Подключение сервиса отчётов текущей установки."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import ProgressService


async def service(request: Request) -> ProgressService:
    return cast(ProgressService, request.app.state.progress)


ProgressDep = Annotated[ProgressService, Depends(service)]
