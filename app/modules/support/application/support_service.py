"""Сценарии поддержки без чтения учебного содержимого."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid7

from ..domain import may_manage, next_status
from .ports import Account, Action, Message, Ticket, TransactionFactory


class SupportError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class SupportService:
    transaction: TransactionFactory
    operators: frozenset[UUID]
    now: Callable[[], datetime]

    def require_staff(self, actor: UUID) -> None:
        if actor not in self.operators:
            raise SupportError("denied")

    async def create(
        self, actor: UUID, key: UUID, subject: str, text: str, request_id: UUID | None
    ) -> UUID:
        async with self.transaction(actor) as tx:
            if old := await tx.replay(key, "createTicket", [subject, text, request_id]):
                return old

            now = self.now()
            ticket = Ticket(uuid7(), subject, "open", now, actor, request_id)

            await tx.repository.create(ticket, Message(False, text, now))
            await tx.commit(ticket.id)

            return ticket.id

    async def list_tickets(self, actor: UUID, staff: bool, offset: int, limit: int) -> list[Ticket]:
        if staff:
            self.require_staff(actor)

        async with self.transaction(actor) as tx:
            return await tx.repository.tickets(staff, offset, limit)

    async def get_ticket(self, actor: UUID, item: UUID) -> Ticket:
        async with self.transaction(actor) as tx:
            ticket = await tx.repository.find(item, actor in self.operators, False)

            if ticket is None:
                raise SupportError("not_found")

            if actor != ticket.owner:
                tx.repository.record(Action(actor, item, "read_ticket", self.now()))
                await tx.commit_projection()

            return ticket

    async def reply(self, actor: UUID, key: UUID, item: UUID, text: str, close: bool) -> UUID:
        async with self.transaction(actor) as tx:
            if old := await tx.replay(key, "replyTicket", [item, text, close]):
                return old

            ticket = await tx.repository.find(item, actor in self.operators, True)

            if ticket is None:
                raise SupportError("not_found")

            staff = ticket.owner != actor
            status = next_status(ticket.status, staff=staff, close=close)

            if status is None:
                raise SupportError("closed")

            now = self.now()

            await tx.repository.append(item, Message(staff, text, now), status)

            if staff:
                tx.repository.record(
                    Action(actor, item, "close_ticket" if close else "reply_ticket", now)
                )

            await tx.commit(item)

            return item

    async def lookup(self, actor: UUID, query: str | UUID) -> Account:
        self.require_staff(actor)

        async with self.transaction(actor) as tx:
            account = await tx.repository.find_account(query)

            if account is None:
                raise SupportError("not_found")

            tx.repository.record(Action(actor, account.id, "lookup", self.now()))
            await tx.commit_projection()

            return account

    async def manage(self, actor: UUID, key: UUID, target: UUID, action: str) -> UUID:
        if not may_manage(actor, target, self.operators):
            raise SupportError("denied")

        async with self.transaction(actor) as tx:
            if old := await tx.replay(key, "manageAccount", [target, action]):
                return old

            if not await tx.repository.manage(target, action):
                raise SupportError("not_found")

            tx.repository.record(Action(actor, target, action, self.now()))
            await tx.commit(target)

            return target

    async def history(self, actor: UUID, offset: int, limit: int) -> list[Action]:
        self.require_staff(actor)

        async with self.transaction(actor) as tx:
            return await tx.repository.history(offset, limit)
