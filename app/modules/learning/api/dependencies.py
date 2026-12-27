"""Получение сервиса обучения для запроса."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import LearningService


async def learning_service(request: Request) -> LearningService:
    return cast(LearningService, request.app.state.learning)


LearningDep = Annotated[LearningService, Depends(learning_service)]
