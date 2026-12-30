"""Безопасные сообщения о загрузке, отправке и отзыве."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import ErrorDetails, rejected_response

from ..application import MaterialError


FAILURES: dict[str, ErrorDetails] = {
    "not_found": (404, "Материал или получатель недоступен.", None),
    "recipient_changed": (409, "Подключение изменилось. Проверьте получателя ещё раз.", None),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор.", None),
    "student_archived": (409, "Занятия приостановлены.", None),
    "material_changed": (409, "Список передач изменился. Проверьте его заново.", None),
    "attachment_required": (409, "Файл используется в выданной работе.", None),
    "answer_too_large": (422, "Файл ответа больше 5 МБ. Выберите другой PDF, JPEG или PNG.", None),
    "answer_format": (422, "Выберите исправный PDF, JPEG или PNG до 5 МБ.", None),
    "quota_exceeded": (409, "Превышена квота файлов аккаунта.", None),
    "material_too_large": (422, "Файл больше 25 МБ. Выберите другой PDF, JPEG или PNG.", None),
    "material_filename": (422, "Проверьте имя файла.", None),
    "material_format": (422, "Выберите исправный PDF, JPEG или PNG до 25 МБ.", None),
    "material_batch": (422, "Выберите от одного до пяти разных материалов.", None),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(MaterialError)
    async def rejected(request: Request, error: MaterialError) -> JSONResponse:
        return rejected_response(request, error.reason, FAILURES[error.reason])
