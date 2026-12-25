"""Сообщения об отказах ручного учёта."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import Failure, problem_response

from ..application import OperationRejectedError


FAILURES: dict[str, tuple[int, str, str | None]] = {
    "not_found": (404, "Запись не найдена.", None),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор.", None),
    "free_lesson": (409, "Бесплатное занятие не требует оплаты.", None),
    "payment_changed": (409, "Данные оплаты изменились. Откройте занятие заново.", None),
    "invalid_timezone": (422, "Укажите часовой пояс.", "timezone"),
    "future_payment": (422, "Укажите сегодня или более ранний день.", "paid_on"),
    "invalid_month": (422, "Укажите месяц и год.", "month"),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(OperationRejectedError)
    async def rejected(request: Request, error: OperationRejectedError) -> JSONResponse:
        status, detail, field = FAILURES[error.reason]

        return problem_response(
            request, Failure(status, error.reason, detail, {field: detail} if field else None)
        )
