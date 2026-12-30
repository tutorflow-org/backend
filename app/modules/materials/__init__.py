"""Точки подключения учебных материалов."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_materials
lazy from .infrastructure import Directory, close_deliveries, purge_staged, read_file, reserve_files


__all__ = [
    "router",
    "install_error_handlers",
    "create_materials",
    "Directory",
    "close_deliveries",
    "purge_staged",
    "reserve_files",
    "read_file",
]
