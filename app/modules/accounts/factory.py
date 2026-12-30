"""Подключение адаптеров к сервисам аккаунта."""

import secrets
from asyncio import to_thread
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .application import (
    AccessService,
    DeliveryService,
    MaintenanceService,
    ProfileService,
    RegistrationService,
    SecurityDelivery,
    SecurityService,
)
from .application.ports import Mailbox
from .infrastructure import (
    Argon2Passwords,
    HmacRegistrationCodes,
    PasswordBlocklist,
    PhotoWorker,
    open_transaction,
)


@dataclass(frozen=True, slots=True)
class Accounts:
    registration: RegistrationService
    maintenance: MaintenanceService
    access: AccessService
    profile: ProfileService
    security: SecurityService


async def create_accounts(
    sessions: async_sessionmaker[AsyncSession],
    *,
    code_secret: str,
    password_workers: int,
    resources: AsyncExitStack,
    blocklist_file: Path | None = None,
    blocklist_sha256: str | None = None,
    mailbox: Mailbox,
    now: Callable[[], datetime],
    on_close: Callable[[AsyncSession, UUID, datetime], Awaitable[None]] | None = None,
    validate_invitation: Callable[[AsyncSession, str, datetime], Awaitable[bool]] | None = None,
) -> Accounts:
    transaction = partial(
        open_transaction, sessions, validate_invitation=validate_invitation, on_close=on_close
    )
    passwords = Argon2Passwords(password_workers)

    resources.push_async_callback(passwords.aclose)

    photos = PhotoWorker()

    resources.push_async_callback(photos.aclose)

    codes = HmacRegistrationCodes(code_secret)
    dummy_hash = await passwords.hash(secrets.token_urlsafe(32))

    blocked = await to_thread(PasswordBlocklist.load, blocklist_file, blocklist_sha256)
    security_mail = SecurityDelivery(transaction, codes, mailbox, now)
    delivery = DeliveryService(transaction, codes, mailbox, now, security_mail.resume_pending)

    return Accounts(
        registration=RegistrationService(
            transaction, passwords, codes, delivery, now, blocked.contains
        ),
        maintenance=MaintenanceService(transaction, now),
        access=AccessService(transaction, passwords, dummy_hash, now),
        profile=ProfileService(transaction, now, photos),
        security=SecurityService(transaction, passwords, security_mail, now, blocked.contains),
    )
