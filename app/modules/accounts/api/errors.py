"""Публичные сообщения и статусы HTTP для отказов операций."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import ErrorDetails, rejected_response

from ..application import OperationRejectedError


FAILURES: dict[str, ErrorDetails] = {
    "invalid_photo": (
        422,
        "Выберите одиночное изображение JPEG или PNG до 16 мегапикселей.",
        "photo",
    ),
    "photo_too_large": (422, "Выберите фотографию размером до 5 МБ.", "photo"),
    "not_found": (404, "Запись не найдена.", None),
    "password_mismatch": (422, "Пароли не совпадают.", "password_confirmation"),
    "weak_password": (
        422,
        "Выберите менее распространённый пароль длиной от 10 до 128 символов.",
        "password",
    ),
    "wrong_password": (422, "Проверьте текущий пароль.", "current_password"),
    "email_unavailable": (
        409,
        "Не удалось изменить почту. Проверьте адрес или укажите другой.",
        "email",
    ),
    "invalid_code": (422, "Проверьте код из письма.", "code"),
    "code_expired": (422, "Срок действия кода истёк. Запросите новый.", "code"),
    "code_blocked": (422, "Запросите новый код.", "code"),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор.", None),
    "registration_completed": (409, "Регистрация уже завершена. Войдите в аккаунт.", None),
    "registration_ended": (409, "Эта заявка закрыта. Войдите или начните заново.", None),
    "mail_unavailable": (503, "Не удалось отправить письмо. Повторите попытку.", None),
    "invalid_credentials": (401, "Проверьте почту и пароль.", None),
    "student_required": (403, "Требуется аккаунт ученика.", None),
    "invitation_unavailable": (
        409,
        "Приглашение больше не действует. Попросите репетитора прислать новую ссылку.",
        None,
    ),
    "tutor_required": (403, "Требуется аккаунт репетитора.", None),
    "account_changed": (409, "Аккаунт изменился. Откройте кабинет заново.", None),
    "session_required": (401, "Войдите в аккаунт.", None),
    "invalid_name": (422, "Укажите имя.", "name"),
    "invalid_timezone": (422, "Укажите часовой пояс из списка.", "timezone"),
    "empty_update": (422, "Укажите изменения профиля.", None),
    "retry_later": (429, "Немного подождите перед повторной попыткой.", None),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(OperationRejectedError)
    async def rejected(request: Request, error: OperationRejectedError) -> JSONResponse:
        details = FAILURES[error.reason]

        if error.reason == "mail_unavailable" and error.retry_after:
            details = (503, "Почтовый сервер не подтвердил отправку. Проверяем результат.", None)

        return rejected_response(request, error.reason, details, error.retry_after)
