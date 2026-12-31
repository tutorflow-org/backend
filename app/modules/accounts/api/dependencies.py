"""Подключение сценариев аккаунта и защищённой cookie браузера."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import partial
from typing import Annotated, cast
from uuid import UUID

from fastapi import Depends, Header, Request, Response
from fastapi.security import APIKeyCookie

from ..application import (
    AccessService,
    OperationRejectedError,
    Owner,
    ProfileService,
    RegistrationService,
    SecurityService,
    Session,
)


COOKIE_NAME = "session"
session_cookie = APIKeyCookie(name=COOKIE_NAME, auto_error=False, scheme_name="SessionCookie")


async def check_budget(request: Request) -> None:
    host = request.client.host if request.client else "unknown"
    delay = await request.app.state.budget.retry_after(host)

    if delay is not None:
        raise OperationRejectedError("retry_later", retry_after=delay)


async def registration_service(request: Request) -> RegistrationService:
    return cast(RegistrationService, request.app.state.accounts.registration)


async def access_service(request: Request) -> AccessService:
    return cast(AccessService, request.app.state.accounts.access)


async def security_service(request: Request) -> SecurityService:
    return cast(SecurityService, request.app.state.accounts.security)


async def profile_service(request: Request) -> ProfileService:
    return cast(ProfileService, request.app.state.accounts.profile)


async def session_token(token: Annotated[str | None, Depends(session_cookie)]) -> str:
    if not token:
        raise OperationRejectedError("session_required")

    return token


def set_cookie(request: Request, response: Response, session: Session) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=session.token,
        httponly=True,
        secure=request.app.state.settings.secure_cookies,
        samesite="strict",
        path="/",
        max_age=session.max_age,
    )


RegistrationDep = Annotated[RegistrationService, Depends(registration_service)]
AccessDep = Annotated[AccessService, Depends(access_service)]
SecurityDep = Annotated[SecurityService, Depends(security_service)]
ProfileDep = Annotated[ProfileService, Depends(profile_service)]
TokenDep = Annotated[str, Depends(session_token)]
ExpectedAccount = Annotated[UUID, Header(alias="X-Expected-Account")]
ActivityHeader = Annotated[bool, Header(alias="X-User-Activity")]


async def optional_account(
    service: ProfileDep,
    token: Annotated[str | None, Depends(session_cookie)],
    expected_account: Annotated[UUID | None, Header(alias="X-Expected-Account")] = None,
) -> UUID | None:
    if expected_account is None:
        return None

    if not token:
        raise OperationRejectedError("session_required")

    result = await service.get_my_profile(token, active=False, expected_account=expected_account)

    return result.id


OptionalAccountDep = Annotated[UUID | None, Depends(optional_account)]


async def current_owner(token: TokenDep, expected_account: ExpectedAccount) -> Owner:
    return Owner(expected_account, token)


OwnerDep = Annotated[Owner, Depends(current_owner)]


@dataclass(frozen=True, slots=True)
class CurrentAccount:
    id: UUID
    timezone: str | None


async def current_account(
    role: str | None,
    service: ProfileDep,
    token: TokenDep,
    request: Request,
    response: Response,
    expected_account: ExpectedAccount,
    active: ActivityHeader = False,
) -> CurrentAccount:
    result = await service.get_my_profile(
        token,
        active=active or request.method not in {"GET", "HEAD"},
        required_role=role,
        expected_account=expected_account,
    )

    if result.session.is_renewed:
        set_cookie(request, response, result.session)

    return CurrentAccount(result.id, result.timezone)


AccountDep = Annotated[CurrentAccount, Depends(partial(current_account, None))]
TutorDep = Annotated[CurrentAccount, Depends(partial(current_account, "tutor"))]
StudentDep = Annotated[CurrentAccount, Depends(partial(current_account, "student"))]


def clear_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        httponly=True,
        secure=request.app.state.settings.secure_cookies,
        samesite="strict",
    )


async def read_photo(request: Request, service: ProfileDep) -> AsyncIterator[bytes]:
    async with service.upload_slots:
        data = bytearray()

        async for chunk in request.stream():
            service.check_photo_size(len(data) + len(chunk))
            data.extend(chunk)

        body = bytes(data)

        del data
        yield body


PhotoBody = Annotated[bytes, Depends(read_photo)]
