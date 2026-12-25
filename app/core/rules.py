"""Общие ограничения условий занятия и причины отказа."""

class RuleError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)

        self.reason = reason


def validate_terms(duration: int | None, price: int | None) -> None:
    if duration is not None and (type(duration) is not int or not 1 <= duration <= 720):
        raise RuleError("invalid_duration")

    if price is not None and (type(price) is not int or not 0 <= price <= 999_999):
        raise RuleError("invalid_price")
