"""Маршруты и предупреждение о занятых интервалах."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.errors import Failure, problem_response

from ..application import OverlapError
from .routes import router


__all__ = ["router", "install_error_handlers"]


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(OverlapError)
    async def warn(request: Request, error: OverlapError) -> JSONResponse:
        conflicts = [
            {
                "id": str(slot.id),
                "starts_at": slot.starts_at.isoformat(),
                "ends_at": slot.ends_at.isoformat(),
            }
            for slot in error.slots
        ]

        return problem_response(
            request,
            Failure(
                409,
                "lesson_overlap",
                "В это время уже есть занятия. Проверьте пересечения.",
                conflicts=conflicts,
            ),
        )
