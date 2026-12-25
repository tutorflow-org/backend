"""Входные точки модуля учеников."""

lazy from .api import router
lazy from .factory import create_students
lazy from .infrastructure.models import student_directory


__all__ = ["router", "create_students", "student_directory"]
