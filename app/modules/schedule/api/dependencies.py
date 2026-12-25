"""Получение сервиса из контекста приложения."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import LessonService


async def lesson_service(request: Request) -> LessonService:
    return cast(LessonService, request.app.state.schedule)


LessonDep = Annotated[LessonService, Depends(lesson_service)]
