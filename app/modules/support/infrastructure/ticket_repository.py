"""Выборка диалогов с ограничением по владельцу и запись административных операций."""

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from uuid import UUID, uuid7

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import utc

from ..application.ports import Account, Action, Message, Ticket
from .models import ActionRow, MessageRow, TicketRow


@dataclass(frozen=True, slots=True)
class Directory:
    lookup: Callable[[AsyncSession, str | UUID], Awaitable[tuple[UUID, str, str, bool] | None]]
    manage: Callable[[AsyncSession, UUID, str], Awaitable[bool]]
    usage: Callable[[AsyncSession, UUID], Awaitable[int]]


def _ticket(row: TicketRow, messages: tuple[Message, ...] = ()) -> Ticket:
    return Ticket(
        row.id, row.subject, row.status, utc(row.updated_at), row.owner, row.request_id, messages
    )


@dataclass(frozen=True, slots=True)
class SqlTickets:
    session: AsyncSession
    owner: UUID
    directory: Directory

    async def create(self, ticket: Ticket, message: Message) -> None:
        self.session.add(
            TicketRow(
                id=ticket.id,
                owner=self.owner,
                subject=ticket.subject,
                status=ticket.status,
                request_id=ticket.request_id,
                updated_at=ticket.updated_at,
            )
        )
        await self.session.flush()
        self.session.add(MessageRow(id=uuid7(), ticket_id=ticket.id, **asdict(message)))

    def _visible(self, staff: bool):
        query = select(TicketRow)

        return query if staff else query.where(TicketRow.owner == self.owner)

    async def tickets(self, staff: bool, offset: int, limit: int) -> list[Ticket]:
        query = (
            self._visible(staff)
            .order_by(TicketRow.updated_at.desc(), TicketRow.id.desc())
            .offset(offset)
            .limit(limit)
        )

        return [_ticket(row) for row in await self.session.scalars(query)]

    async def find(self, item: UUID, staff: bool, lock: bool) -> Ticket | None:
        query = self._visible(staff).where(TicketRow.id == item)
        row = await self.session.scalar(query.with_for_update() if lock else query)

        if not row or lock:
            return _ticket(row) if row else None

        messages = await self.session.scalars(
            select(MessageRow).where(MessageRow.ticket_id == item).order_by(MessageRow.id)
        )

        return _ticket(row, tuple(Message(m.staff, m.text, utc(m.created_at)) for m in messages))

    async def append(self, item: UUID, message: Message, status: str) -> None:
        await self.session.execute(
            update(TicketRow)
            .where(TicketRow.id == item)
            .values(status=status, updated_at=message.created_at)
        )
        self.session.add(MessageRow(id=uuid7(), ticket_id=item, **asdict(message)))

    async def find_account(self, query: str | UUID) -> Account | None:
        data = await self.directory.lookup(self.session, query)

        return Account(*data, await self.directory.usage(self.session, data[0])) if data else None

    async def manage(self, target: UUID, action: str) -> bool:
        return await self.directory.manage(self.session, target, action)

    def record(self, action: Action) -> None:
        self.session.add(ActionRow(id=uuid7(), **asdict(action)))

    async def history(self, offset: int, limit: int) -> list[Action]:
        rows = await self.session.scalars(
            select(ActionRow).order_by(ActionRow.id.desc()).offset(offset).limit(limit)
        )

        return [Action(row.actor, row.target, row.kind, utc(row.occurred_at)) for row in rows]
