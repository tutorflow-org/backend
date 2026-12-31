"""Сценарии заданий и данные для уведомлений, материалов и отчётов."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_homework
lazy from .infrastructure import Directory, assets, homework_events, homework_facts
lazy from .infrastructure.closure import close_student, submitted_files


__all__ = [
    "close_student",
    "submitted_files",
    "install_error_handlers",
    "router",
    "create_homework",
    "Directory",
    "assets",
    "homework_events",
    "homework_facts",
]
