"""Сервисы тестов текущего приложения."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import AssessmentService


async def service(request: Request) -> AssessmentService:
    return cast(AssessmentService, request.app.state.assessments)


AssessmentDep = Annotated[AssessmentService, Depends(service)]
