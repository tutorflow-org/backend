"""Точки подключения финансового учёта."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_finance
lazy from .infrastructure.models import payment_dates


__all__ = ["router", "install_error_handlers", "create_finance", "payment_dates"]
