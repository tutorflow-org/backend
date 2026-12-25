"""Сборка адаптера архива на соединении владельца операции."""

from functools import partial

from sqlalchemy import Subquery

from .expansion import distant_overlaps, expand_active, expand_hidden
from .infrastructure.student_calendar import StudentCalendar


def calendar_factory(payments: Subquery):
    return partial(
        StudentCalendar,
        payments=payments,
        expand_active=expand_active,
        expand_hidden=expand_hidden,
        distant_overlaps=distant_overlaps,
    )
