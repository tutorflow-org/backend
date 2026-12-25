"""Настройки и фабрика приложения."""

from .settings import Settings, get_settings
lazy from .factory import create_app


__all__ = ["Settings", "create_app", "get_settings"]
