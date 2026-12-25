"""Точки подключения расписания."""

lazy from .api import install_error_handlers, router
lazy from .calendar_factory import calendar_factory
lazy from .factory import create_schedule
lazy from .infrastructure.models import lesson_facts


__all__ = [
    "calendar_factory",
    "lesson_facts",
    "router",
    "install_error_handlers",
    "create_schedule",
]
