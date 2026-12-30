"""Доступные точки подключения отчётов."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_progress
lazy from .infrastructure import Sources
lazy from .infrastructure.closure import close_links, closed_links, preserve_history


__all__ = [
    "preserve_history",
    "close_links",
    "closed_links",
    "router",
    "install_error_handlers",
    "create_progress",
    "Sources",
]
