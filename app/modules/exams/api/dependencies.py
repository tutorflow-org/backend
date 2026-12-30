"""Зависимость сборки экзаменационных вариантов."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import ExamService


async def service(request: Request) -> ExamService:
    return cast(ExamService, request.app.state.exams)


ExamDep = Annotated[ExamService, Depends(service)]
