"""Запросы восстановления и настройки безопасности владельца аккаунта."""

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response

from app.api.errors import response_spec

from .dependencies import OwnerDep, SecurityDep, check_budget, clear_cookie
from .schemas import (
    ChangePassword,
    CloseAccount,
    ConfirmEmailChange,
    ConfirmPasswordReset,
    SecurityCodeSent,
    SecurityEmail,
    SecurityMessage,
    StartEmailChange,
)


router = APIRouter(tags=["Безопасность"], dependencies=[Depends(check_budget)])
owner_errors = response_spec(401, 403, 409, 422, 429)


@router.post(
    "/password-resets",
    operation_id="startPasswordReset",
    responses=response_spec(403, 422, 429),
    status_code=202,
    summary="Запросить код восстановления пароля",
)
async def start_password_reset(
    body: SecurityEmail, service: SecurityDep, tasks: BackgroundTasks
) -> SecurityCodeSent:
    queued = await service.start_reset(body.email)

    tasks.add_task(service.delivery.send_pending, queued)

    return SecurityCodeSent(
        message="Если аккаунт с этой почтой существует, мы отправим письмо.",
        retry_after=service.retry_after,
    )


@router.post(
    "/password-resets/confirm",
    operation_id="confirmPasswordReset",
    responses=response_spec(403, 422, 429),
    summary="Установить новый пароль и завершить все сеансы",
)
async def confirm_password_reset(
    body: ConfirmPasswordReset, service: SecurityDep
) -> SecurityMessage:
    await service.confirm_reset(body.email, body.code, body.command())

    return SecurityMessage(message="Пароль изменён. Войдите с новым паролем.")


@router.post(
    "/me/password",
    operation_id="changePassword",
    responses=owner_errors,
    summary="Изменить пароль с сохранением текущего сеанса",
)
async def change_password(
    body: ChangePassword, owner: OwnerDep, service: SecurityDep
) -> SecurityMessage:
    await service.change_password(owner, body.current_password.get_secret_value(), body.command())

    return SecurityMessage(message="Пароль изменён. Остальные сеансы завершены.")


@router.post(
    "/me/email-changes",
    operation_id="startEmailChange",
    responses=response_spec(401, 403, 409, 422, 429, 503),
    status_code=202,
    summary="Подтвердить пароль и отправить код на новую почту",
)
async def start_email_change(
    body: StartEmailChange, owner: OwnerDep, service: SecurityDep
) -> SecurityCodeSent:
    await service.start_email_change(owner, body.email, body.current_password.get_secret_value())

    return SecurityCodeSent(
        message="Код отправлен. Пока действует прежняя почта.", retry_after=service.retry_after
    )


@router.post(
    "/me/email-changes/resend",
    operation_id="resendEmailChangeCode",
    responses=response_spec(401, 403, 409, 422, 429, 503),
    status_code=202,
    summary="Повторно отправить код на новую почту",
)
async def resend_email_change_code(
    body: SecurityEmail, owner: OwnerDep, service: SecurityDep
) -> SecurityCodeSent:
    await service.start_email_change(owner, body.email)

    return SecurityCodeSent(message="Новый код отправлен.", retry_after=service.retry_after)


@router.post(
    "/me/email-changes/cancel",
    operation_id="cancelEmailChange",
    responses=owner_errors,
    summary="Отменить неподтверждённую смену почты",
)
async def cancel_email_change(
    body: SecurityEmail, owner: OwnerDep, service: SecurityDep
) -> SecurityMessage:
    await service.cancel_email_change(owner, body.email)

    return SecurityMessage(message="Изменение отменено. Действует прежняя почта.")


@router.post(
    "/me/email-changes/confirm",
    operation_id="confirmEmailChange",
    responses=owner_errors,
    summary="Сменить почту и завершить остальные сеансы",
)
async def confirm_email_change(
    body: ConfirmEmailChange, owner: OwnerDep, service: SecurityDep
) -> SecurityMessage:
    await service.confirm_email_change(owner, body.email, body.code)

    return SecurityMessage(message="Почта для входа изменена. Остальные сеансы завершены.")


@router.post("/me/close", operation_id="closeAccount", responses=owner_errors)
async def close_account(
    request: Request, body: CloseAccount, owner: OwnerDep, service: SecurityDep, response: Response
) -> SecurityMessage:
    await service.close_account(owner, body.current_password.get_secret_value())
    clear_cookie(request, response)

    return SecurityMessage(
        message="Доступ закрыт. Ваша учётная запись удалена. Очистка копий файлов выполняется отдельно."
    )
