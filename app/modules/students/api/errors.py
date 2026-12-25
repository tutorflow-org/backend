"""Перевод отказов модуля в ответы API."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import Failure, problem_response

from ..application import OperationRejectedError


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(OperationRejectedError)
    async def rejected(request: Request, error: OperationRejectedError) -> JSONResponse:
        status, detail, field = FAILURES[error.reason]

        return problem_response(
            request, Failure(status, error.reason, detail, {field: detail} if field else None)
        )


FAILURES: dict[str, tuple[int, str, str | None]] = {
    "not_found": (404, "Запись не найдена.", None),
    "invalid_name": (422, "Укажите имя ученика.", "name"),
    "invalid_duration": (422, "Укажите от 1 до 720 целых минут.", "duration"),
    "invalid_price": (422, "Укажите от 0 до 999 999 целых рублей.", "price"),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор.", None),
}
