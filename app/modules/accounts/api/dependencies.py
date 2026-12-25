"""Подключение сценариев аккаунта и защищённой cookie браузера."""

from typing import Annotated, cast

from fastapi import Depends, Request, Response
from fastapi.security import APIKeyCookie

from ..application import (
    AccessService,
    OperationRejectedError,
    ProfileService,
    RegistrationService,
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
ProfileDep = Annotated[ProfileService, Depends(profile_service)]
TokenDep = Annotated[str, Depends(session_token)]
