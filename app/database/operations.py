"""Транзакция репетитора и квитанции подтверждённых действий."""

import hashlib
import hmac
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import ForeignKey, String, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from app.core import Transaction, UnitOfWork
from app.core.rules import RuleError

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


@dataclass(slots=True)
class SqlOperation[R]:
    data: R
    session: AsyncSession
    tutor_id: UUID
    secret: bytes = field(repr=False)
    pending: ReceiptRow | None = None

    async def replay(self, key: UUID, action: str, payload: object) -> UUID | None:
        if self.session.get_bind().dialect.name == "postgresql":
            await self.session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:resource, 1))"),
                {"resource": str(self.tutor_id)},
            )

        raw = json.dumps([self.tutor_id, action, payload], sort_keys=True, default=str).encode()
        digest = hmac.digest(self.secret, raw, hashlib.sha256)
        row = await self.session.get(ReceiptRow, (self.tutor_id, key))

        if row is not None:
            if row.action != action or not hmac.compare_digest(row.fingerprint, digest):
                raise RuleError("command_conflict")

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
) -> Transaction[R]:
    @asynccontextmanager
    async def open_operation(tutor_id: UUID) -> AsyncGenerator[UnitOfWork[R]]:
        async with sessions() as session:
            try:
                yield SqlOperation(repository(session, tutor_id), session, tutor_id, secret)
            finally:
                if session.in_transaction():
                    await session.rollback()


    return open_operation


@dataclass(frozen=True, slots=True)
class ActionLookup:
    sessions: async_sessionmaker[AsyncSession]

    async def get_result(self, tutor_id: UUID, key: UUID) -> ReceiptRow:
        async with self.sessions() as session:
            receipt = await session.get(ReceiptRow, (tutor_id, key))

            if receipt is None:
                raise RuleError("not_found")

            return receipt
