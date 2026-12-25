"""Маршруты карточек учеников репетитора."""

from uuid import UUID

from fastapi import APIRouter

from app.api.errors import response_spec
from app.api.parameters import CommandKey, Offset, PageLimit
from app.modules.accounts import TutorDep

from .dependencies import StudentDep
from .schemas import (
    StudentChange,
    StudentChangePreview,
    StudentInput,
    StudentInterval,
    StudentItem,
    StudentReference,
    StudentUpdate,
    StudentView,
)


router = APIRouter(prefix="/students", tags=["Ученики"])


@router.post(
    "",
    operation_id="createStudent",
    status_code=201,
    responses=response_spec(401, 403, 409, 422),
    summary="Добавить ученика",
)
async def create_student(
    body: StudentInput, key: CommandKey, tutor: TutorDep, service: StudentDep
) -> StudentView:
    return StudentView.model_validate(await service.create_student(tutor.id, key, body.command()))


@router.get(
    "",
    operation_id="listStudents",
    responses=response_spec(401, 403, 409, 422),
    summary="Открыть список учеников",
)
async def list_students(
    tutor: TutorDep,
    service: StudentDep,
    offset: Offset = 0,
    limit: PageLimit = 50,
    archived: bool = False,
) -> list[StudentItem]:
    rows = await service.list_students(tutor.id, offset, limit, archived)

    return [StudentItem.model_validate(row) for row in rows]


@router.get(
    "/{student_id}",
    operation_id="getStudent",
    responses=response_spec(401, 403, 404, 409, 422),
    summary="Открыть карточку ученика",
)
async def get_student(student_id: UUID, tutor: TutorDep, service: StudentDep) -> StudentView:
    return StudentView.model_validate(await service.get_student(tutor.id, student_id))


@router.patch(
    "/{student_id}",
    operation_id="updateStudent",
    responses=response_spec(401, 403, 404, 409, 422),
    summary="Сохранить изменённые поля карточки",
)
async def update_student(
    student_id: UUID, body: StudentUpdate, tutor: TutorDep, key: CommandKey, service: StudentDep
) -> StudentView:
    card = await service.update_student(tutor.id, student_id, key, body.command())

    return StudentView.model_validate(card)


@router.get(
    "/{student_id}/preview",
    operation_id="previewStudentChange",
    responses=response_spec(401, 403, 404, 409, 422),
    summary="Проверить последствия архивирования, возврата или удаления",
)
async def preview_student_change(
    student_id: UUID, tutor: TutorDep, service: StudentDep
) -> StudentChangePreview:
    preview = await service.preview_student_change(tutor.id, student_id)

    return StudentChangePreview(
        token=preview.token,
        can_delete=preview.can_delete,
        upcoming=[StudentInterval(starts_at=a, ends_at=b) for a, b in preview.upcoming],
        weekdays=preview.weekdays,
        payments=preview.payments,
        conflicts=[StudentInterval(starts_at=a, ends_at=b) for a, b in preview.conflicts],
    )


@router.post(
    "/{student_id}/status",
    operation_id="changeStudentStatus",
    responses=response_spec(401, 403, 404, 409, 422),
    summary="Отправить в архив, вернуть или удалить пустую карточку",
)
async def change_student_status(
    student_id: UUID, body: StudentChange, tutor: TutorDep, key: CommandKey, service: StudentDep
) -> StudentReference:
    result = await service.change_student_status(
        tutor.id, student_id, key, body.action, body.token, body.with_schedule
    )

    return StudentReference(id=result)
