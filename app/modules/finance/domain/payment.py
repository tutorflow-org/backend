"""День получения денег и переходы ручной отметки одного урока."""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


OUTSTANDING_STATUS = "completed"
MINIMUM_PAID_PRICE = 1


class InvalidPaymentError(ValueError):
    pass


def local_day(now: datetime, timezone: str | None) -> date:
    try:
        return now.astimezone(ZoneInfo(timezone or "UTC")).date()
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise InvalidPaymentError("invalid_timezone") from error


def payment_month(month: str | None, today: date) -> tuple[date, date]:
    try:
        first = date.fromisoformat(month + "-01") if month else today.replace(day=1)
        last = (
            date(first.year + 1, 1, 1)
            if first.month == 12
            else first.replace(month=first.month + 1)
        )

        return first, last
    except ValueError as error:
        raise InvalidPaymentError("invalid_month") from error


@dataclass(frozen=True, slots=True)
class Payment:
    price: int
    paid_on: date | None
    version: UUID | None

    def mark(self, today: date) -> date:
        if self.price < MINIMUM_PAID_PRICE:
            raise InvalidPaymentError("free_lesson")

        if self.paid_on is not None:
            raise InvalidPaymentError("payment_changed")

        return today

    def check_current(self, version: UUID, price: int) -> None:
        if self.version != version or self.price != price or self.paid_on is None:
            raise InvalidPaymentError("payment_changed")

    def change_date(self, version: UUID, price: int, paid_on: date, today: date) -> date:
        self.check_current(version, price)

        if paid_on > today:
            raise InvalidPaymentError("future_payment")

        return paid_on
