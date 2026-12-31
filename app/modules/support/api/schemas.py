"""Внешний контракт переписки и ограниченного поиска учётных записей."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints


type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateTicket(Input):
    subject: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    text: Text
    request_id: UUID | None = None


class Reply(Input):
    text: Text
    close: bool = False


class Target(Input):
    account: UUID | EmailStr


class Intervention(Input):
    action: Literal["block", "unblock", "revoke_sessions"]


class Record(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Reference(Record):
    id: UUID


class MessageView(Record):
    text: str
    staff: bool
    created_at: datetime


class TicketView(Reference):
    subject: str
    status: str
    updated_at: datetime
    owner: UUID
    request_id: UUID | None


class Conversation(TicketView):
    messages: list[MessageView]


class AccountView(Reference):
    email: str
    role: str
    blocked: bool
    bytes_used: int


class ActionView(Record):
    actor: UUID
    target: UUID
    kind: str
    occurred_at: datetime
