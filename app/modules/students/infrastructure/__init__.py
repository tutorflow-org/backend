"""Адаптеры хранения карточек."""

from .private_fields import PrivateFields
from .student_repository import SqlStudents


__all__ = ["PrivateFields", "SqlStudents"]
