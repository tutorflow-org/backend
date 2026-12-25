"""Публичная схема ошибок и описание ответов для OpenAPI."""

from pydantic import BaseModel


class Problem(BaseModel):
    type: str
    title: str
    status: int
    code: str
    detail: str
    request_id: str
    retry_after: int | None = None
    fields: dict[str, str] | None = None
    conflicts: list[dict[str, str]] | None = None


DESCRIPTIONS = {
    401: "Требуется вход",
    403: "Источник запроса отклонён",
    404: "Запись не найдена",
    409: "Состояние изменилось",
    422: "Ошибка ввода",
    429: "Пауза перед повтором",
    500: "Ошибка сервиса",
    503: "Временная недоступность",
}


def response_spec(*statuses: int) -> dict[int | str, dict[str, object]]:
    responses: dict[int | str, dict[str, object]] = {}

    for status in (*statuses, 500):
        headers = {"X-Request-ID": {"schema": {"type": "string"}}}

        if status in {429, 503}:
            headers["Retry-After"] = {"schema": {"type": "integer"}}

        responses[status] = {
            "description": DESCRIPTIONS[status],
            "content": {"application/problem+json": {"schema": Problem.model_json_schema()}},
            "headers": headers,
        }

    return responses
