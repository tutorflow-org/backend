"""Получение сервиса домашних заданий из приложения."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import HomeworkService


async def service(request: Request) -> HomeworkService:
    return cast(HomeworkService, request.app.state.homework)


HomeworkDep = Annotated[HomeworkService, Depends(service)]
