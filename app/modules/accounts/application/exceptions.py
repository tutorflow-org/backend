"""Перевод нарушений правил в отказы прикладных операций."""

from collections.abc import Awaitable, Callable
from functools import wraps
from math import ceil

from ..domain import RuleViolationError


class OperationRejectedError(Exception):
    def __init__(self, reason: str, *, retry_after: int | None = None):
        super().__init__(reason)

        self.reason = reason
        self.retry_after = retry_after


def use_case[**P, R](operation: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    @wraps(operation)
    async def run(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await operation(*args, **kwargs)
        except RuleViolationError as error:
            seconds = ceil(error.wait.total_seconds()) if error.wait is not None else None

            raise OperationRejectedError(error.reason, retry_after=seconds) from error


    return run
