"""Публичные маршруты и обработчики ошибок модуля."""

from .errors import install_error_handlers
from .student_routes import router


__all__ = ["router", "install_error_handlers"]
