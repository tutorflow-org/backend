"""Публичный интерфейс HTTP-сценариев обучения."""

from .errors import install_error_handlers
from .learning_routes import router


__all__ = ["install_error_handlers", "router"]
