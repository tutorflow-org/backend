"""Планирование, календарь и отметка проведения."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.errors import response_spec
from app.api.parameters import CommandKey, Offset
from app.modules.accounts import TutorDep

from ..application import Removal
from .dependencies import LessonDep
from .schemas import (
    LessonInput,
    LessonRemovalPreview,
    LessonResponse,
    LessonUpdate,
    RemovalInput,
    RemovalResponse,
    RestoreInput,
    Timestamp,
)


router = APIRouter(prefix="/lessons", tags=["Расписание"])


@router.post(
    "",
    operation_id="createLesson",
    summary="Запланировать занятие или еженедельную серию и получить первое занятие",
    status_code=201,
    responses=response_spec(401, 403, 404, 409, 422),
)
async def create_lesson(
    body: LessonInput, key: CommandKey, tutor: TutorDep, service: LessonDep
) -> LessonResponse:
    return LessonResponse.model_validate(await service.create_lesson(tutor.id, key, body.command()))


@router.get(
    "",
    operation_id="listLessons",
    summary="Открыть расписание",
    responses=response_spec(401, 403, 409, 422),
)
async def list_lessons(
    tutor: TutorDep,
    service: LessonDep,
    start: Timestamp | None = None,
    end: Timestamp | None = None,
    student_id: UUID | None = None,
    scope: Literal["all", "overview", "attention", "assignable"] = "all",
    offset: Offset = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[LessonResponse]:
    rows = await service.list_lessons(tutor.id, start, end, student_id, offset, limit, scope)

    return [LessonResponse.model_validate(row) for row in rows]


@router.get(
    "/{lesson_id}",
    operation_id="getLesson",
    summary="Открыть занятие",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def get_lesson(lesson_id: UUID, tutor: TutorDep, service: LessonDep) -> LessonResponse:
    return LessonResponse.model_validate(await service.get_lesson(tutor.id, lesson_id))


@router.post(
    "/{lesson_id}/complete",
    operation_id="completeLesson",
    summary="Отметить проведённым",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def complete_lesson(
    lesson_id: UUID, key: CommandKey, tutor: TutorDep, service: LessonDep
) -> LessonResponse:
    return LessonResponse.model_validate(await service.complete_lesson(tutor.id, lesson_id, key))


@router.patch(
    "/{lesson_id}",
    operation_id="updateLesson",
    summary="Изменить занятие или это и последующие занятия",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def update_lesson(
    lesson_id: UUID, body: LessonUpdate, key: CommandKey, tutor: TutorDep, service: LessonDep
) -> LessonResponse:
    return LessonResponse.model_validate(
        await service.update_lesson(tutor.id, lesson_id, key, body.command())
    )


@router.post(
    "/{lesson_id}/cancel",
    operation_id="cancelLesson",
    summary="Отменить одно занятие с сохранением истории",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def cancel_lesson(
    lesson_id: UUID, key: CommandKey, tutor: TutorDep, service: LessonDep
) -> LessonResponse:
    return LessonResponse.model_validate(await service.cancel_lesson(tutor.id, lesson_id, key))


@router.post(
    "/{lesson_id}/restore",
    operation_id="restoreLesson",
    summary="Снять отметку о проведении или отмене одного занятия",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def restore_lesson(
    lesson_id: UUID, body: RestoreInput, key: CommandKey, tutor: TutorDep, service: LessonDep
) -> LessonResponse:
    return LessonResponse.model_validate(
        await service.restore_lesson(tutor.id, lesson_id, key, body.command())
    )


@router.get(
    "/{lesson_id}/removal",
    operation_id="previewLessonRemoval",
    summary="Проверить последствия удаления или завершения повторов",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def preview_lesson_removal(
    lesson_id: UUID,
    tutor: TutorDep,
    service: LessonDep,
    scope: Literal["one", "following"] = "one",
    action: Literal["delete", "finish"] = "delete",
) -> LessonRemovalPreview:
    return LessonRemovalPreview.model_validate(
        await service.preview_removal(tutor.id, lesson_id, Removal(scope, action))
    )


@router.post(
    "/{lesson_id}/remove",
    operation_id="removeLesson",
    summary="Удалить ошибку или завершить повторы с проверкой последствий",
    responses=response_spec(401, 403, 404, 409, 422),
)
async def remove_lesson(
    lesson_id: UUID, body: RemovalInput, key: CommandKey, tutor: TutorDep, service: LessonDep
) -> RemovalResponse:
    return RemovalResponse(
        id=await service.remove_lesson(
            tutor.id, lesson_id, key, Removal(body.scope, body.action), body.token
        )
    )
