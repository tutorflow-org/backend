"""Перевод отказов модуля в ответы API."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import ErrorDetails, Failure, problem_response, rejected_response

from ..application import OperationRejectedError, OverlapError


FAILURES: dict[str, ErrorDetails] = {
    "not_found": (404, "Запись не найдена.", None),
    "invalid_duration": (422, "Укажите от 1 до 720 целых минут.", "duration"),
    "invalid_start": (422, "Укажите время с точностью до минуты и часовым поясом.", "starts_at"),
    "invalid_status": (409, "Сейчас это действие для занятия недоступно.", None),
    "nonexistent_time": (
        422,
        "При переводе часов такое время пропадёт в один из дней. Выберите другое время или укажите дату окончания.",
        "starts_at",
    ),
    "invalid_timezone": (422, "Выберите часовой пояс серии.", "weekly.timezone"),
    "invalid_series": (
        422,
        "Начните не раньше сегодняшнего дня и выберите до 260 занятий.",
        "weekly.until",
    ),
    "invalid_scope": (422, "Это занятие не входит в серию.", "scope"),
    "empty_update": (422, "Укажите время, длительность или стоимость.", None),
    "past_occurrence": (422, "Выберите будущее время для занятия серии.", "starts_at"),
    "invalid_days": (422, "Проверьте выбранные дни недели.", "weekly.days"),
    "stale_lesson": (409, "Занятие изменилось. Откройте его ещё раз.", None),
    "stale_removal": (409, "Список занятий изменился. Проверьте последствия ещё раз.", None),
    "archived": (409, "Во время перерыва можно исправлять только прошлые занятия.", None),
    "invalid_range": (422, "Проверьте начало и конец периода.", "end"),
    "invalid_price": (422, "Укажите от 0 до 999 999 целых рублей.", "price"),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор.", None),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(OverlapError)
    async def warn(request: Request, error: OverlapError) -> JSONResponse:
        conflicts = [
            {
                "id": str(slot.id),
                **({"series_id": str(slot.series_id)} if slot.series_id else {}),
                **({"student_name": slot.conflict_student} if slot.conflict_student else {}),
                **(
                    {"checked_until": error.checked_until.isoformat()}
                    if error.checked_until
                    else {}
                ),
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
        return rejected_response(request, error.reason, FAILURES[error.reason])
