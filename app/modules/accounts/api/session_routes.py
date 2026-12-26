"""Вход и выход на текущем устройстве."""

from fastapi import APIRouter, Depends, Request, Response

from app.api.errors import response_spec

from .dependencies import (
    COOKIE_NAME,
    AccessDep,
    ExpectedAccount,
    check_budget,
    clear_cookie,
    set_cookie,
)
from .schemas import SessionView, SignIn


router = APIRouter(prefix="/sessions", tags=["Сеансы"])


@router.post(
    "",
    operation_id="login",
    responses=response_spec(401, 403, 422, 429),
    dependencies=[Depends(check_budget)],
    summary="Войти",
)
async def login(
    body: SignIn, service: AccessDep, request: Request, response: Response
) -> SessionView:
    session = await service.login(body.command())

    set_cookie(request, response, session)

    return SessionView(account_id=session.account_id, remember=session.remember)


@router.delete(
    "/current",
    operation_id="logout",
    responses=response_spec(403, 409, 422),
    status_code=204,
    summary="Завершить текущий сеанс",
)
async def logout(
    request: Request, response: Response, service: AccessDep, expected_account: ExpectedAccount
) -> None:
    token = request.cookies.get(COOKIE_NAME)

    if token:
        await service.logout(token, expected_account=expected_account)

    clear_cookie(request, response)
