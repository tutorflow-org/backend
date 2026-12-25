"""Правила карточки ученика."""

from .student import InvalidStudentError, Student, validate_transition


__all__ = ["InvalidStudentError", "Student", "validate_transition"]
