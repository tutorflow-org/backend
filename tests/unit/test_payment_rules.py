"""Проверка календарной даты и последствий исправления отметки."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.modules.finance.domain import InvalidPaymentError, Payment, local_day, payment_month


def test_payment_day_and_new_year():
    instant = datetime(2026, 12, 31, 20, tzinfo=UTC)
    today = local_day(instant, "Asia/Krasnoyarsk")

    assert today == date(2027, 1, 1)
    assert payment_month("2026-12", today) == (date(2026, 12, 1), today)

    with pytest.raises(InvalidPaymentError):
        Payment(0, None, None).mark(today)

    version = uuid4()
    paid = Payment(1500, today, version)

    with pytest.raises(InvalidPaymentError):
        paid.change_date(version, 1500, date(2027, 1, 2), today)

    with pytest.raises(InvalidPaymentError):
        paid.check_current(version, 1800)
