"""Получение сервиса из контекста приложения."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import StudentService


async def student_service(request: Request) -> StudentService:
    return cast(StudentService, request.app.state.students)


StudentDep = Annotated[StudentService, Depends(student_service)]
