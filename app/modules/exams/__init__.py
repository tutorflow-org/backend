"""Подключение проверенных источников экзаменационных заданий."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_exams, external_card


__all__ = ["router", "install_error_handlers", "create_exams", "external_card"]
