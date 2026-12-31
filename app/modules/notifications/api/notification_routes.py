"""Уведомления и напоминания для обеих ролей."""

from uuid import UUID

from fastapi import APIRouter

from app.api.errors import response_spec
from app.api.parameters import Offset, PageLimit
from app.modules.accounts import AccountDep

from .dependencies import InboxDep
from .schemas import InboxView, ReminderSettings


router = APIRouter(tags=["Уведомления"], responses=response_spec(401, 403, 404, 409, 422))


@router.get("/notifications", operation_id="listNotifications")
async def list_notifications(
    account: AccountDep,
    service: InboxDep,
    unread: bool = False,
    offset: Offset = 0,
    limit: PageLimit = 50,
) -> InboxView:
    return InboxView.model_validate(
        await service.list_notifications(account.id, offset, limit, unread)
    )


@router.post("/notifications/read", operation_id="readAllNotifications", status_code=204)
async def read_all_notifications(account: AccountDep, service: InboxDep) -> None:
    await service.mark_read(account.id, None)


@router.post("/notifications/{notice_id}/read", operation_id="readNotification", status_code=204)
async def read_notification(account: AccountDep, service: InboxDep, notice_id: UUID) -> None:
    await service.mark_read(account.id, notice_id)


@router.get("/me/reminders", operation_id="getReminderSettings")
async def get_reminder_settings(account: AccountDep, service: InboxDep) -> ReminderSettings:
    return ReminderSettings.model_validate(await service.get_settings(account.id))


@router.put("/me/reminders", operation_id="updateReminderSettings", status_code=204)
async def update_reminder_settings(
    account: AccountDep, service: InboxDep, body: ReminderSettings
) -> None:
    await service.set_settings(account.id, body.command())
