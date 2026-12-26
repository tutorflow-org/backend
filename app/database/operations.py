"""Транзакция репетитора и квитанции подтверждённых действий."""

import hashlib
import hmac
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import ForeignKey, String, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Timestamps


class ReceiptRow(Timestamps, Base):
    __tablename__ = "action_receipts"
    tutor_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[UUID] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(String(48))
    fingerprint: Mapped[bytes]
    result_id: Mapped[UUID]


async def lock_owner(session: AsyncSession, tutor_id: UUID) -> None:
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:resource, 1))"),
            {"resource": str(tutor_id)},
        )


@dataclass(slots=True)
class SqlOperation[R]:
    repository: R
    session: AsyncSession
    tutor_id: UUID
    secret: bytes = field(repr=False)
    conflict: Callable[[], Exception]
    pending: ReceiptRow | None = None

    async def lock(self) -> None:
        await lock_owner(self.session, self.tutor_id)

    async def commit_projection(self) -> None:
        if self.pending is not None:
            raise RuntimeError("Ожидается подтверждение команды.")

        await self.session.commit()

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None:
        await self.lock()

        raw = json.dumps([self.tutor_id, action, payload], sort_keys=True, default=str).encode()
        digest = hmac.digest(self.secret, raw, hashlib.sha256)
        row = await self.session.get(ReceiptRow, (self.tutor_id, key))

        if row is not None:
            if row.action != action or not hmac.compare_digest(row.fingerprint, digest):
                raise self.conflict()

            return row.result_id

        self.pending = ReceiptRow(
            tutor_id=self.tutor_id, key=key, action=action, fingerprint=digest
        )

        return None

    async def commit(self, result_id: UUID) -> None:
        if self.pending is None:
            raise RuntimeError("Для записи нужна новая команда.")

        self.pending.result_id = result_id

        self.session.add(self.pending)
        await self.session.commit()


def transactions[R](
    sessions: async_sessionmaker[AsyncSession],
    repository: Callable[[AsyncSession, UUID], R],
    secret: bytes,
    conflict: Callable[[], Exception],
) -> Callable[[UUID], AbstractAsyncContextManager[SqlOperation[R]]]:
    @asynccontextmanager
    async def open_operation(tutor_id: UUID) -> AsyncGenerator[SqlOperation[R]]:
        async with sessions() as session:
            try:
                yield SqlOperation(
                    repository(session, tutor_id), session, tutor_id, secret, conflict
                )
            finally:
                if session.in_transaction():
                    await session.rollback()


    return open_operation
