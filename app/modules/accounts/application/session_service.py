"""Выдача и проверка сеансов без передачи открытого токена в хранилище."""

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from ..domain import REMEMBER_FOR, session_expiry, session_renewal
from .exceptions import OperationRejectedError
from .ports import SessionRecord, SessionRepository


@dataclass(frozen=True, slots=True)
class Session:
    account_id: UUID
    remember: bool
    token: str = field(repr=False)
    is_renewed: bool = False

    @property
    def max_age(self) -> int | None:
        return int(REMEMBER_FOR.total_seconds()) if self.remember else None


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(
    sessions: SessionRepository, account_id: UUID, now: datetime, *, remember: bool
) -> Session:
    token = secrets.token_urlsafe(32)
    record = SessionRecord(account_id, remember, session_expiry(now, remember))

    sessions.add(token_digest(token), record)

    return Session(account_id, remember, token)


async def get_session(
    sessions: SessionRepository,
    token: str,
    now: datetime,
    *,
    active: bool,
    expected_account: UUID | None = None,
) -> Session:
    digest = token_digest(token)
    record = await sessions.find(digest, for_update=active)

    if record is None:
        raise OperationRejectedError("session_required")

    if expected_account is not None and record.account_id != expected_account:
        raise OperationRejectedError("account_changed")

    expires_at = session_renewal(now, record.expires_at, active=active, remember=record.remember)

    if expires_at is not None:
        await sessions.renew(digest, expires_at)

    return Session(record.account_id, record.remember, token, is_renewed=expires_at is not None)
