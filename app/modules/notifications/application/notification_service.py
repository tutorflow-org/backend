"""Чтение ленты, личные настройки и выпуск напоминаний независимо от входа."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ..domain import INTERVALS, due_at
from .ports import Deadline, Due, Inbox, Preferences, TransactionFactory


class NoticeUnavailableError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class NotificationService:
    transaction: TransactionFactory
    now: Callable[[], datetime]

    async def list_notifications(self, owner: UUID, offset: int, limit: int, unread: bool) -> Inbox:
        async with self.transaction(owner) as tx:
            return await tx.repository.inbox(offset, limit, unread, self.now())

    async def mark_read(self, owner: UUID, item: UUID | None) -> None:
        async with self.transaction(owner) as tx:
            await tx.lock()

            if not await tx.repository.read(item, self.now()):
                raise NoticeUnavailableError()

            await tx.commit_projection()

    async def get_settings(self, owner: UUID) -> Preferences:
        async with self.transaction(owner) as tx:
            return await tx.repository.settings()

    async def set_settings(self, owner: UUID, prefs: Preferences) -> None:
        async with self.transaction(owner) as tx:
            await tx.lock()
            await tx.repository.configure(prefs, self.now())
            await tx.commit_projection()

    async def deliver_due(self) -> None:
        async with self.transaction(UUID(int=0)) as tx:
            await tx.lock()

            now = self.now()
            pending: list[Due] = []

            for row in await tx.repository.candidates(now, now + max(INTERVALS.values())):
                for kind, enabled in (("day", row.day), ("hour", row.hour)):
                    instant = due_at(kind, row.start, now, row.available, enabled)

                    if instant is not None:
                        pending.append(Due(row, kind, instant))

            work: list[tuple[Deadline, datetime]] = []

            for deadline in await tx.repository.deadlines(now, now + INTERVALS["day"]):
                instant = due_at(
                    "day", deadline.due_at, now, deadline.available, deadline.available
                )

                if instant is not None:
                    work.append((deadline, instant))

            await tx.repository.remind(pending, work)

            await tx.commit_projection()
