"""В отчёте сравниваются равные части месяцев и не смешиваются ожидаемые оплаты."""

from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from types import SimpleNamespace
from uuid import uuid4

from app.modules.finance.application import PaymentService


async def test_report_uses_paid_dates_and_separates_expected_lessons():
    now = datetime(2027, 3, 30, 10, tzinfo=UTC)


    class Repo:
        async def daily_receipts(self, start, end):
            return [(date(2027, 2, 28), 1000), (date(2027, 3, 3), 2000)]

        async def expected(self, start, end, instant):
            assert end == datetime(2027, 3, 31, 21, tzinfo=UTC)

            return [
                (uuid4(), "Ученик", now, 600, "completed"),
                (uuid4(), "Ученик", now, 700, "planned"),
            ]


    @asynccontextmanager
    async def transaction(owner):
        yield SimpleNamespace(repository=Repo())


    result = await PaymentService(transaction, lambda: now).report(
        uuid4(), "2027-03", "Europe/Moscow"
    )

    assert result["last_day"] == date(2027, 2, 28)
    assert result["compare"] == 1000
    assert result["forecast"] == 3300
    assert result["expected"] == 1300
    assert len(result["months"]) == 6
