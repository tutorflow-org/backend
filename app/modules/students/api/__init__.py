"""Публичные маршруты и обработчики ошибок модуля."""

from fastapi import APIRouter

from .connection_routes import router as connection_router
from .errors import install_error_handlers
from .student_routes import router as student_router


router = APIRouter()

router.include_router(student_router)
router.include_router(connection_router)

__all__ = ["router", "install_error_handlers"]
