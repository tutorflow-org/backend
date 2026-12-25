"""Заявка на регистрацию, повтор письма и подтверждение почты."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import UUID4

from app.api.errors import response_spec

from .dependencies import RegistrationDep, check_budget, set_cookie
from .schemas import (
    ConfirmRegistration,
    RegisterTutor,
    RegistrationReference,
    RegistrationView,
    SessionView,
)


type CommandKey = Annotated[
    UUID4,
    Header(
        alias="Idempotency-Key",
        description="Новый UUIDv4 для каждого действия. При повторе запроса используйте прежний ключ в течение суток.",
    ),
]

router = APIRouter(prefix="/registrations", tags=["Регистрация"])


@router.post(
    "",
    operation_id="startRegistration",
    responses=response_spec(403, 409, 422, 429, 503),
    dependencies=[Depends(check_budget)],
    status_code=202,
    summary="Зарегистрировать репетитора",
)
async def start_registration(
    body: RegisterTutor, service: RegistrationDep, key: CommandKey
) -> RegistrationView:
    receipt = await service.start(body.command(), key=key)

    return RegistrationView.model_validate(receipt, from_attributes=True)


@router.post(
    "/resend",
    operation_id="resendRegistrationCode",
    responses=response_spec(403, 409, 422, 429, 503),
    dependencies=[Depends(check_budget)],
    status_code=202,
    summary="Получить новое письмо",
)
async def resend_registration_code(
    body: RegistrationReference, service: RegistrationDep, key: CommandKey
) -> RegistrationView:
    receipt = await service.resend(body.registration_id, key=key)

    return RegistrationView.model_validate(receipt, from_attributes=True)


@router.post(
    "/confirm",
    operation_id="confirmRegistration",
    responses=response_spec(403, 409, 422, 429),
    dependencies=[Depends(check_budget)],
    status_code=201,
    summary="Подтвердить почту и войти",
)
async def confirm_registration(
    body: ConfirmRegistration,
    service: RegistrationDep,
    request: Request,
    response: Response,
    key: CommandKey,
) -> SessionView:
    session = await service.confirm(body.registration_id, body.code, key=key)

    set_cookie(request, response, session)

    return SessionView(account_id=session.account_id, remember=session.remember)
