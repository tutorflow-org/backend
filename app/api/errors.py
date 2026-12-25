"""Безопасные HTTP-ошибки с кодом и номером обращения."""

import json
import logging
from dataclasses import dataclass
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.rules import RuleError

from .schemas import Problem
from .schemas import response_spec as response_spec


@dataclass(frozen=True, slots=True)
class Failure:
    status: int
    code: str
    detail: str
    fields: dict[str, str] | None = None
    conflicts: list[dict[str, str]] | None = None


def problem_response(
    request: Request, failure: Failure, retry_after: int | None = None
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or uuid4().hex
    headers = {"Cache-Control": "no-store", "X-Request-ID": request_id}

    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)

    problem = Problem(
        type=f"/problems/{failure.code}",
        title="Не удалось выполнить действие",
        status=failure.status,
        code=failure.code,
        detail=failure.detail,
        request_id=request_id,
        retry_after=retry_after,
        fields=failure.fields,
        conflicts=failure.conflicts,
    )

    return JSONResponse(
        problem.model_dump(exclude_none=True),
        status_code=failure.status,
        media_type="application/problem+json",
        headers=headers,
    )


FIELD_NAMES = frozenset(
    {
        "email",
        "duration",
        "price",
        "contacts",
        "notes",
        "student_id",
        "starts_at",
        "paid_on",
        "lesson_id",
        "password",
        "password_confirmation",
        "name",
        "timezone",
        "remember",
        "registration_id",
        "code",
        "Idempotency-Key",
        "X-User-Activity",
    }
)


def _field_errors(error: RequestValidationError) -> dict[str, str]:
    result: dict[str, str] = {}

    for issue in error.errors():
        location = issue.get("loc", ())

        if len(location) != 2 or location[1] not in FIELD_NAMES:
            continue

        name = location[1]
        message = "Проверьте значение."

        if issue["type"] == "missing" or (
            name == "password_confirmation" and issue["type"] == "too_short"
        ):
            message = "Заполните поле."
        elif name == "password" and issue["type"] in {"too_short", "too_long"}:
            message = "Проверьте длину пароля."
        elif name == "email":
            message = "Укажите корректный адрес почты."

        result[name] = message

    return result


def unexpected(request: Request, error: Exception) -> JSONResponse:
    response = problem_response(request, Failure(500, "internal_error", "Повторите попытку позже."))
    route = request.scope.get("route")
    event = {
        "event": "request_failed",
        "request_id": response.headers["X-Request-ID"],
        "route": getattr(route, "path", None),
        "operation": getattr(route, "operation_id", None),
        "status": 500,
        "error": type(error).__name__,
        "duration_ms": round(
            1000 * (perf_counter() - getattr(request.state, "started", perf_counter())), 2
        ),
    }

    logging.getLogger(__name__).error(json.dumps(event))

    return response


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        code, message = {
            404: ("not_found", "Страница не найдена."),
            405: ("method_not_allowed", "Метод не поддерживается."),
        }.get(error.status_code, ("http_error", "Не удалось выполнить запрос."))
        response = problem_response(request, Failure(error.status_code, code, message))

        if error.headers:
            response.headers.update(error.headers)

        return response


    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, error: RequestValidationError) -> JSONResponse:
        return problem_response(
            request,
            Failure(422, "invalid_input", "Проверьте поля формы.", _field_errors(error) or None),
        )


    @app.exception_handler(RuleError)
    async def rule_error(request: Request, error: RuleError) -> JSONResponse:
        status, detail, field = RULES[error.reason]

        return problem_response(
            request, Failure(status, error.reason, detail, {field: detail} if field else None)
        )


    app.add_exception_handler(Exception, unexpected)


RULES: dict[str, tuple[int, str, str | None]] = {
    "not_found": (404, "Запись не найдена.", None),
    "invalid_name": (422, "Укажите имя ученика.", "name"),
    "invalid_duration": (422, "Укажите от 1 до 720 целых минут.", "duration"),
    "invalid_start": (422, "Укажите время с точностью до минуты и часовым поясом.", "starts_at"),
    "invalid_status": (409, "Нельзя отметить это занятие проведённым.", None),
    "invalid_range": (422, "Проверьте начало и конец периода.", "end"),
    "invalid_price": (422, "Укажите от 0 до 999 999 целых рублей.", "price"),
    "command_conflict": (409, "Для нового действия нужен новый идентификатор.", None),
}
