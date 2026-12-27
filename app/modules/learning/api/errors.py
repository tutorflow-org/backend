"""Ошибки при смене данных, недоступном задании или истёкшем сроке."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import ErrorDetails, rejected_response

from ..application import InvalidChangeError


FAILURES: dict[str, ErrorDetails] = {
    "command_conflict": (409, "Команда уже использована.", None),
    "not_connected": (409, "Ученик больше не подключён к карточке.", None),
    "learning_changed": (409, "Данные изменились. Обновите кабинет.", None),
    "answer_locked": (409, "После показа ключа ответ изменить нельзя.", None),
    "deadline": (409, "Срок сдачи истёк.", None),
    "invalid_work": (422, "Проверьте состав работы и допустимость действия.", None),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(InvalidChangeError)
    async def rejected(request: Request, error: InvalidChangeError) -> JSONResponse:
        return rejected_response(request, str(error), FAILURES[str(error)])
