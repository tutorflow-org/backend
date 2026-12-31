"""Преобразование отказов по правилам задания в результаты сценариев."""

from collections.abc import Generator
from contextlib import contextmanager

from ..domain import InvalidHomeworkError


class HomeworkError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)

        self.reason = reason


@contextmanager
def use_case() -> Generator[None]:
    try:
        yield
    except InvalidHomeworkError as error:
        raise HomeworkError(str(error)) from error
