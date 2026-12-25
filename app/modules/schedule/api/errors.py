"""Перевод отказов модуля в ответы API."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import Failure, problem_response

from ..application import OperationRejectedError, OverlapError


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(OverlapError)
    async def warn(request: Request, error: OverlapError) -> JSONResponse:
        conflicts = [
            {
                "id": str(slot.id),
                "starts_at": slot.starts_at.isoformat(),
                "ends_at": slot.ends_at.isoformat(),
            }
            for slot in error.slots
        ]

        return problem_response(
            request,
            Failure(
                409,
                "lesson_overlap",
                "В это время уже есть занятия. Проверьте пересечения.",
                conflicts=conflicts,
            ),
        )


    @app.exception_handler(OperationRejectedError)
    async def rejected(request: Request, error: OperationRejectedError) -> JSONResponse:
        status, detail, field = FAILURES[error.reason]

        return problem_response(
            request, Failure(status, error.reason, detail, {field: detail} if field else None)
        )


FAILURES: dict[str, tuple[int, str, str | None]] = {
    "not_found": (404, "Запись не найдена.", None),
    "invalid_duration": (422, "Укажите от 1 до 720 целых минут.", "duration"),
    "invalid_start": (422, "Укажите время с точностью до минуты и часовым поясом.", "starts_at"),
    "invalid_status": (409, "Нельзя отметить это занятие проведённым.", None),
    "invalid_range": (422, "Проверьте начало и конец периода.", "end"),
    "invalid_price": (422, "Укажите от 0 до 999 999 целых рублей.", "price"),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор.", None),
}
