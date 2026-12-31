"""Маршруты и отказы модуля материалов."""

from .errors import install_error_handlers
from .material_routes import router


__all__ = ["install_error_handlers", "router"]
