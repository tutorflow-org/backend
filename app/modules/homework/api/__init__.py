"""Маршруты назначения и выполнения домашних заданий."""

from .errors import install_error_handlers
from .homework_routes import router


__all__ = ["install_error_handlers", "router"]
