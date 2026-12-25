"""Публичные сообщения и статусы HTTP для отказов операций."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import Failure, problem_response

from ..application import OperationRejectedError


FAILURES: dict[str, tuple[int, str]] = {
    "not_found": (404, "Запись не найдена."),
    "password_mismatch": (422, "Пароли не совпадают."),
    "weak_password": (422, "Выберите менее распространённый пароль длиной от 10 до 128 символов."),
    "invalid_code": (422, "Проверьте код из письма."),
    "code_expired": (422, "Срок действия кода истёк. Запросите новый."),
    "code_blocked": (422, "Запросите новый код."),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор."),
    "registration_completed": (409, "Регистрация уже завершена. Войдите в аккаунт."),
    "registration_ended": (409, "Эта заявка закрыта. Войдите или начните заново."),
    "mail_unavailable": (503, "Не удалось отправить письмо. Повторите попытку."),
    "invalid_credentials": (401, "Проверьте почту и пароль."),
    "tutor_required": (403, "Требуется аккаунт репетитора."),
    "session_required": (401, "Войдите в аккаунт."),
    "invalid_name": (422, "Укажите имя."),
    "invalid_timezone": (422, "Укажите часовой пояс из списка."),
    "empty_update": (422, "Укажите изменения профиля."),
    "retry_later": (429, "Немного подождите перед повторной попыткой."),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(OperationRejectedError)
    async def rejected(request: Request, error: OperationRejectedError) -> JSONResponse:
        status, message = FAILURES[error.reason]

        if error.reason == "mail_unavailable" and error.retry_after:
            message = "Почтовый сервер не подтвердил отправку. Проверяем результат."

        field = {
            "password_mismatch": "password_confirmation",
            "weak_password": "password",
            "invalid_name": "name",
            "invalid_timezone": "timezone",
            "invalid_code": "code",
            "code_expired": "code",
            "code_blocked": "code",
        }.get(error.reason)
        fields = {field: message} if field else None

        return problem_response(
            request, Failure(status, error.reason, message, fields), error.retry_after
        )
