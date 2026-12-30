"""Перевод нарушений правил теста в отказы прикладных операций."""

from collections.abc import Awaitable, Callable
from functools import wraps

from ..domain import InvalidAssessmentError


class AssessmentError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)

        self.reason = reason


def use_case[**P, R](operation: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    @wraps(operation)
    async def run(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await operation(*args, **kwargs)
        except InvalidAssessmentError as exc:
            raise AssessmentError(str(exc)) from exc


    return run
