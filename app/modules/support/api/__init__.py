"""Маршруты поддержки и обработка ошибок."""

from .errors import install_error_handlers
from .support_routes import router


__all__ = ["router", "install_error_handlers"]
