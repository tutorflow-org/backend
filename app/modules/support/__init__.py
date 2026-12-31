"""Доступные точки подключения поддержки."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_support
lazy from .infrastructure import Directory


__all__ = ["router", "install_error_handlers", "create_support", "Directory"]
