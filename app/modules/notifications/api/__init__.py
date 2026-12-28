"""Операции с лентой и настройками."""

from .errors import install_error_handlers
from .notification_routes import router


__all__ = ["router", "install_error_handlers"]
