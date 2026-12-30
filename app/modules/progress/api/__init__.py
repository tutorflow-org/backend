"""Маршруты отчётов и обработка ошибок."""

from .errors import install_error_handlers
from .progress_routes import router


__all__ = ["router", "install_error_handlers"]
