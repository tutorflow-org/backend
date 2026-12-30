"""Вход и выход с повторной проверкой данных перед записью сеанса."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from ..domain import LoginAttempts
from .exceptions import OperationRejectedError, use_case
from .ports import AccountRepository, AttemptRecord, PasswordHasher, TransactionFactory
from .session_service import Session, create_session, token_digest


@dataclass(frozen=True, slots=True)
class Login:
    email: str
    password: str = field(repr=False)
    remember: bool = False


async def get_attempts(accounts: AccountRepository, email: str) -> LoginAttempts:
    row = await accounts.find_attempts(email)

    return LoginAttempts(row.count, row.blocked_until) if row else LoginAttempts()


@dataclass(frozen=True, slots=True)
class AccessService:
    transaction: TransactionFactory
    passwords: PasswordHasher
    dummy_hash: str = field(repr=False)
    now: Callable[[], datetime]

    async def get_action_result(self, tutor_id: UUID, key: UUID) -> tuple[str, UUID]:
        async with self.transaction() as tx:
            result = await tx.accounts.find_action(tutor_id, key)

            if result is None:
                raise OperationRejectedError("not_found")

            return result

    @use_case
    async def login(self, data: Login) -> Session:
        email = data.email.casefold()

        async with self.transaction() as tx:
            attempts = await get_attempts(tx.accounts, email)

            attempts.check(self.now())

            credentials = await tx.accounts.find_credentials(email)

        stored = credentials.password_hash if credentials else self.dummy_hash
        valid = await self.passwords.matches(stored, data.password)

        async with self.transaction() as tx:
            await tx.accounts.lock_email(email)

            now = self.now()
            attempts = await get_attempts(tx.accounts, email)

            attempts.check(now)

            if (
                valid
                and credentials
                and not credentials.blocked
                and credentials == await tx.accounts.find_credentials(email)
            ):
                session = create_session(
                    tx.sessions, credentials.account_id, now, remember=data.remember
                )

                await tx.accounts.clear_attempts(email)
                await tx.commit()

                return session

            failed = attempts.failed(now)

            await tx.accounts.save_attempts(
                email, AttemptRecord(failed.count, failed.blocked_until)
            )
            await tx.commit()

        failed.check(now)

        raise OperationRejectedError("invalid_credentials")

    async def logout(self, token: str, *, expected_account: UUID) -> None:
        async with self.transaction() as tx:
            digest = token_digest(token)
            session = await tx.sessions.find(digest, for_update=True)

            if session is not None and session.account_id != expected_account:
                raise OperationRejectedError("account_changed")

            await tx.sessions.delete(digest)
            await tx.commit()
