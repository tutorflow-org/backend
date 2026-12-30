"""Ответ о несовместимом наборе заданий."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import rejected_response

from ..application import ExamError


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ExamError)
    async def rejected(request: Request, error: ExamError) -> JSONResponse:
        details = ", ".join(map(str, error.positions)) or "повтор или недоступный материал"

        return rejected_response(
            request, "invalid_exam", (409, f"Проверьте состав варианта ({details}).", None)
        )
