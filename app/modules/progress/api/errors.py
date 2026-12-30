"""Безопасные отказы при работе с отчётами."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import ErrorDetails, rejected_response

from ..application import ProgressError


FAILURES: dict[str, ErrorDetails] = {
    "not_found": (404, "Запись недоступна.", None),
    "period": (422, "Проверьте часовой пояс и период до 366 дней.", None),
    "conflict": (409, "Используйте новый идентификатор действия.", None),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ProgressError)
    async def rejected(request: Request, error: ProgressError) -> JSONResponse:
        return rejected_response(request, str(error), FAILURES[str(error)])
