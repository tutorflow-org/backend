"""Проверка источника запроса и общие заголовки ответа."""

from collections.abc import Awaitable, Callable
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .errors import Failure, problem_response, unexpected
from .rate_limit import RequestBudget


def install_middleware(app: FastAPI) -> None:
    app.state.budget = RequestBudget()

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=app.state.settings.allowed_hosts)
    app.middleware("http")(request_context)


async def request_context(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request.state.started = perf_counter()
    request.state.request_id = uuid4().hex

    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        cross_site = request.headers.get("sec-fetch-site") == "cross-site"

        if cross_site or (
            origin and origin != str(request.app.state.settings.web_origin).removesuffix("/")
        ):
            return problem_response(
                request, Failure(403, "invalid_origin", "Откройте страницу сервиса.")
            )

    try:
        response = await call_next(request)
    except Exception as error:
        response = unexpected(request, error)

    counters = request.app.state.requests
    counters["total"] += 1

    if response.status_code >= 500:
        counters["server_errors"] += 1

    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"

    return response
