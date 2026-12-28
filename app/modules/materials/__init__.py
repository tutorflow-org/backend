"""Точки подключения учебных материалов."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_materials
lazy from .infrastructure import Directory, close_deliveries, purge_staged


__all__ = [
    "router",
    "install_error_handlers",
    "create_materials",
    "Directory",
    "close_deliveries",
    "purge_staged",
]
