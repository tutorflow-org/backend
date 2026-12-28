"""Точки подключения расписания."""

lazy from .api import install_error_handlers, router
lazy from .application.ports import StudentLesson
lazy from .calendar_factory import calendar_factory
lazy from .factory import create_schedule
lazy from .infrastructure.models import lesson_access, lesson_facts
lazy from .infrastructure.student_lessons import connect_calendar
lazy from .student_access import next_student_lesson, student_lessons


__all__ = [
    "StudentLesson",
    "connect_calendar",
    "student_lessons",
    "next_student_lesson",
    "calendar_factory",
    "lesson_facts",
    "lesson_access",
    "router",
    "install_error_handlers",
    "create_schedule",
]
