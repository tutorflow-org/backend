"""Отказ при недоступном событии."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import rejected_response

from ..application import NoticeUnavailableError


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(NoticeUnavailableError)
    async def unavailable(request: Request, error: NoticeUnavailableError) -> JSONResponse:
        return rejected_response(request, "not_found", (404, "Уведомление недоступно.", None))
