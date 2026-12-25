"""Контроль очереди и срока хранения временных данных аккаунтов."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import perf_counter

from .ports import TransactionFactory


@dataclass(frozen=True, slots=True)
class MaintenanceService:
    transaction: TransactionFactory
    now: Callable[[], datetime]

    async def purge_expired(self) -> dict[str, int | float]:
        now = self.now()
        started = perf_counter()

        async with self.transaction() as tx:
            count, oldest = await tx.maintenance.get_backlog()
            query_duration = perf_counter() - started

            await tx.maintenance.purge_expired(now, now - timedelta(days=1), limit=500)
            await tx.commit()

        return {
            "mail_pending": count,
            "mail_oldest_seconds": max(0, int((now - oldest).total_seconds())) if oldest else 0,
            "backlog_query_ms": round(query_duration * 1000, 2),
        }
