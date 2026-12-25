"""Точки подключения расписания."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_schedule


__all__ = ["router", "install_error_handlers", "create_schedule"]
