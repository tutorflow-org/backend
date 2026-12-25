"""Перевод отказов модуля в ответы API."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import ErrorDetails, rejected_response

from ..application import OperationRejectedError


FAILURES: dict[str, ErrorDetails] = {
    "invitation_unavailable": (
        404,
        "Приглашение больше не действует. Попросите новую ссылку.",
        None,
    ),
    "connection_changed": (409, "Подключение изменилось. Проверьте карточку ещё раз.", None),
    "already_linked": (409, "У вас уже есть подключение к этому репетитору.", None),
    "invalid_period": (422, "Выберите период не более 100 дней.", None),
    "not_found": (404, "Запись не найдена.", None),
    "invalid_name": (422, "Укажите имя ученика.", "name"),
    "invalid_duration": (422, "Укажите от 1 до 720 целых минут.", "duration"),
    "invalid_price": (422, "Укажите от 0 до 999 999 целых рублей.", "price"),
    "student_changed": (409, "Данные изменились. Проверьте последствия ещё раз.", None),
    "student_archived": (409, "Для изменения карточки верните ученика из архива.", None),
    "student_history": (409, "У ученика есть история. Карточку можно отправить в архив.", None),
    "invalid_change": (422, "Передайте изменённые поля.", None),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор.", None),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(OperationRejectedError)
    async def rejected(request: Request, error: OperationRejectedError) -> JSONResponse:
        return rejected_response(request, error.reason, FAILURES[error.reason])
