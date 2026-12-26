"""Получение сервиса из контекста приложения."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import ConnectionService, StudentService


async def student_service(request: Request) -> StudentService:
    return cast(StudentService, request.app.state.students)


StudentDep = Annotated[StudentService, Depends(student_service)]


async def connection_service(request: Request) -> ConnectionService:
    return cast(ConnectionService, request.app.state.connections)


ConnectionDep = Annotated[ConnectionService, Depends(connection_service)]
