"""Проверка календарной даты и последствий исправления отметки."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.modules.finance.domain import InvalidPaymentError, Payment, local_day, payment_month


@pytest.mark.br(id="BR-052")
@pytest.mark.br(id="BR-064")
def test_payment_day_and_new_year():
    instant = datetime(2026, 12, 31, 20, tzinfo=UTC)
    today = local_day(instant, "Asia/Krasnoyarsk")

    assert today == date(2027, 1, 1)
    assert payment_month("2026-12", today) == (date(2026, 12, 1), today)


@pytest.mark.br(id="BR-014")
def test_free_lesson_rejects_payment():
    with pytest.raises(InvalidPaymentError, match="^free_lesson$"):
        Payment(0, None, None).mark(date(2027, 1, 1))


@pytest.mark.br(id="BR-057")
@pytest.mark.br(id="BR-064")
def test_correction_rejects_changed_price_or_future_day():
    today = date(2027, 1, 1)

    version = uuid4()
    paid = Payment(1500, today, version)

    with pytest.raises(InvalidPaymentError, match="^future_payment$"):
        paid.change_date(version, 1500, date(2027, 1, 2), today)

    with pytest.raises(InvalidPaymentError, match="^payment_changed$"):
        paid.check_current(version, 1800)
