"""Маршруты конструктора и прохождения тестов."""

from fastapi import APIRouter

from app.api.errors import response_spec

from .attempt_routes import router as attempts
from .author_routes import router as author
from .errors import install_error_handlers


router = APIRouter(tags=["Тесты"], responses=response_spec(401, 403, 404, 409, 422))

router.include_router(author)
router.include_router(attempts)

__all__ = ["router", "install_error_handlers"]
