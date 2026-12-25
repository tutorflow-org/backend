"""Адаптеры хранения карточек."""

from .private_fields import PrivateFields
from .repository import SqlStudents


__all__ = ["PrivateFields", "SqlStudents"]
