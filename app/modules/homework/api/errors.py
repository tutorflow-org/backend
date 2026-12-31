"""Публичные сообщения об отказах в выдаче, сдаче и проверке."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import ErrorDetails, rejected_response

from ..application import HomeworkError


FAILURES: dict[str, ErrorDetails] = {
    "homework_unavailable": (404, "Задание или получатель недоступны.", None),
    "file_unavailable": (404, "Вложение недоступно.", None),
    "student_archived": (409, "Занятия приостановлены.", None),
    "recipient_changed": (409, "Подключение изменилось. Проверьте получателя ещё раз.", None),
    "connection_closed": (409, "Подключение завершено.", None),
    "homework_changed": (409, "Задание изменилось. Проверьте актуальную версию.", None),
    "homework_closed": (409, "Задание уже закрыто.", None),
    "homework_started": (409, "Условие задания уже нельзя изменить.", None),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор.", None),
    "missing_submission": (409, "Нет решения для проверки.", None),
    "deadline_passed": (409, "Срок сдачи истёк.", None),
    "missing_instruction": (422, "Добавьте название и условие или вложение.", None),
    "invalid_deadline": (422, "Укажите будущий срок или снимите ограничение.", "due_at"),
    "invalid_files": (422, "Допускается до пяти разных файлов.", "files"),
    "invalid_recipients": (
        422,
        "Проверьте список получателей. К уроку можно привязать только одного ученика.",
        "recipients",
    ),
    "invalid_scale": (422, "Проверьте способ и шкалу оценки.", "grading"),
    "invalid_grade": (422, "Оценка не соответствует шкале.", "grade"),
    "check_only": (422, "Достаточно отметки о выполнении.", None),
    "missing_solution": (422, "Добавьте решение или вложение.", None),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HomeworkError)
    async def rejected(request: Request, error: HomeworkError) -> JSONResponse:
        return rejected_response(request, error.reason, FAILURES[error.reason])
