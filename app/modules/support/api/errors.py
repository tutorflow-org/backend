"""Безопасные отказы при работе с обращениями."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import ErrorDetails, rejected_response

from ..application import SupportError


FAILURES: dict[str, ErrorDetails] = {
    "not_found": (404, "Запись недоступна.", None),
    "denied": (403, "Недостаточно прав.", None),
    "closed": (409, "Обращение уже закрыто.", None),
    "conflict": (409, "Используйте новый идентификатор действия.", None),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(SupportError)
    async def rejected(request: Request, error: SupportError) -> JSONResponse:
        return rejected_response(request, str(error), FAILURES[str(error)])
