"""Доступ к своим обращениям, очереди сотрудников и управлению сеансами."""

from uuid import UUID

from fastapi import APIRouter

from app.api.errors import response_spec
from app.api.parameters import CommandKey, Offset, PageLimit
from app.modules.accounts import AccountDep

from .dependencies import SupportDep
from .schemas import (
    AccountView,
    ActionView,
    Conversation,
    CreateTicket,
    Intervention,
    Reference,
    Reply,
    Target,
    TicketView,
)


router = APIRouter(tags=["Поддержка"], responses=response_spec(401, 403, 404, 409, 422))


@router.post("/support/tickets", operation_id="createTicket", status_code=201)
async def create_ticket(
    actor: AccountDep, key: CommandKey, service: SupportDep, body: CreateTicket
) -> Reference:
    return Reference(
        id=await service.create(actor.id, key, body.subject, body.text, body.request_id)
    )


@router.get("/support/tickets", operation_id="listTickets")
async def list_tickets(
    actor: AccountDep,
    service: SupportDep,
    staff: bool = False,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> list[TicketView]:
    return [
        TicketView.model_validate(row)
        for row in await service.list_tickets(actor.id, staff, offset, limit)
    ]


@router.get("/support/tickets/{ticket_id}", operation_id="getTicket")
async def get_ticket(ticket_id: UUID, actor: AccountDep, service: SupportDep) -> Conversation:
    return Conversation.model_validate(await service.get_ticket(actor.id, ticket_id))


@router.post("/support/tickets/{ticket_id}/messages", operation_id="replyTicket")
async def reply_ticket(
    ticket_id: UUID, actor: AccountDep, service: SupportDep, key: CommandKey, body: Reply
) -> Reference:
    return Reference(id=await service.reply(actor.id, key, ticket_id, body.text, body.close))


@router.post("/admin/accounts/lookup", operation_id="findSupportAccount")
async def find_support_account(actor: AccountDep, service: SupportDep, body: Target) -> AccountView:
    return AccountView.model_validate(await service.lookup(actor.id, body.account))


@router.post("/admin/accounts/{account_id}/access", operation_id="manageAccount")
async def manage_account(
    account_id: UUID, actor: AccountDep, service: SupportDep, key: CommandKey, body: Intervention
) -> Reference:
    return Reference(id=await service.manage(actor.id, key, account_id, body.action))


@router.get("/admin/actions", operation_id="listStaffActions")
async def list_staff_actions(
    actor: AccountDep, service: SupportDep, offset: Offset = 0, limit: PageLimit = 50
) -> list[ActionView]:
    return [
        ActionView.model_validate(row) for row in await service.history(actor.id, offset, limit)
    ]
