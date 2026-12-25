"""Правила карточки ученика."""

from .connection import (
    INVITATION_LIFETIME,
    invitation_state,
    may_change_connection,
    overlapping_lessons,
)
from .student import InvalidStudentError, Student, validate_transition


__all__ = [
    "INVITATION_LIFETIME",
    "invitation_state",
    "may_change_connection",
    "overlapping_lessons",
    "InvalidStudentError",
    "Student",
    "validate_transition",
]
