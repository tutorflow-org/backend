"""Маршруты карточек учеников репетитора."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.commands import CommandKey
from app.api.errors import response_spec
from app.modules.accounts import TutorDep

from .dependencies import StudentDep
from .schemas import StudentInput, StudentItem, StudentView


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
    responses=response_spec(401, 403, 422),
    summary="Открыть список учеников",
)
async def list_students(
    tutor: TutorDep,
    service: StudentDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[StudentItem]:
    rows = await service.list_students(tutor.id, offset, limit)

    return [StudentItem.model_validate(row) for row in rows]


@router.get(
    "/{student_id}",
    operation_id="getStudent",
    responses=response_spec(401, 403, 404, 422),
    summary="Открыть карточку ученика",
)
async def get_student(student_id: UUID, tutor: TutorDep, service: StudentDep) -> StudentView:
    return StudentView.model_validate(await service.get_student(tutor.id, student_id))
