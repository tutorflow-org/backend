"""Организация заявки, доставки кода и создания аккаунта с сеансом."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import UUID, uuid4, uuid7

from ..domain import (
    Verification,
    WrongCodeError,
    registration_password,
    registration_role,
    validate_password,
)
from .delivery_service import DeliveryService, stage_delivery
from .exceptions import OperationRejectedError, use_case
from .ports import (
    PasswordHasher,
    RegistrationCodes,
    RegistrationRecord,
    RegistrationRepository,
    TransactionFactory,
    UnitOfWork,
)
from .registration_commands import RegistrationCommand, RegistrationReceipt
from .session_service import Session, create_session


@dataclass(frozen=True, slots=True)
class StartRegistration:
    email: str = field(repr=False)
    password: str = field(repr=False)
    confirmation: str = field(repr=False)
    invitation_token: str | None = field(default=None, repr=False)


async def _get_request(
    registrations: RegistrationRepository, registration_id: UUID
) -> RegistrationRecord:
    request = await registrations.find_for_update(registration_id)

    if request is None:
        raise OperationRejectedError("registration_ended")

    return request


async def _check_resend(tx: UnitOfWork, request: RegistrationRecord, now: datetime) -> None:
    verification = Verification(request.sent_at, request.failures)

    verification.check_resend(now, pending_until=request.retry_at)

    if request.pending_id:
        await tx.registrations.finish_command(request.pending_id, "registration_ended", None)


@dataclass(frozen=True, slots=True)
class RegistrationService:
    transaction: TransactionFactory
    passwords: PasswordHasher
    codes: RegistrationCodes
    delivery: DeliveryService
    now: Callable[[], datetime]
    is_blocked: Callable[[str], bool] = field(repr=False)

    @use_case
    async def start(self, data: StartRegistration, *, key: UUID) -> RegistrationReceipt:
        validate_password(data.password, data.confirmation, blocked=self.is_blocked(data.password))

        email = data.email.casefold()
        token = data.invitation_token
        invitation = () if token is None else (token,)
        command = RegistrationCommand.create(
            self.codes, key, "start", email, data.password, *invitation
        )
        hashed = await self.passwords.hash(data.password)

        async with self.transaction() as tx:
            if receipt := await command.replay(tx, self.now()):
                return receipt

            await tx.accounts.lock_email(email)

            valid = (
                await tx.registrations.invitation_is_valid(token, self.now())
                if token is not None
                else None
            )
            role = registration_role(invitation_valid=valid)

            previous = await tx.registrations.find_for_email(email)

            if previous:
                await _check_resend(tx, previous, self.now())

            existing = await tx.accounts.find_credentials(email)
            target = uuid4()
            current = previous or RegistrationRecord(target, email, None)
            request = stage_delivery(
                current,
                target,
                None if existing else hashed,
                self.now(),
                role=role,
            )

            if previous:
                await tx.registrations.save(request)
            else:
                tx.registrations.add(request)

            command.remember(tx, target, self.now(), "pending", request.pending_id)
            await tx.commit()

        await self.delivery.deliver(request)

        return RegistrationReceipt(target)

    @use_case
    async def resend(self, registration_id: UUID, *, key: UUID) -> RegistrationReceipt:
        command = RegistrationCommand.create(self.codes, key, "resend", str(registration_id))

        async with self.transaction() as tx:
            if receipt := await command.replay(tx, self.now()):
                return receipt

            current = await _get_request(tx.registrations, registration_id)

            await _check_resend(tx, current, self.now())

            if current.sent_at is None:
                raise OperationRejectedError("registration_ended")

            request = stage_delivery(current, current.id, current.password_hash, self.now())

            await tx.registrations.save(request)
            command.remember(tx, current.id, self.now(), "pending", request.pending_id)
            await tx.commit()

        await self.delivery.deliver(request)

        return RegistrationReceipt(request.id)

    @use_case
    async def confirm(self, registration_id: UUID, code: str, *, key: UUID) -> Session:
        command = RegistrationCommand.create(self.codes, key, "confirm", str(registration_id), code)

        async with self.transaction() as tx:
            await command.replay(tx, self.now())

            request = await _get_request(tx.registrations, registration_id)
            now = self.now()
            verification = Verification(request.sent_at, request.failures)

            try:
                verification.check_code(now, matches=self.codes.matches(request.code_id, code))
            except WrongCodeError as error:
                await tx.registrations.save(replace(request, failures=error.failures))
                command.remember(tx, registration_id, now, error.reason)
                await tx.commit()

                raise

            existing = await tx.accounts.find_credentials(request.email)
            password = registration_password(
                request.password_hash, account_exists=existing is not None
            )
            account_id = uuid7()

            await tx.accounts.create_account(account_id, request.email, password, role=request.role)

            if request.pending_id:
                await tx.registrations.finish_command(
                    request.pending_id, "registration_ended", None
                )

            await tx.registrations.complete(registration_id)
            command.remember(tx, registration_id, now, "registration_completed")
            await tx.registrations.delete(registration_id)

            session = create_session(tx.sessions, account_id, now, remember=True)

            await tx.commit()

            return session
