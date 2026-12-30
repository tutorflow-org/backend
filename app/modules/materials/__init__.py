"""Точки подключения учебных материалов."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_materials
lazy from .infrastructure import (
    Directory,
    close_deliveries,
    purge_staged,
    read_file,
    reserve_files,
    storage_usage,
)
lazy from .infrastructure.objects import open_bucket, sync_objects


__all__ = [
    "open_bucket",
    "sync_objects",
    "router",
    "install_error_handlers",
    "create_materials",
    "Directory",
    "close_deliveries",
    "purge_staged",
    "reserve_files",
    "read_file",
    "storage_usage",
]
