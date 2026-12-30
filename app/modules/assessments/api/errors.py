"""Отказы конструктора, прохождения и проверки."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import ErrorDetails, rejected_response

from ..application import AssessmentError


FAILURES: dict[str, ErrorDetails] = {
    "assessment_conflict": (409, "Повторите запрос с исходными данными.", None),
    "assessment_changed": (409, "Данные изменились. Проверьте текущую версию.", None),
    "assessment_not_found": (404, "Тест или материал недоступен.", None),
    "assessment_file": (409, "Проверьте доступность файлов.", None),
    "assessment_closed": (409, "Работа приостановлена или отменена.", None),
    "assessment_expired": (409, "Время на выполнение закончилось.", None),
    "attempts_exhausted": (409, "Все попытки использованы.", None),
    "attempt_closed": (409, "Действие недоступно для этой попытки.", None),
    "assessment_incomplete": (422, "Заполните тест и все незавершённые карточки.", None),
    "assessment_recipient": (409, "Проверьте получателей и связь с занятием.", None),
    "invalid_position": (422, "Такого номера в тесте нет.", None),
    "invalid_key": (422, "Ключ не соответствует карточке.", None),
    "invalid_block": (422, "Проверьте ссылку или вложение.", None),
    "invalid_points": (422, "Проверьте шаг и максимум баллов.", None),
    "invalid_card_count": (422, "В записи банка нужна одна карточка.", None),
    "invalid_attempt_limit": (422, "Лимит можно увеличить до ста попыток.", None),
    "invalid_answer": (422, "Ответ не соответствует типу вопроса.", None),
    "missing_answers": (409, "Остались вопросы без ответа. Подтвердите сдачу с пропусками.", None),
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AssessmentError)
    async def rejected(request: Request, error: AssessmentError) -> JSONResponse:
        return rejected_response(request, error.reason, FAILURES[error.reason])
