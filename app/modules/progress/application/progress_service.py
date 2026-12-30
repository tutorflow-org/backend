"""Чтение учебных результатов и публикация ограниченного слепка."""

import asyncio
import hmac
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID, uuid4, uuid7
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..domain import Result, Summary, report_lines, summarize
from .ports import History, Repository, Snapshot, TransactionFactory


class ProgressError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Period:
    start: date
    end: date
    timezone: str


def _bounds(period: Period) -> tuple[datetime, datetime]:
    try:
        if not 0 <= (period.end - period.start).days <= 365:
            raise ProgressError("period")

        zone = ZoneInfo(period.timezone)

        return (
            datetime.combine(period.start, time.min, zone).astimezone(UTC),
            datetime.combine(period.end + timedelta(days=1), time.min, zone).astimezone(UTC),
        )
    except (ValueError, ZoneInfoNotFoundError, OverflowError) as error:
        raise ProgressError("period") from error


@dataclass(frozen=True, slots=True)
class ProgressService:
    transaction: TransactionFactory
    now: Callable[[], datetime]
    secret: bytes = field(repr=False)
    renderer: Callable[[Snapshot], bytes]

    async def _summary(
        self, repo: Repository, subject: UUID, learner: bool, period: Period
    ) -> Summary:
        start, end = await asyncio.to_thread(_bounds, period)
        data = await repo.facts(subject, learner, start, end)

        if data is None:
            raise ProgressError("not_found")

        lessons, cancelled, facts = data

        return summarize(
            lessons, cancelled, [Result(**asdict(item)) for item in facts], self.now(), learner
        )

    async def progress(self, owner: UUID, subject: UUID, learner: bool, period: Period) -> Summary:
        async with self.transaction(owner) as tx:
            return await self._summary(tx.repository, subject, learner, period)

    async def create(
        self, owner: UUID, key: UUID, student: UUID, period: Period, name: str, comment: str
    ) -> UUID:
        async with self.transaction(owner) as tx:
            if old := await tx.replay(
                key, "createReport", [student, asdict(period), name, comment]
            ):
                return old

            summary = await self._summary(tx.repository, student, False, period)
            item = uuid7()

            await tx.repository.save(
                Snapshot(
                    item,
                    student,
                    name,
                    period.start,
                    period.end,
                    comment,
                    report_lines(summary),
                    self.now(),
                )
            )
            await tx.commit(item)

            return item

    async def histories(self, owner: UUID, offset: int, limit: int) -> list[History]:
        async with self.transaction(owner) as tx:
            return await tx.repository.histories(offset, limit)

    async def erase(self, owner: UUID, item: UUID, key: UUID) -> None:
        async with self.transaction(owner) as tx:
            if await tx.replay(key, "eraseHistory", item):
                return

            if not await tx.repository.erase(item):
                raise ProgressError("not_found")

            await tx.commit(item)

    async def reports(self, owner: UUID, student: UUID, limit: int, offset: int) -> list[Snapshot]:
        async with self.transaction(owner) as tx:
            return await tx.repository.list_reports(student, limit, offset)

    def _token(self, item: UUID, generation: UUID) -> str:
        return hmac.digest(
            self.secret, b"progress-report:" + item.bytes + generation.bytes, "sha256"
        ).hex()

    async def share(self, owner: UUID, item: UUID, key: UUID, active: bool) -> str | None:
        async with self.transaction(owner) as tx:
            generation = await tx.replay(key, "shareReport", [item, active])
            report = await tx.repository.read(item)

            if not report:
                raise ProgressError("not_found")

            if generation is None:
                generation = uuid4()

                await tx.repository.share(
                    item,
                    generation if active else None,
                    self.now() + timedelta(days=30) if active else None,
                )
                await tx.commit(generation)
            elif (
                generation != report.generation
                or not report.expires_at
                or report.expires_at <= self.now()
            ):
                return None

            return self._token(item, generation) if active else None

    async def get(
        self, item: UUID, owner: UUID | None = None, token: str | None = None
    ) -> Snapshot:
        async with self.transaction(owner or UUID(int=0)) as tx:
            report = await tx.repository.read(item, public=owner is None)

            if not report:
                raise ProgressError("not_found")

            if owner is None and not (
                token
                and token.isascii()
                and report.generation
                and report.expires_at
                and self.now() < report.expires_at
                and hmac.compare_digest(token, self._token(item, report.generation))
            ):
                raise ProgressError("not_found")

            return report

    async def pdf(self, report: Snapshot) -> bytes:
        return await asyncio.to_thread(self.renderer, report)
