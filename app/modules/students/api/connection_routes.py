"""Доступ к приглашению, привязке аккаунта и календарю ученика."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime

from app.api.errors import response_spec
from app.api.parameters import CommandKey
from app.modules.accounts import OptionalAccountDep, StudentDep, TutorDep

from .connection_schemas import (
    ConnectionChange,
    ConnectionView,
    InvitationInput,
    InvitationView,
    StudentCalendarView,
)
from .dependencies import ConnectionDep


router = APIRouter(tags=["Подключение ученика"])


@router.get(
    "/students/{student_id}/connection",
    operation_id="getStudentConnection",
    responses=response_spec(401, 403, 404, 409, 422),
    summary="Узнать статус подключения ученика",
)
async def get_student_connection(
    student_id: UUID, tutor: TutorDep, service: ConnectionDep
) -> ConnectionView:
    return ConnectionView.model_validate(await service.get_connection(tutor.id, student_id))


@router.post(
    "/students/{student_id}/connection",
    operation_id="changeStudentConnection",
    responses=response_spec(401, 403, 404, 409, 422),
    summary="Обновить приглашение или отключить профиль",
)
async def change_student_connection(
    student_id: UUID,
    body: ConnectionChange,
    tutor: TutorDep,
    key: CommandKey,
    service: ConnectionDep,
) -> ConnectionView:
    result = await service.change_connection(
        tutor.id, student_id, key, body.action, body.expected_id
    )

    return ConnectionView.model_validate(result)


@router.post(
    "/invitations/preview",
    operation_id="previewInvitation",
    openapi_extra={"security": [{}]},
    responses=response_spec(401, 403, 404, 409, 422),
    summary="Узнать имя пригласившего репетитора",
)
async def preview_invitation(
    body: InvitationInput, account: OptionalAccountDep, service: ConnectionDep
) -> InvitationView:
    result = await service.preview_invitation(body.token.get_secret_value(), account)

    return InvitationView.model_validate(result)


@router.post(
    "/invitations/accept",
    operation_id="acceptInvitation",
    responses=response_spec(401, 403, 404, 409, 422),
    summary="Подключиться к репетитору",
)
async def accept_invitation(
    body: InvitationInput, student: StudentDep, service: ConnectionDep
) -> InvitationView:
    result = await service.accept_invitation(body.token.get_secret_value(), student.id)

    return InvitationView.model_validate(result)


@router.get(
    "/student/calendar",
    operation_id="getStudentCalendar",
    responses=response_spec(401, 403, 409, 422),
    summary="Просмотреть доступные занятия у всех своих репетиторов",
)
async def get_student_calendar(
    start: AwareDatetime, end: AwareDatetime, student: StudentDep, service: ConnectionDep
) -> StudentCalendarView:
    return StudentCalendarView.model_validate(await service.get_calendar(student.id, start, end))
