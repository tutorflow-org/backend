"""Подключение ленты и напоминаний."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_notifications
lazy from .infrastructure import Sources


__all__ = ["router", "install_error_handlers", "create_notifications", "Sources"]
