"""Заявка на регистрацию, повтор письма и подтверждение почты."""

from fastapi import APIRouter, Depends, Request, Response

from app.api.errors import response_spec
from app.api.parameters import CommandKey

from .dependencies import RegistrationDep, check_budget, set_cookie
from .schemas import (
    ConfirmRegistration,
    RegisterTutor,
    RegistrationReference,
    RegistrationView,
    SessionView,
)


router = APIRouter(prefix="/registrations", tags=["Регистрация"])


@router.post(
    "",
    operation_id="startRegistration",
    responses=response_spec(403, 409, 422, 429, 503),
    dependencies=[Depends(check_budget)],
    description="При потере ответа повторите запрос с прежним ключом в течение суток.",
    status_code=202,
    summary="Зарегистрировать репетитора",
)
async def start_registration(
    body: RegisterTutor, service: RegistrationDep, key: CommandKey
) -> RegistrationView:
    receipt = await service.start(body.command(), key=key)

    return RegistrationView.model_validate(receipt)


@router.post(
    "/resend",
    operation_id="resendRegistrationCode",
    responses=response_spec(403, 409, 422, 429, 503),
    dependencies=[Depends(check_budget)],
    description="При потере ответа повторите запрос с прежним ключом в течение суток.",
    status_code=202,
    summary="Получить новое письмо",
)
async def resend_registration_code(
    body: RegistrationReference, service: RegistrationDep, key: CommandKey
) -> RegistrationView:
    receipt = await service.resend(body.registration_id, key=key)

    return RegistrationView.model_validate(receipt)


@router.post(
    "/confirm",
    operation_id="confirmRegistration",
    responses=response_spec(403, 409, 422, 429),
    dependencies=[Depends(check_budget)],
    description="При потере ответа повторите запрос с прежним ключом в течение суток.",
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
