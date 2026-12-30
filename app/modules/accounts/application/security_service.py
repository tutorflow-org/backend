"""Восстановление пароля и подтверждённые владельцем изменения доступа."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import UUID, uuid4

from ..domain import RESEND_DELAY, Verification, WrongCodeError, validate_password
from .access_service import get_attempts
from .exceptions import OperationRejectedError, use_case
from .ports import (
    AttemptRecord,
    Credentials,
    PasswordHasher,
    SecurityMailRecord,
    TransactionFactory,
    UnitOfWork,
)
from .security_delivery import SecurityDelivery, queue_mail
from .session_service import get_session, token_digest


@dataclass(frozen=True, slots=True)
class Owner:
    id: UUID
    token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class NewPassword:
    password: str = field(repr=False)
    confirmation: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class SecurityService:
    transaction: TransactionFactory
    passwords: PasswordHasher
    delivery: SecurityDelivery
    now: Callable[[], datetime]
    is_blocked: Callable[[str], bool] = field(repr=False)
    retry_after: int = int(RESEND_DELAY.total_seconds())

    async def _get_email(self, tx: UnitOfWork, owner: Owner) -> str:
        await get_session(
            tx.sessions, owner.token, self.now(), active=False, expected_account=owner.id
        )

        email = await tx.accounts.find_email(owner.id)

        if not email:
            raise OperationRejectedError("session_required")

        return email

    async def _verify_password(self, owner: Owner, password: str) -> tuple[str, Credentials]:
        async with self.transaction() as tx:
            email = await self._get_email(tx, owner)
            attempts = await get_attempts(tx.accounts, email)

            attempts.check(self.now())

            credentials = await tx.accounts.find_credentials(email)

        if not credentials or credentials.account_id != owner.id:
            raise OperationRejectedError("account_changed")

        if await self.passwords.matches(credentials.password_hash, password):
            return email, credentials

        async with self.transaction() as tx:
            await tx.accounts.lock_email(email)

            if (
                await self._get_email(tx, owner) != email
                or await tx.accounts.find_credentials(email) != credentials
            ):
                raise OperationRejectedError("wrong_password")

            attempts = await get_attempts(tx.accounts, email)
            now = self.now()

            attempts.check(now)

            failed = attempts.failed(now)

            await tx.accounts.save_attempts(
                email, AttemptRecord(failed.count, failed.blocked_until)
            )
            await tx.commit()

        failed.check(now)

        raise OperationRejectedError("wrong_password")

    async def _lock_owner(
        self,
        tx: UnitOfWork,
        owner: Owner,
        *,
        target: str | None = None,
        verified: tuple[str, Credentials] | None = None,
    ) -> str:
        email = await self._get_email(tx, owner)

        for address in sorted({email, target or email}):
            await tx.accounts.lock_email(address)

        await get_session(
            tx.sessions, owner.token, self.now(), active=True, expected_account=owner.id
        )

        if await tx.accounts.find_email(owner.id) != email:
            raise OperationRejectedError("account_changed")

        if verified:
            if verified != (email, await tx.accounts.find_credentials(email)):
                raise OperationRejectedError("wrong_password")

            attempts = await get_attempts(tx.accounts, email)

            attempts.check(self.now())
            await tx.accounts.clear_attempts(email)

        return email

    def _validate_password(self, data: NewPassword) -> None:
        validate_password(data.password, data.confirmation, blocked=self.is_blocked(data.password))

    async def _check_code(
        self, tx: UnitOfWork, request: SecurityMailRecord | None, code: str
    ) -> None:
        if not request or not request.sent_at or not request.code_id:
            raise OperationRejectedError("invalid_code")

        matches = (
            self.delivery.codes.matches(request.code_id, code) and request.account_id is not None
        )

        try:
            Verification(request.sent_at, request.failures).check_code(self.now(), matches=matches)
        except WrongCodeError as error:
            await tx.security.save(replace(request, failures=error.failures))
            await tx.commit()

            raise

    async def _finish(
        self, tx: UnitOfWork, account_id: UUID, email: str, kind: str
    ) -> SecurityMailRecord:
        notice = queue_mail(SecurityMailRecord(uuid4(), kind, email, account_id), self.now())

        await tx.security.invalidate(account_id)
        await tx.accounts.clear_attempts(email)
        await tx.security.save(notice)
        await tx.commit()

        return notice

    @use_case
    async def start_reset(self, email: str) -> SecurityMailRecord:
        email = email.casefold()

        async with self.transaction() as tx:
            await tx.accounts.lock_email(email)

            existing = await tx.security.find_code("reset", email)
            credentials = await tx.accounts.find_credentials(email)
            account_id = credentials.account_id if credentials else None

            if existing:
                Verification(existing.sent_at, existing.failures).check_resend(
                    self.now(), pending_until=existing.retry_at
                )

            request = existing or SecurityMailRecord(uuid4(), "reset", email, account_id)

            if request.account_id != account_id:
                request = SecurityMailRecord(request.id, "reset", email, account_id)

            queued = queue_mail(request, self.now())

            await tx.security.save(queued)
            await tx.commit()

            return queued

    @use_case
    async def confirm_reset(self, email: str, code: str, data: NewPassword) -> None:
        email = email.casefold()

        self._validate_password(data)

        async with self.transaction() as tx:
            request = await tx.security.find_code("reset", email)

            await self._check_code(tx, request, code)

        hashed = await self.passwords.hash(data.password)

        async with self.transaction() as tx:
            await tx.accounts.lock_email(email)

            current = await tx.security.find_code("reset", email)
            credentials = await tx.accounts.find_credentials(email)

            if (
                not request
                or not current
                or current.code_id != request.code_id
                or not credentials
                or credentials.account_id != current.account_id
            ):
                raise OperationRejectedError("invalid_code")

            await self._check_code(tx, current, code)
            await tx.sessions.revoke_sessions(credentials.account_id, None)
            await tx.accounts.save_password(credentials.account_id, hashed)

            notice = await self._finish(tx, credentials.account_id, email, "password_changed")

        await self.delivery.send_pending(notice)

    @use_case
    async def change_password(self, owner: Owner, current: str, data: NewPassword) -> None:
        self._validate_password(data)

        verified = await self._verify_password(owner, current)
        hashed = await self.passwords.hash(data.password)

        async with self.transaction() as tx:
            email = await self._lock_owner(tx, owner, verified=verified)

            await tx.sessions.revoke_sessions(owner.id, token_digest(owner.token))
            await tx.accounts.save_password(owner.id, hashed)

            notice = await self._finish(tx, owner.id, email, "password_changed")

        await self.delivery.send_pending(notice)

    async def _get_email_change(
        self, tx: UnitOfWork, owner: Owner, target: str
    ) -> SecurityMailRecord:
        entry = await tx.security.find_code("email", target)

        if (
            not entry
            or entry.account_id != owner.id
            or entry.session_digest != token_digest(owner.token)
        ):
            raise OperationRejectedError("invalid_code")

        return entry

    @use_case
    async def start_email_change(
        self, owner: Owner, target: str, current: str | None = None
    ) -> None:
        target = target.casefold()
        verified = await self._verify_password(owner, current) if current is not None else None

        async with self.transaction() as tx:
            await self._lock_owner(tx, owner, target=target, verified=verified)

            if await tx.accounts.find_credentials(target):
                raise OperationRejectedError("email_unavailable")

            existing = (
                await tx.security.find_code("email", target)
                if verified
                else await self._get_email_change(tx, owner, target)
            )

            if existing:
                Verification(existing.sent_at, existing.failures).check_resend(
                    self.now(), pending_until=existing.retry_at
                )

            digest = token_digest(owner.token)

            if not existing or existing.account_id != owner.id or existing.session_digest != digest:
                existing = SecurityMailRecord(
                    existing.id if existing else uuid4(), "email", target, owner.id, digest
                )

            request = queue_mail(existing, self.now())

            await tx.security.invalidate(owner.id, except_email=target)
            await tx.security.save(request)
            await tx.commit()

        await self.delivery.deliver(request)

    @use_case
    async def confirm_email_change(self, owner: Owner, target: str, code: str) -> None:
        target = target.casefold()

        async with self.transaction() as tx:
            email = await self._lock_owner(tx, owner, target=target)
            request = await self._get_email_change(tx, owner, target)

            await self._check_code(tx, request, code)
            await tx.registrations.find_for_email(target)

            if await tx.accounts.find_credentials(target):
                raise OperationRejectedError("email_unavailable")

            await tx.sessions.revoke_sessions(owner.id, token_digest(owner.token))
            await tx.accounts.save_email(owner.id, target)
            await tx.accounts.clear_attempts(target)

            notice = await self._finish(tx, owner.id, email, "email_changed")

        await self.delivery.send_pending(notice)

    @use_case
    async def cancel_email_change(self, owner: Owner, target: str) -> None:
        target = target.casefold()

        async with self.transaction() as tx:
            await self._lock_owner(tx, owner, target=target)

            request = await self._get_email_change(tx, owner, target)

            await tx.security.save(
                SecurityMailRecord(request.id, "email", target, None, sent_at=request.sent_at)
            )
            await tx.commit()

    @use_case
    async def close_account(self, owner: Owner, current: str) -> None:
        verified = await self._verify_password(owner, current)

        async with self.transaction() as tx:
            email = await self._lock_owner(tx, owner, verified=verified)

            await tx.accounts.close(owner.id, email, self.now())
            await tx.commit()
