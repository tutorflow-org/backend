"""Публичные точки подключения обучения."""

lazy from .api.errors import install_error_handlers
lazy from .api.learning_routes import router
lazy from .factory import create_learning


__all__ = ["create_learning", "install_error_handlers", "router"]
