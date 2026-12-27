"""Проекции участников и шифрование содержимого работ в одной сессии."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from sqlalchemy import Subquery, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..application.ports import Data
from .models import DeliveryRow, LearningRow


class Fields(Protocol):
    def encrypt(
        self, value: str | None, tutor_id: UUID, student_id: UUID, field: str
    ) -> bytes | None: ...

    def decrypt(
        self, value: bytes | None, tutor_id: UUID, student_id: UUID, field: str
    ) -> str | None: ...


@dataclass(slots=True)
class SqlLearning:
    session: AsyncSession
    owner: UUID
    directory_view: Subquery
    names: Callable[[AsyncSession, set[UUID]], Awaitable[dict[UUID, str]]]
    private: Fields

    def _encode(self, data: Data, owner: UUID, card: UUID, key: str) -> bytes:
        result = self.private.encrypt(json.dumps(data, ensure_ascii=False), owner, card, key)

        assert result is not None

        return result

    def _decode(self, content: bytes, owner: UUID, card: UUID, key: str) -> Data:
        return json.loads(self.private.decrypt(content, owner, card, key) or "{}")

    async def profile(self) -> Data:
        row = await self.session.get(LearningRow, self.owner)

        if not row:
            return {"revision": 0, "portrait": None, "settings": {}}

        return {
            "revision": row.revision,
            "portrait": row.portrait,
            "settings": self._decode(row.content, self.owner, self.owner, "learning"),
        }

    async def put_profile(self, fields: Data) -> None:
        await self.session.merge(
            LearningRow(
                account_id=self.owner,
                revision=fields["revision"],
                portrait=fields["portrait"],
                content=self._encode(fields["settings"], self.owner, self.owner, "learning"),
            )
        )

    async def directory(self, tutor: bool) -> list[Data]:
        c = self.directory_view.c
        other = c.account_id if tutor else c.tutor_id
        rows = (
            await self.session.execute(
                select(self.directory_view, LearningRow.portrait)
                .outerjoin(LearningRow, LearningRow.account_id == other)
                .where(
                    c.tutor_id == self.owner
                    if tutor
                    else (c.account_id == self.owner) & c.archived_at.is_(None)
                )
                .order_by(c.id)
            )
        ).all()
        names = (
            await self.names(self.session, {r.tutor_id for r in rows}) if not tutor and rows else {}
        )

        return [
            {
                "card": str(r.id),
                "owner": str(r.tutor_id),
                "name": r.name if tutor else names[r.tutor_id],
                "recipient": str(r.account_id) if r.account_id else None,
                "portrait": r.portrait,
                "archived": r.archived_at is not None,
                "expires": r.expires_at.isoformat() if r.expires_at and tutor else None,
            }
            for r in rows
        ]

    async def deliveries(self, tutor: bool, ids: list[int] | None = None) -> list[Data]:
        d = DeliveryRow
        c = self.directory_view.c
        q = (
            select(d).where(d.tutor_id == self.owner)
            if tutor
            else (
                select(d)
                .join(
                    self.directory_view,
                    (c.id == d.student_id)
                    & (c.tutor_id == d.tutor_id)
                    & (c.account_id == d.recipient_id),
                )
                .where(d.recipient_id == self.owner, c.archived_at.is_(None))
            )
        )

        if ids is not None:
            q = q.where(d.id.in_(ids)).with_for_update(of=d)

        rows = await self.session.scalars(q.order_by(d.id.desc()))

        return [
            {
                **self._decode(r.content, r.tutor_id, r.student_id, "delivery:" + str(r.id)),
                "id": r.id,
                "revision": r.revision,
                "owner": str(r.tutor_id),
                "card": str(r.student_id),
                "recipient": str(r.recipient_id),
            }
            for r in rows
        ]

    async def put_delivery(self, item: Data) -> None:
        key = item["id"]
        tutor = UUID(item["owner"])
        card = UUID(item["card"])
        data = {
            k: v
            for k, v in item.items()
            if k not in {"id", "owner", "card", "recipient", "revision"}
        }
        encrypted = self._encode(data, tutor, card, "delivery:" + str(key))

        if item["revision"] == 1:
            self.session.add(
                DeliveryRow(
                    id=key,
                    tutor_id=tutor,
                    student_id=card,
                    recipient_id=UUID(item["recipient"]),
                    revision=1,
                    content=encrypted,
                )
            )
        else:
            row = await self.session.get(DeliveryRow, key)

            assert row and row.tutor_id == tutor and row.student_id == card

            row.content = encrypted
            row.revision = item["revision"]
