"""Нарушение бизнес-правила с причиной и сроком ожидания."""

from datetime import timedelta


class RuleViolationError(Exception):
    def __init__(self, reason: str, *, wait: timedelta | None = None):
        super().__init__(reason)

        self.reason = reason
        self.wait = wait
