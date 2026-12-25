"""Планирование, календарь и отметка проведения."""

from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime

from app.api.commands import CommandKey
from app.api.errors import response_spec
from app.modules.accounts import TutorDep

from ..application import LessonService
from .schemas import LessonInput, LessonResponse


async def lesson_service(request: Request) -> LessonService:
    return cast(LessonService, request.app.state.schedule)


Lessons = Annotated[LessonService, Depends(lesson_service)]
router = APIRouter(prefix="/lessons", tags=["Расписание"])


@router.post(
    "",
    operation_id="createLesson",
    summary="Запланировать занятие",
    status_code=201,
    responses=response_spec(401, 403, 404, 409, 422),
)
async def create_lesson(
    body: LessonInput, key: CommandKey, tutor: TutorDep, service: Lessons
) -> LessonResponse:
    return LessonResponse.model_validate(await service.create_lesson(tutor.id, key, body.command()))


@router.get(
    "",
    operation_id="listLessons",
    summary="Открыть расписание",
    responses=response_spec(401, 403, 422),
)
async def list_lessons(
    tutor: TutorDep,
    service: Lessons,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    student_id: UUID | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[LessonResponse]:
    rows = await service.list_lessons(tutor.id, start, end, student_id, offset, limit)

    return [LessonResponse.model_validate(row) for row in rows]


@router.get(
    "/{lesson_id}",
    operation_id="getLesson",
    summary="Открыть занятие",
    responses=response_spec(401, 403, 404, 422),
)
async def get_lesson(lesson_id: UUID, tutor: TutorDep, service: Lessons) -> LessonResponse:
    return LessonResponse.model_validate(await service.get_lesson(tutor.id, lesson_id))


@router.post(
    "/{lesson_id}/complete",
    operation_id="completeLesson",
    summary="Отметить проведённым",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def complete_lesson(
    lesson_id: UUID, key: CommandKey, tutor: TutorDep, service: Lessons
) -> LessonResponse:
    return LessonResponse.model_validate(await service.complete_lesson(tutor.id, lesson_id, key))
