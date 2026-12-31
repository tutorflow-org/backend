"""Лента текущего кабинета."""

from typing import Annotated, cast

from fastapi import Depends, Request

from ..application import NotificationService


async def service(request: Request) -> NotificationService:
    return cast(NotificationService, request.app.state.notifications)


InboxDep = Annotated[NotificationService, Depends(service)]
