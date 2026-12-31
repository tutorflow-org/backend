"""Доступ к обращениям и переходы состояний переписки."""

from uuid import UUID


def may_manage(operator: UUID, target: UUID, staff: frozenset[UUID]) -> bool:
    return operator in staff and target not in staff


def next_status(status: str, *, staff: bool, close: bool) -> str | None:
    if status == "closed":
        return None

    if close:
        return "closed"

    return "answered" if staff else "open"
