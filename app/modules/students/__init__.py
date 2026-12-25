"""Входные точки модуля учеников."""

lazy from .api import install_error_handlers, router
lazy from .factory import create_students
lazy from .infrastructure.models import student_directory


__all__ = ["install_error_handlers", "router", "create_students", "student_directory"]
